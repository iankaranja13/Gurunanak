"""Registration form — owner: Ian."""

from django import forms
from django.utils import timezone

from identity.models import Sex
from identity.resolver import normalise_phone

INPUT = "w-full rounded-lg border border-slate-300 px-3 py-2 focus:border-brand-azure focus:outline-none"


class RegistrationForm(forms.Form):
    first_name = forms.CharField(max_length=80)
    middle_name = forms.CharField(max_length=80, required=False)
    last_name = forms.CharField(max_length=80)
    date_of_birth = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    dob_is_estimated = forms.BooleanField(required=False, label="Date of birth is estimated")
    sex = forms.ChoiceField(choices=Sex.choices, initial=Sex.UNKNOWN)
    phone = forms.CharField(max_length=20, required=False, help_text="Any format: 0712 345 678, +254 712…")
    national_id = forms.CharField(max_length=20, required=False, label="National ID (optional)")
    next_of_kin_name = forms.CharField(max_length=160, required=False)
    next_of_kin_phone = forms.CharField(max_length=20, required=False)
    next_of_kin_relationship = forms.CharField(max_length=40, required=False)
    # Only needed when the record may already exist as a 'likely same person' match.
    confirm_new = forms.BooleanField(required=False, label="I checked the possible matches; this is a different person")
    confirm_reason = forms.CharField(max_length=200, required=False, label="Reason")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            if not isinstance(f.widget, forms.CheckboxInput):
                f.widget.attrs.setdefault("class", INPUT)

    def _clean_phone(self, key: str) -> str:
        raw = self.cleaned_data.get(key, "").strip()
        if raw and not normalise_phone(raw):
            raise forms.ValidationError("Not a Kenyan mobile number (07xx, 01xx or +254…).")
        return normalise_phone(raw)

    def clean_phone(self) -> str:
        return self._clean_phone("phone")

    def clean_next_of_kin_phone(self) -> str:
        return self._clean_phone("next_of_kin_phone")

    def clean_national_id(self) -> str | None:
        return self.cleaned_data.get("national_id", "").strip() or None

    def clean_date_of_birth(self):
        dob = self.cleaned_data.get("date_of_birth")
        if dob and dob > timezone.localdate():
            raise forms.ValidationError("Date of birth is in the future.")
        return dob

    def patient_fields(self) -> dict:
        """Cleaned values for identity.services.create_patient()."""
        keys = (
            "first_name",
            "middle_name",
            "last_name",
            "date_of_birth",
            "dob_is_estimated",
            "sex",
            "phone",
            "national_id",
            "next_of_kin_name",
            "next_of_kin_phone",
            "next_of_kin_relationship",
        )
        return {k: self.cleaned_data[k] for k in keys}
