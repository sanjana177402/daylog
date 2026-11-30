from django import forms
from django.utils import timezone

from .models import Comment, DailyEntry

FIELD_WIDGETS = {
    "summary": forms.Textarea(attrs={"rows": 4, "placeholder": "What did you get done today?"}),
    "notes": forms.Textarea(attrs={"rows": 2, "placeholder": "Anything else? (optional)"}),
    "study_hours": forms.NumberInput(attrs={"step": "0.5", "min": "0", "max": "24"}),
}


class TodayEntryForm(forms.ModelForm):
    """Used on the dashboard. The date is always today, so it is not a field."""

    class Meta:
        model = DailyEntry
        fields = ["summary", "study_hours", "mood", "notes", "is_private"]
        widgets = {k: v for k, v in FIELD_WIDGETS.items()}


class EntryForm(forms.ModelForm):
    """Used for adding a past day or editing any day."""

    class Meta:
        model = DailyEntry
        fields = ["date", "summary", "study_hours", "mood", "notes", "is_private"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}), **FIELD_WIDGETS}

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_date(self):
        date = self.cleaned_data["date"]
        if date > timezone.localdate():
            raise forms.ValidationError("You can't log a day that hasn't happened yet.")

        duplicate = DailyEntry.objects.filter(user=self.user, date=date).exclude(
            pk=self.instance.pk
        )
        if duplicate.exists():
            raise forms.ValidationError(
                "You already have an entry for this date. Edit that one instead."
            )
        return date


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["text"]
        widgets = {
            "text": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Write a comment...",
                    "maxlength": Comment.MAX_LENGTH,
                    "autocomplete": "off",
                }
            )
        }
        labels = {"text": ""}

    def clean_text(self):
        text = self.cleaned_data["text"].strip()
        if not text:
            raise forms.ValidationError("Write something first.")
        return text
