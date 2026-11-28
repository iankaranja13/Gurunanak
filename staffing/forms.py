from django import forms

from staffing.models import LeaveType, Staff

INPUT = "w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-azure focus:outline-none"


class LeaveForm(forms.Form):
    staff = forms.ModelChoiceField(queryset=Staff.objects.all(), required=False, label="Staff member")
    start_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date", "class": INPUT}))
    end_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date", "class": INPUT}))
    type = forms.ChoiceField(choices=LeaveType.choices, widget=forms.Select(attrs={"class": INPUT}))
    note = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 2, "class": INPUT, "placeholder": "Optional"}),
    )

    def __init__(self, *args, manager: bool, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["staff"].widget.attrs["class"] = INPUT
        if manager:
            self.fields["staff"].required = True
        else:
            del self.fields["staff"]

    def clean(self):
        data = super().clean()
        start, end = data.get("start_date"), data.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "The end date is before the start date.")
        return data
