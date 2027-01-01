import json
import uuid

from django.contrib import messages
from django.conf import settings
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from . import ai, languages, limits, youtube
from .forms import AnswersForm, OwnPlanForm, SubjectsForm
from .languages import tr
from .models import Plan, Task, streak_from_dates
from .subjects import SUBJECTS

Status = Plan.Status


# --- Helpers ----------------------------------------------------------------


def my_plans(request):
    """Only the plans that belong to this browser."""
    owner = request.session.get("owner")
    return Plan.objects.filter(owner=owner) if owner else Plan.objects.none()


def unfinished_plans(request):
    return my_plans(request).exclude(status=Status.READY)


def go_to_setup(plan):
    return redirect("planner:setup", pk=plan.pk)


def save_day_plan(plan, day_plan):
    """Store the AI's day-by-day plan as Task rows, all or nothing."""
    tasks = [
        Task(
            plan=plan,
            day=day_number,
            day_focus=day.focus[:200],
            position=position,
            title=task.title[:200],
            details=task.details,
            minutes=min(max(task.minutes, 1), 600),
        )
        for day_number, day in enumerate(day_plan.days, start=1)
        for position, task in enumerate(day.tasks, start=1)
    ]
    with transaction.atomic():
        plan.title = day_plan.title[:200]
        plan.summary = day_plan.summary
        plan.status = Status.READY
        plan.language = languages.current.get()
        plan.translations = {}
        plan.save()
        plan.tasks.all().delete()
        Task.objects.bulk_create(tasks)


def after_plan_ready(request, plan):
    """Go straight to the next subject still waiting, if there is one."""
    waiting = unfinished_plans(request).first()
    if not waiting:
        return go_to_setup(plan)
    messages.success(
        request,
        tr(
            "✅ Your {subject} plan is ready and saved in My plans. "
            "Next subject: {next}",
            subject=plan.subject_name,
            next=f"{waiting.emoji} {waiting.subject_name}",
        ),
        extra_tags="next-subject",
    )
    return go_to_setup(waiting)


def translate_plan(plan):
    """Show the plan in the current language, asking the AI only for new text.

    Changes the plan and its tasks in memory only; the originals stay saved.
    Raises ai.AIError.
    """
    code = languages.current.get()
    if code == plan.language:
        return
    tasks = plan.tasks.all()
    texts = [plan.title, plan.summary]
    for task in tasks:
        texts += [task.day_focus, task.title, task.details]
    saved = plan.translations.get(code, {})
    missing = [t for t in dict.fromkeys(texts) if t and t not in saved]
    # In batches, so a long plan does not come back cut off.
    for start in range(0, len(missing), 60):
        batch = missing[start : start + 60]
        saved.update(zip(batch, ai.translate(batch, languages.LANGUAGES[code][1])))
        plan.translations[code] = saved
        plan.save(update_fields=["translations"])
    plan.title, plan.summary = plan.text(plan.title), plan.text(plan.summary)
    for task in tasks:
        task.day_focus = plan.text(task.day_focus)
        task.title = plan.text(task.title)
        task.details = plan.text(task.details)


# --- Step 1: pick subjects --------------------------------------------------


def choose_subjects(request):
    form = SubjectsForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        owner = request.session.setdefault("owner", str(uuid.uuid4()))
        waiting = {(p.subject, p.custom_name): p for p in unfinished_plans(request)}
        wanted = [(slug, "") for slug in form.cleaned_data["subjects"]]
        if form.cleaned_data["other"]:
            wanted.append(("other", form.cleaned_data["other"]))
        chosen = [
            waiting.get((slug, name))
            or Plan.objects.create(owner=owner, subject=slug, custom_name=name)
            for slug, name in wanted
        ]
        return go_to_setup(chosen[0])
    return render(
        request,
        "planner/choose.html",
        {
            "form": form,
            "subjects": [
                (slug, tr(name), emoji) for slug, (name, emoji) in SUBJECTS.items()
            ],
            "selected": request.POST.getlist("subjects"),
            "other": request.POST.get("other", ""),
        },
    )


# --- Steps 2 to 4: set up one subject ---------------------------------------


@require_GET
def setup(request, pk):
    """Show whichever setup step this plan has reached."""
    plan = get_object_or_404(my_plans(request), pk=pk)
    if plan.status == Status.READY:
        return redirect("planner:plan", pk=plan.pk)
    return render_setup(request, plan)


def render_setup(request, plan, form=None):
    template = {
        Status.NEW: "planner/setup_choice.html",
        Status.QUESTIONS: "planner/setup_questions.html",
        Status.WRITING: "planner/setup_write.html",
        Status.REVIEWED: "planner/setup_review.html",
    }[plan.status]
    if form is None and plan.status == Status.QUESTIONS:
        form = AnswersForm(plan.questions)
    elif form is None and plan.status == Status.WRITING:
        form = OwnPlanForm(initial={"plan_text": plan.original_text})
    context = {
        "plan": plan,
        "form": form,
        "others": unfinished_plans(request).exclude(pk=plan.pk),
    }
    return render(request, template, context)


@require_POST
def setup_choice(request, pk):
    """'Do you already have a plan for this?'"""
    plan = get_object_or_404(my_plans(request), pk=pk)
    if plan.status != Status.NEW:
        return go_to_setup(plan)
    if request.POST.get("has_plan") == "yes":
        plan.status = Status.WRITING
        plan.save()
        return go_to_setup(plan)
    if not plan.questions:
        try:
            questions = ai.ask_questions(plan.subject_name)
        except ai.AIError as error:
            messages.error(request, str(error))
            return go_to_setup(plan)
        plan.questions = [q.model_dump() for q in questions]
    plan.status = Status.QUESTIONS
    plan.save()
    return go_to_setup(plan)


@require_POST
def setup_answers(request, pk):
    """No plan yet: build one from the answers."""
    plan = get_object_or_404(my_plans(request), pk=pk)
    if plan.status != Status.QUESTIONS:
        return go_to_setup(plan)
    form = AnswersForm(plan.questions, request.POST)
    if not form.is_valid():
        return render_setup(request, plan, form)

    answers = form.answers()
    # Save the answers first, so nothing is lost if the AI call fails.
    for item, (_, answer) in zip(plan.questions, answers):
        item["answer"] = answer
    plan.save()
    try:
        save_day_plan(plan, ai.build_from_answers(plan.subject_name, answers))
    except ai.AIError as error:
        messages.error(request, str(error))
        return go_to_setup(plan)
    return after_plan_ready(request, plan)


@require_POST
def setup_review(request, pk):
    """Has a plan: save the text and ask the AI to review it."""
    plan = get_object_or_404(my_plans(request), pk=pk)
    if plan.status != Status.WRITING:
        return go_to_setup(plan)
    form = OwnPlanForm(request.POST)
    if not form.is_valid():
        return render_setup(request, plan, form)

    plan.original_text = form.cleaned_data["plan_text"]
    plan.save()
    try:
        review = ai.review_plan(plan.subject_name, plan.original_text)
    except ai.AIError as error:
        messages.error(request, str(error))
        return go_to_setup(plan)
    plan.review = review.model_dump()
    plan.status = Status.REVIEWED
    plan.save()
    return go_to_setup(plan)


@require_POST
def setup_accept(request, pk):
    """Turn the reviewed plan into tasks, with or without the suggestions."""
    plan = get_object_or_404(my_plans(request), pk=pk)
    if plan.status != Status.REVIEWED:
        return go_to_setup(plan)
    improve = request.POST.get("version") == "improved"
    suggestions = plan.review["suggestions"] if improve else []
    try:
        day_plan = ai.build_from_own_plan(
            plan.subject_name, plan.original_text, suggestions
        )
        save_day_plan(plan, day_plan)
    except ai.AIError as error:
        messages.error(request, str(error))
        return go_to_setup(plan)
    return after_plan_ready(request, plan)


@require_POST
def setup_back(request, pk):
    """Go back one setup step. What was typed is kept."""
    plan = get_object_or_404(my_plans(request), pk=pk)
    previous = {
        Status.QUESTIONS: Status.NEW,
        Status.WRITING: Status.NEW,
        Status.REVIEWED: Status.WRITING,
    }
    if plan.status in previous:
        plan.status = previous[plan.status]
        plan.save()
    return go_to_setup(plan)


# --- Step 5: track ----------------------------------------------------------


@require_GET
def dashboard(request):
    ready = my_plans(request).filter(status=Status.READY).prefetch_related("tasks")
    for plan in ready:
        plan.title = plan.text(plan.title)
    dates = [t.completed_on for p in ready for t in p.tasks.all()]
    return render(
        request,
        "planner/dashboard.html",
        {
            "plans": [
                {"plan": p, "progress": p.progress(), "streak": p.streak()}
                for p in ready
            ],
            "unfinished": unfinished_plans(request),
            "streak": streak_from_dates(dates),
            "done_today": dates.count(timezone.localdate()),
        },
    )


@require_GET
def plan_detail(request, pk):
    plan = get_object_or_404(
        my_plans(request).prefetch_related("tasks"), pk=pk
    )
    if plan.status != Status.READY:
        return go_to_setup(plan)
    try:
        translate_plan(plan)
    except ai.AIError as error:
        messages.error(request, str(error))

    days = {}
    for task in plan.tasks.all():
        day = days.setdefault(
            task.day,
            {"number": task.day, "focus": task.day_focus, "tasks": [], "minutes": 0},
        )
        day["tasks"].append(task)
        day["minutes"] += task.minutes
    for day in days.values():
        day["done"] = all(t.completed_on for t in day["tasks"])
    # The first day with something left to do. Missing a date never skips work.
    current = next((d["number"] for d in days.values() if not d["done"]), None)
    # Two columns on wide screens: the first half, then the rest.
    ordered = list(days.values())
    half = (len(ordered) + 1) // 2
    return render(
        request,
        "planner/plan.html",
        {
            "plan": plan,
            "columns": [ordered[:half], ordered[half:]],
            "current": current,
            "progress": plan.progress(),
            "history": plan.history(),
            "streak": plan.streak(),
            "next_setup": unfinished_plans(request).first(),
            "in_app_videos": bool(settings.YOUTUBE_API_KEY),
        },
    )


@require_POST
def toggle_task(request, pk):
    """Set a task to done or not done. Called from static/planner/app.js."""
    task = get_object_or_404(Task, pk=pk, plan__in=my_plans(request))
    done = request.POST.get("done") == "true"
    if done and not task.completed_on:
        task.completed_at = timezone.now()
        task.completed_on = timezone.localdate(task.completed_at)
    elif not done:
        task.completed_on = task.completed_at = None
    task.save(update_fields=["completed_on", "completed_at"])
    plan = task.plan
    day_done = not plan.tasks.filter(day=task.day, completed_on=None).exists()
    return JsonResponse(
        {
            **plan.progress(),
            "history": plan.history(),
            "streak": plan.streak(),
            "day_done": day_done,
        }
    )


@require_POST
def video(request, pk):
    """The one lesson video for a task. Called from static/planner/app.js."""
    task = get_object_or_404(Task, pk=pk, plan__in=my_plans(request))
    code = languages.current.get()
    if code not in task.videos:
        # Checked before searching, which uses up YouTube's free quota too.
        if limits.used_up():
            return JsonResponse({"error": ai.limit_message()}, status=429)
        plan = task.plan
        # The plan title names the exact topic (Python, not just "Coding").
        found = youtube.find_video(
            f"{plan.text(plan.title)} {plan.text(task.title)} lesson"
            if code == "en"
            else f"{plan.text(plan.title)} {plan.text(task.title)}",
            code,
            **({"men_only": True} if plan.is_gym else {}),
        )
        if not found:
            error = tr("Couldn't load the video. Click again to search on YouTube.")
            return JsonResponse({"error": error}, status=502)
        task.videos[code] = found
        task.save(update_fields=["videos"])
    return JsonResponse({"id": task.videos[code]})


def lesson_of(plan, day):
    """The day's tasks as text for the AI."""
    tasks = plan.tasks.filter(day=day)
    if not tasks:
        raise Http404
    return "\n".join(f"- {t.title}: {t.details}" for t in tasks)


@require_POST
def day_check(request, pk, day):
    """Open, answer or tick off a day's check. Called from static/planner/app.js."""
    plan = get_object_or_404(my_plans(request), pk=pk, status=Status.READY)
    lesson = lesson_of(plan, day)
    code = languages.current.get()
    check = plan.checks.filter(day=day, language=code).first()
    try:
        if check is None:
            words = ai.day_words(plan.subject_name, lesson)
            check, _ = plan.checks.get_or_create(
                day=day, language=code, defaults={"words": words}
            )
        elif "answer" in request.POST:
            answers = [a.strip()[:600] for a in request.POST.getlist("answer")]
            if len(answers) != len(check.words) or not all(answers):
                return JsonResponse(
                    {"error": tr("Explain every word first.")}, status=400
                )
            grading = ai.grade_day(
                plan.subject_name, lesson, list(zip(check.words, answers))
            )
            check.results = [
                {"answer": answer, "correct": r.correct, "feedback": r.feedback}
                for answer, r in zip(answers, grading.results)
            ]
            passed = all(r.correct for r in grading.results)
            if passed and not check.practice:
                check.practice = [
                    {"task": task, "done": False} for task in grading.practice[:5]
                ]
            check.save()
        elif "practice" in request.POST:
            number = request.POST["practice"]
            if number.isdigit() and int(number) < len(check.practice):
                check.practice[int(number)]["done"] = request.POST.get("done") == "true"
                check.save(update_fields=["practice"])
    except ai.AIError as error:
        return JsonResponse({"error": str(error)}, status=502)
    return JsonResponse(check.state())


@require_POST
def day_story(request, pk, day):
    """The day's story and flashcards. Called from static/planner/app.js."""
    plan = get_object_or_404(my_plans(request), pk=pk, status=Status.READY)
    lesson = lesson_of(plan, day)
    code = languages.current.get()
    story = plan.stories.filter(day=day, language=code).first()
    if story is None:
        try:
            new = ai.day_story(plan.subject_name, lesson)
        except ai.AIError as error:
            return JsonResponse({"error": str(error)}, status=502)
        story, _ = plan.stories.get_or_create(
            day=day,
            language=code,
            defaults={
                "title": new.title[:200],
                "text": new.text,
                "cards": [card.model_dump() for card in new.cards[:8]],
            },
        )
    return JsonResponse(story.state())


@require_POST
def tutor(request, pk):
    """One turn of the tutor chat. Called from static/planner/app.js."""
    plan = get_object_or_404(my_plans(request), pk=pk, status=Status.READY)
    try:
        messages_so_far = json.loads(request.POST.get("messages", ""))
        conversation = [
            ("Learner" if m["role"] == "user" else "Tutor", str(m["text"])[:2000])
            for m in messages_so_far[-12:]
        ]
    except (ValueError, TypeError, KeyError):
        conversation = []
    if not conversation or conversation[-1][0] != "Learner":
        return JsonResponse({"error": tr("Write a question first.")}, status=400)

    outline = "\n".join(
        f"Day {t.day}: {t.title} ({'done' if t.completed_on else 'not done'})"
        for t in plan.tasks.all()
    )
    try:
        answer = ai.tutor_reply(plan.subject_name, outline, conversation)
    except ai.AIError as error:
        return JsonResponse({"error": str(error)}, status=502)
    return JsonResponse({"answer": answer})


@require_POST
def set_language(request):
    code = request.POST.get("language")
    if code in languages.LANGUAGES:
        try:
            languages.ensure(code)
        except ai.AIError as error:
            messages.error(request, str(error))
        else:
            request.session["language"] = code
    back = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        back = "/"
    return redirect(back)


@require_POST
def delete_plan(request, pk):
    plan = get_object_or_404(my_plans(request), pk=pk)
    plan.delete()
    messages.success(request, tr("{subject} plan deleted.", subject=plan.subject_name))
    return redirect("planner:dashboard")
