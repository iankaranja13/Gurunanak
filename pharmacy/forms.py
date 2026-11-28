from django import forms
from django.core.validators import FileExtensionValidator

from pharmacy.checks import REQUIRED
from pharmacy.models import MedicineRequest

INPUT = "w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-azure focus:outline-none"
MAX_UPLOAD_MB = 5
ALLOWED_EXTENSIONS = ["pdf", "jpg", "jpeg", "png", "txt", "doc", "docx"]
FORM_CHOICES = [
    "",
    "tablet",
    "capsule",
    "syrup",
    "suspension",
    "injection",
    "infusion",
    "cream",
    "ointment",
    "drops",
    "inhaler",
]


class MedicineRequestForm(forms.ModelForm):
    """Every field is optional here: the fix list (pharmacy.checks) decides what is missing."""

    form = forms.ChoiceField(
        required=False,
        choices=[(c, c.capitalize() if c else "Choose…") for c in FORM_CHOICES],
        widget=forms.Select(attrs={"class": INPUT}),
    )
    attachment = forms.FileField(
        required=False,
        validators=[FileExtensionValidator(ALLOWED_EXTENSIONS)],
        widget=forms.ClearableFileInput(attrs={"class": "text-sm"}),
        help_text=f"PDF, image, Word or text, up to {MAX_UPLOAD_MB} MB.",
    )

    class Meta:
        model = MedicineRequest
        fields = ["medicine", "strength", "form", "reason", "attachment"]
        widgets = {
            "medicine": forms.TextInput(attrs={"class": INPUT, "placeholder": "e.g. Empagliflozin"}),
            "strength": forms.TextInput(attrs={"class": INPUT, "placeholder": "e.g. 10 mg"}),
            "reason": forms.Textarea(attrs={"class": INPUT, "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.required = False
            if name in REQUIRED:
                field.label = REQUIRED[name][0]
        # Keep an existing value selectable even if it is not in the list (e.g. seed data).
        current = self.initial.get("form") or (self.instance.form if self.instance else "")
        if current and current not in FORM_CHOICES:
            self.fields["form"].choices += [(current, current)]

    def clean_attachment(self):
        f = self.cleaned_data.get("attachment")
        if f and hasattr(f, "size") and f.size > MAX_UPLOAD_MB * 1024 * 1024:
            raise forms.ValidationError(f"The file is larger than {MAX_UPLOAD_MB} MB.")
        return f


class ReturnForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={"class": INPUT, "rows": 2}), max_length=1000)
