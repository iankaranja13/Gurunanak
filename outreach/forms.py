from django import forms

from frontdesk.models import Clinic
from outreach.models import Outcome

INPUT = "w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand focus:outline-none"


class StyledForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", INPUT)


class CampForm(StyledForm):
    name = forms.CharField(max_length=120)
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    place = forms.CharField(max_length=120)


class ReferralForm(StyledForm):
    participant_name = forms.CharField(max_length=160, label="Participant name")
    participant_phone = forms.CharField(max_length=20, required=False, label="Phone (any format)")
    participant_dob = forms.DateField(
        required=False, label="Date of birth", widget=forms.DateInput(attrs={"type": "date"})
    )
    reason = forms.CharField(max_length=200, label="Reason for referral")
    referred_to = forms.ModelChoiceField(Clinic.objects.order_by("name"), required=False, label="Referred to")


class FollowUpCallForm(StyledForm):
    outcome = forms.ChoiceField(choices=Outcome.choices)
    service_rating = forms.TypedChoiceField(
        choices=[("", "Not asked")] + [(str(n), f"{n} / 5") for n in range(1, 6)],
        coerce=int,
        empty_value=None,
        required=False,
        label="Service rating",
    )
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))


class NoteForm(StyledForm):
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))


class DischargeForm(StyledForm):
    next_clinic = forms.ModelChoiceField(
        Clinic.objects.order_by("name"), required=False, label="Follow-up clinic", empty_label="Choose a clinic"
    )
    due_in_days = forms.IntegerField(min_value=1, max_value=90, label="Follow-up call in (days)")
    confirm = forms.BooleanField(label="I confirm this is the right patient")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["confirm"].widget.attrs["class"] = "size-4 accent-brand"
