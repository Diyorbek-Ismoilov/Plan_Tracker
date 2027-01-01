from django import forms

from .languages import lazy_tr, tr
from .subjects import SUBJECTS


class SubjectsForm(forms.Form):
    subjects = forms.MultipleChoiceField(
        choices=[(slug, name) for slug, (name, _) in SUBJECTS.items()],
        required=False,
    )
    other = forms.CharField(max_length=60, required=False)

    def clean(self):
        data = super().clean()
        if not self.errors and not data.get("subjects") and not data.get("other"):
            self.add_error(
                "subjects", tr("Pick a subject or type your own to continue.")
            )
        return data


class OwnPlanForm(forms.Form):
    plan_text = forms.CharField(
        label=lazy_tr("Your plan"),
        min_length=20,
        max_length=8000,
        widget=forms.Textarea(
            attrs={
                "rows": 12,
                "placeholder": lazy_tr(
                    "Week 1: …\nWeek 2: …\n\nInclude your goal and how much time "
                    "you have each day, if you know them."
                ),
            }
        ),
        error_messages={
            "required": lazy_tr("Write your plan first."),
            "min_length": lazy_tr(
                "Add a little more detail so the AI has something to review."
            ),
        },
    )


class AnswersForm(forms.Form):
    """One text field per AI question. The options fill the field in."""

    def __init__(self, questions, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.questions = questions
        for i, item in enumerate(questions):
            self.fields[f"answer_{i}"] = forms.CharField(
                label=item["question"],
                max_length=300,
                initial=item.get("answer", ""),
                widget=forms.TextInput(
                    attrs={"placeholder": tr("Pick one, or type your own answer")}
                ),
                error_messages={"required": tr("Answer this one to continue.")},
            )

    def rows(self):
        """Pair each field with its suggested answers, for the template."""
        return [
            (self[f"answer_{i}"], item["options"])
            for i, item in enumerate(self.questions)
        ]

    def answers(self):
        return [
            (item["question"], self.cleaned_data[f"answer_{i}"])
            for i, item in enumerate(self.questions)
        ]
