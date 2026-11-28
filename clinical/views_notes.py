"""clinical views — owner: Delton."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.DOCTOR, Role.NURSE)
def visit_notes(request: HttpRequest) -> HttpResponse:
    # Owner: Delton. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Visit notes",
        owner="Delton",
        problem="Problem 9 — visit notes",
        todo=[
            "Short notes sorted into sections by clinical.notes.sort_into_sections()",
            "Missing sections marked, nothing invented",
            "Clinician edits and signs",
        ],
    )
