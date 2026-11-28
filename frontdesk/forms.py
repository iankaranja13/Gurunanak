from django import forms

from frontdesk.models import BookingRequest
from identity.models import Patient
from identity.resolver import normalise_phone

INPUT = "mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"


class BookingRequestForm(forms.ModelForm):
    patient_id = forms.CharField(
        label="Patient ID (if known)",
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT, "placeholder": "GNH-2026-0142"}),
    )

    class Meta:
        model = BookingRequest
        fields = ["channel", "caller_name", "caller_phone", "raw_text"]
        labels = {"raw_text": "What the caller asked for (English or Kiswahili)", "caller_phone": "Caller phone"}
        widgets = {
            "channel": forms.Select(attrs={"class": INPUT}),
            "caller_name": forms.TextInput(attrs={"class": INPUT}),
            "caller_phone": forms.TextInput(attrs={"class": INPUT, "placeholder": "07xx xxx xxx"}),
            "raw_text": forms.Textarea(
                attrs={"class": INPUT, "rows": 3, "placeholder": "Nataka kuona daktari wa kliniki ya watoto…"}
            ),
        }

    def clean_caller_phone(self) -> str:
        raw = self.cleaned_data["caller_phone"]
        if not raw:
            return ""
        phone = normalise_phone(raw)
        if not phone:
            raise forms.ValidationError("Enter a Kenyan mobile number, e.g. 0712 345 678.")
        return phone

    def clean_patient_id(self) -> Patient | None:
        gnh_id = self.cleaned_data["patient_id"].strip().upper()
        if not gnh_id:
            return None
        patient = Patient.objects.filter(gnh_id=gnh_id).first()
        if patient is None:
            raise forms.ValidationError(f"No patient with ID {gnh_id}.")
        return patient

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("caller_name") and not cleaned.get("patient_id"):
            self.add_error("caller_name", "Enter the caller's name or a patient ID.")
        return cleaned
