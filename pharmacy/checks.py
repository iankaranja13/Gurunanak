"""Medicine-request fix list — owner: Arthur.

Required fields are an ASSUMPTION (question for the hospital panel); label them so in the UI.
Edit REQUIRED below to change the rules — it is the only place they live.
"""

from typing import Any

# ASSUMPTION, confirm with hospital: what a medicine request must contain before the pharmacy sees it.
# field on MedicineRequest → (label shown in the form, plain-language fix shown when it is missing)
REQUIRED: dict[str, tuple[str, str]] = {
    "medicine": ("Medicine name", "Add the medicine name"),
    "strength": ("Strength", "Add the strength (for example 500 mg)"),
    "form": ("Form", "Add the form (tablet, syrup, injection…)"),
    "reason": ("Reason for adding it", "Add the reason the hospital needs this medicine"),
    "attachment": ("Supporting document", "Attach the supporting document (motivation letter or evidence)"),
}

REQUIRED_FIELDS = tuple(REQUIRED)  # kept for callers that only need the names


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if hasattr(value, "name"):  # FieldFile / UploadedFile
        return not value.name
    return not value


def fix_list(request: Any) -> list[str]:
    """Plain-language list of what must be fixed before submission. Empty list = ready.

    `request` is a MedicineRequest (saved or not) or anything with the same attributes.
    """
    return [fix for field, (_, fix) in REQUIRED.items() if _is_blank(getattr(request, field, None))]
