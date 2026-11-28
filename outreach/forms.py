"""Outreach forms."""

from django import forms

from outreach.models import Outcome


class FollowUpAttemptForm(forms.Form):
    outcome = forms.ChoiceField(choices=Outcome.choices)
    service_rating = forms.IntegerField(min_value=1, max_value=5, required=False)
    note = forms.CharField(required=False, max_length=1000)

    def clean(self) -> dict:
        cleaned = super().clean()
        if cleaned.get("outcome") == Outcome.NO_ANSWER:
            cleaned["service_rating"] = None
        return cleaned
