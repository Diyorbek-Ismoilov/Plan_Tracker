from datetime import timedelta

from django.db import models
from django.utils import timezone

from .languages import current, tr
from .subjects import SUBJECTS


class Plan(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "Waiting for 'do you have a plan?'"
        QUESTIONS = "questions", "Answering the AI's questions"
        WRITING = "writing", "Writing own plan"
        REVIEWED = "reviewed", "Own plan reviewed"
        READY = "ready", "Ready to track"

    # Random ID kept in the visitor's session; only that browser sees the plan.
    owner = models.UUIDField(db_index=True)
    subject = models.CharField(
        max_length=40,
        choices=[(slug, name) for slug, (name, _) in SUBJECTS.items()]
        + [("other", "Other")],
    )
    # What the learner typed, when subject is "other".
    custom_name = models.CharField(max_length=60, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.NEW
    )

    # "No plan" path: [{"question": ..., "options": [...], "answer": ...}]
    questions = models.JSONField(default=list, blank=True)

    # "I have a plan" path
    original_text = models.TextField(blank=True)
    review = models.JSONField(default=dict, blank=True)

    title = models.CharField(max_length=200, blank=True)
    summary = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # The language the tasks were written in, and saved translations of them:
    # {language code: {original text: translated text}}. Originals are kept.
    language = models.CharField(max_length=5, default="en")
    translations = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return self.title or self.subject_name

    @property
    def subject_name(self):
        if self.subject == "other":
            return self.custom_name
        return tr(SUBJECTS[self.subject][0])

    @property
    def emoji(self):
        if self.subject == "other":
            return "✨"
        return SUBJECTS[self.subject][1]

    @property
    def is_gym(self):
        name = self.custom_name.lower()
        return self.subject == "gym" or "gym" in name or "workout" in name

    def text(self, original):
        """`original`, a piece of this plan's text, in the current language."""
        return self.translations.get(current.get(), {}).get(original, original)

    def progress(self):
        """Counts for the progress bar."""
        done_flags = [t.completed_on is not None for t in self.tasks.all()]
        total, done = len(done_flags), sum(done_flags)
        # Floor, so the bar only reads 100% when every task is done.
        return {
            "done": done,
            "total": total,
            "percent": done * 100 // total if total else 0,
        }

    def history(self):
        """The plan's tasks in order, up to the last finished one, for the chart.

        A task is "missed" if it is not done but a later day has been started.
        """
        tasks = list(self.tasks.all())
        done = [i for i, t in enumerate(tasks) if t.completed_on]
        if not done:
            return []
        reached = tasks[done[-1]].day
        points = []
        for task in tasks[: done[-1] + 1]:
            when = ""
            if task.completed_on:
                state = "done"
                when = f"{task.completed_on:%a, %b} {task.completed_on.day}"
                if task.completed_at:
                    when += f" · {timezone.localtime(task.completed_at):%H:%M}"
            else:
                state = "missed" if task.day < reached else "open"
            points.append(
                {"state": state, "day": task.day, "when": when, "task": self.text(task.title)}
            )
        return points

    def streak(self):
        return streak_from_dates(t.completed_on for t in self.tasks.all())


class Task(models.Model):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="tasks")
    day = models.PositiveSmallIntegerField()
    day_focus = models.CharField(max_length=200)
    position = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=200)
    details = models.TextField(blank=True)
    minutes = models.PositiveSmallIntegerField()
    # The date it was ticked off. Empty means not done yet.
    completed_on = models.DateField(null=True, blank=True)
    # The lesson video chosen for each language: {language code: YouTube id}.
    videos = models.JSONField(default=dict, blank=True)
    # The exact moment, for the progress chart.
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["day", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "day", "position"], name="unique_task_position"
            )
        ]

    def __str__(self):
        return f"Day {self.day}: {self.title}"


def streak_from_dates(dates):
    """Number of days in a row with at least one task ticked off.

    A streak stays alive until a whole day is missed, so before you have done
    today's tasks it still counts up to yesterday.
    """
    days = {d for d in dates if d}
    current = timezone.localdate()
    if current not in days:
        current -= timedelta(days=1)
    streak = 0
    while current in days:
        streak += 1
        current -= timedelta(days=1)
    return streak


class DayCheck(models.Model):
    """The end-of-day check: explain the day's words, then practise them."""

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="checks")
    day = models.PositiveIntegerField()
    language = models.CharField(max_length=5, default="en")
    words = models.JSONField(default=list)
    # One {"answer", "correct", "feedback"} for each word, once checked.
    results = models.JSONField(default=list, blank=True)
    # {"task", "done"}. Filled in when every explanation is right.
    practice = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "day", "language"], name="one_check_per_day"
            )
        ]

    def state(self):
        """What the page needs. Called from views and static/planner/app.js."""
        return {"words": self.words, "results": self.results, "practice": self.practice}


class DayStory(models.Model):
    """A short story about the day's lesson, with flashcards from its words."""

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="stories")
    day = models.PositiveIntegerField()
    language = models.CharField(max_length=5, default="en")
    title = models.CharField(max_length=200)
    text = models.TextField()
    cards = models.JSONField(default=list)  # {"word", "meaning"}

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "day", "language"], name="one_story_per_day"
            )
        ]

    def state(self):
        """What the page needs. Called from views and static/planner/app.js."""
        return {"title": self.title, "text": self.text, "cards": self.cards}
