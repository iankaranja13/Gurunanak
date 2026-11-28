"""Patient registration form — owner: Ian."""

from datetime import date

from django import forms

from identity.models import Patient, Sex
from identity.resolver import PersonFields, normalise_phone


class PatientRegistrationForm(forms.Form):
    first_name = forms.CharField(max_length=80, label="First name")
    middle_name = forms.CharField(max_length=80, required=False, label="Middle name")
    last_name = forms.CharField(max_length=80, label="Last name")
    date_of_birth = forms.DateField(
        required=False,
        label="Date of birth",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    dob_is_estimated = forms.BooleanField(required=False, label="Date of birth is estimated")
    sex = forms.ChoiceField(choices=Sex.choices, initial=Sex.UNKNOWN, label="Sex")
    phone = forms.CharField(max_length=24, required=False, label="Phone number")
    national_id = forms.CharField(max_length=20, required=False, label="National ID")
    next_of_kin_name = forms.CharField(max_length=160, required=False, label="Next of kin name")
    next_of_kin_phone = forms.CharField(max_length=24, required=False, label="Next of kin phone")
    next_of_kin_relationship = forms.CharField(max_length=40, required=False, label="Relationship")

    def clean_first_name(self) -> str:
        return self.cleaned_data["first_name"].strip()

    def clean_middle_name(self) -> str:
        return self.cleaned_data.get("middle_name", "").strip()

    def clean_last_name(self) -> str:
        return self.cleaned_data["last_name"].strip()

    def clean_date_of_birth(self) -> date | None:
        dob = self.cleaned_data.get("date_of_birth")
        if dob and dob > date.today():
            raise forms.ValidationError("Date of birth cannot be in the future.")
        return dob

    def clean_phone(self) -> str:
        raw = self.cleaned_data.get("phone", "").strip()
        if not raw:
            return ""
        normalised = normalise_phone(raw)
        if not normalised:
            raise forms.ValidationError("Enter a valid Kenyan phone number (e.g. 0712 345 678 or +254712345678).")
        return normalised

    def clean_next_of_kin_phone(self) -> str:
        raw = self.cleaned_data.get("next_of_kin_phone", "").strip()
        if not raw:
            return ""
        normalised = normalise_phone(raw)
        if not normalised:
            raise forms.ValidationError("Enter a valid Kenyan phone number (e.g. 0712 345 678).")
        return normalised

    def clean_national_id(self) -> str | None:
        raw = (self.cleaned_data.get("national_id") or "").strip()
        return raw or None

    def clean_next_of_kin_name(self) -> str:
        return self.cleaned_data.get("next_of_kin_name", "").strip()

    def clean_next_of_kin_relationship(self) -> str:
        return self.cleaned_data.get("next_of_kin_relationship", "").strip()

    def to_person_fields(self) -> PersonFields:
        data = self.cleaned_data
        return PersonFields(
            first_name=data.get("first_name", ""),
            middle_name=data.get("middle_name", ""),
            last_name=data.get("last_name", ""),
            date_of_birth=data.get("date_of_birth"),
            dob_is_estimated=bool(data.get("dob_is_estimated")),
            phone=data.get("phone", ""),
            national_id=data.get("national_id"),
            sex=data.get("sex") or Sex.UNKNOWN,
        )

    def to_patient_kwargs(self) -> dict:
        data = self.cleaned_data
        return {
            "first_name": data["first_name"],
            "middle_name": data["middle_name"],
            "last_name": data["last_name"],
            "date_of_birth": data["date_of_birth"],
            "dob_is_estimated": data["dob_is_estimated"],
            "sex": data["sex"],
            "phone": data["phone"],
            "national_id": data["national_id"],
            "next_of_kin_name": data["next_of_kin_name"],
            "next_of_kin_phone": data["next_of_kin_phone"],
            "next_of_kin_relationship": data["next_of_kin_relationship"],
        }


def person_fields_from_query(params) -> PersonFields:
    """Build PersonFields from raw GET/POST parameters for live HTMX duplicate checks."""
    dob_raw = (params.get("date_of_birth") or "").strip()
    dob: date | None = None
    if dob_raw:
        try:
            dob = date.fromisoformat(dob_raw)
        except ValueError:
            dob = None
    sex = (params.get("sex") or Sex.UNKNOWN).strip()
    if sex not in Sex.values:
        sex = Sex.UNKNOWN
    return PersonFields(
        first_name=(params.get("first_name") or "").strip(),
        middle_name=(params.get("middle_name") or "").strip(),
        last_name=(params.get("last_name") or "").strip(),
        date_of_birth=dob,
        dob_is_estimated=params.get("dob_is_estimated") in ("on", "true", "1", True),
        phone=(params.get("phone") or "").strip(),
        national_id=(params.get("national_id") or "").strip() or None,
        sex=sex,
    )


def has_query_input(fields: PersonFields) -> bool:
    return bool(fields.first_name or fields.middle_name or fields.last_name or fields.phone or fields.national_id)


def recent_registrations(limit: int = 5) -> list[Patient]:
    """Latest registered patients (demographics only — never clinical fields)."""
    return list(Patient.objects.order_by("-created_at")[:limit])
