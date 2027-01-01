import json
import tempfile
import uuid
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import ai, languages, limits, youtube
from .models import Plan, Task, streak_from_dates

QUESTIONS = [
    ai.Question(question="Your level?", options=["New", "Some"]),
    ai.Question(question="Time per day?", options=["15 min", "1 hour"]),
]
REVIEW = ai.Review(
    summary="Solid start.",
    strengths=["Clear goal"],
    suggestions=[ai.Suggestion(title="Add rest", explanation="You need it.")],
)
DAY_PLAN = ai.DayPlan(
    title="Guitar start",
    summary="Play a song.",
    days=[
        ai.Day(
            focus="Chords",
            tasks=[
                ai.DayTask(title="Learn Em", details="Two fingers.", minutes=10),
                ai.DayTask(title="Learn G", details="Three fingers.", minutes=10),
            ],
        ),
        ai.Day(
            focus="Changes",
            tasks=[ai.DayTask(title="Em to G", details="Slowly.", minutes=15)],
        ),
    ],
)


class FlowTests(TestCase):
    def pick(self, *slugs):
        self.client.post(reverse("planner:choose"), {"subjects": slugs})
        return Plan.objects.get(subject=slugs[0])

    def post(self, name, plan, data=None):
        return self.client.post(
            reverse(f"planner:{name}", args=[plan.pk]), data or {}, follow=True
        )

    def ready_plan(self):
        plan = self.pick("guitar")
        with patch("planner.ai.ask_questions", return_value=QUESTIONS):
            self.post("setup_choice", plan, {"has_plan": "no"})
        with patch("planner.ai.build_from_answers", return_value=DAY_PLAN):
            self.post("setup_answers", plan, {"answer_0": "New", "answer_1": "1 hour"})
        plan.refresh_from_db()
        return plan

    def test_first_page_lists_subjects_and_requires_one(self):
        response = self.client.get("/")
        self.assertContains(response, "What do you want to learn?")
        self.assertContains(response, 'name="subjects"', count=15)
        response = self.client.post("/", {})
        self.assertContains(response, "Pick a subject or type your own")

    def test_each_subject_gets_its_own_question(self):
        self.pick("guitar", "math")
        self.assertEqual(Plan.objects.count(), 2)
        for plan in Plan.objects.all():
            response = self.client.get(reverse("planner:setup", args=[plan.pk]))
            self.assertContains(response, "Do you already have a plan for this?")
            self.assertContains(response, plan.subject_name)

    def test_picking_an_unfinished_subject_again_does_not_duplicate_it(self):
        self.pick("guitar")
        self.pick("guitar")
        self.assertEqual(Plan.objects.count(), 1)

    def test_no_plan_path_builds_tasks(self):
        plan = self.ready_plan()
        self.assertEqual(plan.status, Plan.Status.READY)
        self.assertEqual(plan.tasks.count(), 3)
        self.assertEqual(plan.questions[1]["answer"], "1 hour")
        response = self.client.get(reverse("planner:plan", args=[plan.pk]))
        self.assertContains(response, "Learn Em")
        self.assertContains(
            self.client.get(reverse("planner:dashboard")), "Guitar start"
        )

    def test_next_subject_opens_after_each_plan(self):
        self.pick("guitar", "math")
        first, second = Plan.objects.all()
        with patch("planner.ai.ask_questions", return_value=QUESTIONS):
            self.post("setup_choice", first, {"has_plan": "no"})
        with patch("planner.ai.build_from_answers", return_value=DAY_PLAN):
            response = self.post(
                "setup_answers", first, {"answer_0": "New", "answer_1": "1 hour"}
            )
        self.assertEqual(
            response.redirect_chain[-1][0],
            reverse("planner:setup", args=[second.pk]),
        )
        self.assertContains(response, "plan is ready")

    def test_typing_your_own_subject(self):
        url = reverse("planner:choose")
        response = self.client.post(url, {"other": " Japanese "}, follow=True)
        plan = Plan.objects.get()
        self.assertEqual((plan.subject, plan.subject_name), ("other", "Japanese"))
        self.assertContains(response, "Japanese")
        self.client.post(url, {"other": "Japanese"})
        self.assertEqual(Plan.objects.count(), 1)
        self.assertContains(
            self.client.post(url, {"other": ""}), "type your own"
        )

    def test_tutor_answers_about_the_plan(self):
        plan = self.ready_plan()
        url = reverse("planner:tutor", args=[plan.pk])
        question = json.dumps([{"role": "user", "text": "What is Em?"}])
        with patch("planner.ai.tutor_reply", return_value="A chord.") as reply:
            response = self.client.post(url, {"messages": question})
        self.assertEqual(response.json(), {"answer": "A chord."})
        self.assertIn("not done", reply.call_args.args[1])
        self.assertEqual(self.client.post(url, {"messages": "x"}).status_code, 400)
        stranger = self.client_class()
        self.assertEqual(
            stranger.post(url, {"messages": question}).status_code, 404
        )

    def test_own_plan_path(self):
        for version, expected in [("improved", 1), ("original", 0)]:
            with self.subTest(version):
                Plan.objects.all().delete()
                plan = self.pick("guitar")
                response = self.post("setup_choice", plan, {"has_plan": "yes"})
                self.assertContains(response, "<textarea")
                text = "Practise chords every day for a week"
                with patch("planner.ai.review_plan", return_value=REVIEW):
                    response = self.post("setup_review", plan, {"plan_text": text})
                self.assertContains(response, "Add rest")
                with patch(
                    "planner.ai.build_from_own_plan", return_value=DAY_PLAN
                ) as build:
                    response = self.post("setup_accept", plan, {"version": version})
                self.assertEqual(len(build.call_args.args[2]), expected)
                self.assertContains(response, "Learn Em")

    def test_ai_failure_keeps_the_answers(self):
        plan = self.pick("guitar")
        with patch("planner.ai.ask_questions", return_value=QUESTIONS):
            self.post("setup_choice", plan, {"has_plan": "no"})
        with patch("planner.ai.build_from_answers", side_effect=ai.AIError("Oops")):
            response = self.post(
                "setup_answers", plan, {"answer_0": "My level", "answer_1": "1 hour"}
            )
        self.assertContains(response, "Oops")
        self.assertContains(response, 'value="My level"')

    @override_settings(ANTHROPIC_API_KEY="", GEMINI_API_KEY="")
    def test_missing_key_is_explained(self):
        plan = self.pick("guitar")
        response = self.post("setup_choice", plan, {"has_plan": "no"})
        self.assertContains(response, "No AI key found")

    def test_ticking_updates_progress_and_streak(self):
        plan = self.ready_plan()
        first, second = plan.tasks.all()[:2]
        url = reverse("planner:toggle", args=[first.pk])
        data = self.client.post(url, {"done": "true"}).json()
        history = data.pop("history")
        self.assertEqual([p["task"] for p in history], [first.title])
        self.assertRegex(history[0]["when"], r"\d\d:\d\d$")
        self.assertEqual(
            data,
            {"done": 1, "total": 3, "percent": 33, "streak": 1, "day_done": False},
        )
        url = reverse("planner:toggle", args=[second.pk])
        self.assertTrue(self.client.post(url, {"done": "true"}).json()["day_done"])
        data = self.client.post(url, {"done": "false"}).json()
        self.assertEqual((data["done"], data["day_done"]), (1, False))

    def test_another_browser_cannot_see_or_change_a_plan(self):
        plan = self.ready_plan()
        task = plan.tasks.first()
        stranger = self.client_class()
        for path in ("plan", "setup"):
            url = reverse(f"planner:{path}", args=[plan.pk])
            self.assertEqual(stranger.get(url).status_code, 404)
        for name, pk in [("toggle", task.pk), ("delete", plan.pk)]:
            url = reverse(f"planner:{name}", args=[pk])
            self.assertEqual(stranger.post(url, {"done": "true"}).status_code, 404)
        self.assertEqual(Task.objects.filter(completed_on=None).count(), 3)


@override_settings(ANTHROPIC_API_KEY="", GEMINI_API_KEY="test-key")
class GeminiTests(TestCase):
    def reply(self, text, finish="STOP"):
        body = {
            "candidates": [
                {"finishReason": finish, "content": {"parts": [{"text": text}]}}
            ]
        }
        return patch(
            "urllib.request.urlopen", return_value=BytesIO(json.dumps(body).encode())
        )

    def test_answer_is_parsed(self):
        text = ai.QuestionSet(questions=QUESTIONS).model_dump_json()
        with self.reply(text) as urlopen:
            self.assertEqual(ai.ask_questions("guitar"), QUESTIONS)
        request = urlopen.call_args.args[0]
        self.assertNotIn("test-key", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "test-key")

    def busy(self):
        return HTTPError("url", 503, "busy", {}, BytesIO(b"busy"))

    def test_busy_service_is_retried_with_the_backup_model(self):
        text = ai.QuestionSet(questions=QUESTIONS).model_dump_json()
        with self.reply(text) as urlopen, patch("time.sleep"):
            good = urlopen.return_value
            urlopen.side_effect = [self.busy(), self.busy(), good]
            with self.assertLogs("planner.ai"):
                self.assertEqual(ai.ask_questions("guitar"), QUESTIONS)
        self.assertIn(
            settings.GEMINI_BACKUP_MODEL, urlopen.call_args.args[0].full_url
        )

    def test_gives_up_when_it_stays_busy(self):
        errors = [self.busy() for _ in range(4)]
        with patch("urllib.request.urlopen", side_effect=errors) as urlopen:
            with patch("time.sleep"), self.assertLogs("planner.ai"):
                with self.assertRaisesMessage(ai.AIError, "very busy"):
                    ai.ask_questions("guitar")
        self.assertEqual(urlopen.call_count, 4)

    def test_cut_off_answer_is_reported(self):
        with self.reply("{", finish="MAX_TOKENS"), self.assertLogs("planner.ai"):
            with self.assertRaisesMessage(ai.AIError, "incomplete"):
                ai.ask_questions("guitar")


class HistoryTests(TestCase):
    def test_skipped_day_counts_as_missed(self):
        plan = Plan.objects.create(owner=uuid.uuid4(), subject="guitar")
        for day, position in [(1, 1), (2, 1), (3, 1), (3, 2), (4, 1)]:
            done = (day, position) in [(1, 1), (3, 2)]
            Task.objects.create(
                plan=plan,
                day=day,
                day_focus="f",
                position=position,
                title="t",
                minutes=5,
                completed_on=timezone.localdate() if done else None,
            )
        states = [point["state"] for point in plan.history()]
        self.assertEqual(states, ["done", "missed", "open", "done"])


class LanguageTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        override = override_settings(TRANSLATIONS_DIR=folder.name)
        override.enable()
        self.addCleanup(override.disable)

    def choose(self, code):
        return self.client.post(
            reverse("planner:language"), {"language": code, "next": "/"}, follow=True
        )

    def test_page_is_translated_once(self):
        def fake(texts, name):
            return ["Davom etish" if t == "Continue" else t for t in texts]

        with patch("planner.ai.translate", side_effect=fake) as translate:
            self.assertContains(self.choose("uz"), "Davom etish")
            self.choose("en")
            self.assertContains(self.choose("uz"), 'lang="uz"')
        self.assertEqual(translate.call_count, 1)
        self.assertEqual(languages.current.get(), "en")

    def test_failed_translation_keeps_english(self):
        with patch("planner.ai.translate", side_effect=ai.AIError("Busy")):
            response = self.choose("uz")
        self.assertContains(response, 'lang="en"')
        self.assertContains(response, "Busy")

    def test_text_is_found_everywhere(self):
        found = languages.all_strings()
        for text in ["Continue", "Coding", "Thinking…", "Write a question first."]:
            self.assertIn(text, found)


class PlanTranslationTests(TestCase):
    def test_tasks_are_translated_once_and_originals_kept(self):
        session = self.client.session
        session["owner"] = str(uuid.uuid4())
        session["language"] = "uz"
        session.save()
        plan = Plan.objects.create(
            owner=session["owner"], subject="guitar", status="ready", title="Start"
        )
        Task.objects.create(
            plan=plan, day=1, day_focus="Chords", position=1, title="Play", minutes=5
        )
        url = reverse("planner:plan", args=[plan.pk])

        def fake(texts, name):
            return [f"uz:{text}" for text in texts]

        with patch("planner.ai.translate", side_effect=fake) as translate:
            self.assertContains(self.client.get(url), "uz:Play")
            self.assertContains(self.client.get(url), "uz:Chords")
        self.assertEqual(translate.call_count, 1)
        self.assertEqual(Task.objects.get().title, "Play")


class DayCheckTests(TestCase):
    def setUp(self):
        session = self.client.session
        session["owner"] = str(uuid.uuid4())
        session.save()
        plan = Plan.objects.create(
            owner=session["owner"], subject="coding", status="ready", title="Python"
        )
        Task.objects.create(
            plan=plan, day=1, day_focus="Numbers", position=1, title="Types", minutes=5
        )
        self.url = reverse("planner:day_check", args=[plan.pk, 1])

    def grade(self, correct):
        return ai.Grading(
            results=[ai.Explanation(correct=correct, feedback="ok")],
            practice=[f"task {i}" for i in range(5)],
        )

    def test_practice_opens_only_when_the_explanation_is_right(self):
        with patch("planner.ai.day_words", return_value=["float"]) as words:
            self.assertEqual(self.client.post(self.url).json()["words"], ["float"])
            self.client.post(self.url)
        self.assertEqual(words.call_count, 1)

        with patch("planner.ai.grade_day", return_value=self.grade(False)):
            data = self.client.post(self.url, {"answer": "no idea"}).json()
        self.assertEqual(data["practice"], [])

        with patch("planner.ai.grade_day", return_value=self.grade(True)):
            data = self.client.post(self.url, {"answer": "a decimal number"}).json()
        self.assertEqual(len(data["practice"]), 5)

        data = self.client.post(self.url, {"practice": "2", "done": "true"}).json()
        self.assertTrue(data["practice"][2]["done"])

    def test_empty_answer_and_unknown_day(self):
        with patch("planner.ai.day_words", return_value=["float"]):
            self.client.post(self.url)
        self.assertEqual(self.client.post(self.url, {"answer": " "}).status_code, 400)
        self.assertEqual(self.client.post(self.url.replace("/1/check", "/9/check")).status_code, 404)


class DayStoryTests(TestCase):
    def test_story_is_written_once(self):
        session = self.client.session
        session["owner"] = str(uuid.uuid4())
        session.save()
        plan = Plan.objects.create(
            owner=session["owner"], subject="english", status="ready", title="Grammar"
        )
        Task.objects.create(
            plan=plan, day=1, day_focus="Grammar", position=1, title="Present simple",
            minutes=5,
        )
        url = reverse("planner:day_story", args=[plan.pk, 1])
        story = ai.Story(
            title="Tom", text="Tom walks.", cards=[ai.Card(word="walk", meaning="go")]
        )
        with patch("planner.ai.day_story", return_value=story) as write:
            self.assertEqual(self.client.post(url).json()["text"], "Tom walks.")
            self.assertEqual(self.client.post(url).json()["cards"][0]["word"], "walk")
        self.assertEqual(write.call_count, 1)


@override_settings(
    AI_LIMIT_PER_HOUR=2, ANTHROPIC_API_KEY="", GEMINI_API_KEY="test"
)
class LimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        token = limits.visitor.set("1.2.3.4")
        self.addCleanup(limits.visitor.reset, token)

    def test_third_request_in_an_hour_is_refused(self):
        with patch("planner.ai._ask_gemini", return_value="ok") as send:
            ai._ask("a", ai.Question)
            ai._ask("b", ai.Question)
            with self.assertRaisesMessage(ai.AIError, "2 times this hour"):
                ai._ask("c", ai.Question)
        self.assertEqual(send.call_count, 2)
        limits.visitor.set("5.6.7.8")
        self.assertFalse(limits.used_up())


class VideoTests(TestCase):
    def setUp(self):
        session = self.client.session
        session["owner"] = str(uuid.uuid4())
        session.save()
        plan = Plan.objects.create(
            owner=session["owner"], subject="coding", status="ready",
            title="Python Basics",
        )
        self.task = Task.objects.create(
            plan=plan, day=1, day_focus="Print", position=1, title="Print", minutes=5
        )
        self.url = reverse("planner:video", args=[self.task.pk])

    def test_one_video_is_chosen_for_the_plan_topic_and_kept(self):
        with patch("planner.youtube.find_video", return_value="abc123XYZ") as find:
            self.assertEqual(self.client.post(self.url).json(), {"id": "abc123XYZ"})
            self.client.post(self.url)
        find.assert_called_once_with("Python Basics Print lesson", "en")

    def test_popular_and_liked_beats_the_first_result(self):
        def fake(resource, **params):
            if resource == "search":
                self.assertEqual(params["videoDuration"], "medium")
                return [{"id": {"videoId": v}} for v in ("first1", "trusted")]
            return [
                {"id": "first1", "statistics": {"viewCount": "900", "likeCount": "9"}},
                {"id": "trusted", "statistics": {"viewCount": "90000", "likeCount": "2700"}},
            ]

        with patch("planner.youtube._get", side_effect=fake), patch(
            "planner.ai.pick_video", side_effect=ai.AIError("Busy")
        ):
            self.assertEqual(youtube.find_video("Python", "en"), "trusted")

    def test_favourite_channel_comes_first(self):
        def fake(resource, **params):
            if resource == "search":
                return [{"id": {"videoId": v}} for v in ("popular", "teacher")]
            return [
                {"id": "popular", "statistics": {"viewCount": "90000", "likeCount": "2700"}},
                {"id": "teacher", "snippet": {"channelTitle": "Corey Schafer"}},
            ]

        with patch("planner.youtube._get", side_effect=fake), patch(
            "planner.ai.pick_video", side_effect=ai.AIError("Busy")
        ):
            self.assertEqual(youtube.find_video("Python", "en"), "teacher")

    def test_gym_videos_are_for_men_only(self):
        Plan.objects.update(subject="gym")
        with patch("planner.youtube.find_video", return_value="abc123XYZ") as find:
            self.client.post(self.url)
        find.assert_called_once_with("Python Basics Print lesson", "en", men_only=True)

    def test_no_video_found(self):
        with patch("planner.youtube.find_video", return_value=None):
            self.assertEqual(self.client.post(self.url).status_code, 502)
        self.assertEqual(Task.objects.get().videos, {})

    @override_settings(YOUTUBE_API_KEY="")
    def test_without_a_key_the_task_links_to_a_search(self):
        response = self.client.get(reverse("planner:plan", args=[self.task.plan.pk]))
        self.assertContains(response, "search_query=Python%20Basics%20Print")
        self.assertNotContains(response, "data-video")


class StreakTests(TestCase):
    def days_ago(self, *numbers):
        return [timezone.localdate() - timedelta(days=n) for n in numbers]

    def test_streaks(self):
        cases = [
            ([], 0),
            ([0], 1),
            ([0, 0, 1, 2], 3),
            ([1, 2], 2),  # nothing yet today: still alive
            ([2, 3], 0),  # missed all of yesterday
            ([0, 2, 3], 1),
        ]
        for numbers, expected in cases:
            with self.subTest(numbers):
                self.assertEqual(
                    streak_from_dates([None, *self.days_ago(*numbers)]), expected
                )
