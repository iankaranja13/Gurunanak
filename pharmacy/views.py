"""pharmacy views. Keep views thin: logic goes in services.py / engine modules."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.DOCTOR, Role.NURSE, Role.PHARMACIST, Role.SUPERVISOR)
def medicine_requests(request: HttpRequest) -> HttpResponse:
    # Owner: Arthur. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Medicine requests",
        owner="Arthur",
        problem="Problem 7 — medicine requests sent back",
        todo=[
            "Form checks required fields and attachments via pharmacy.checks.fix_list()",
            "Fix list shown before submission",
            "Pharmacist approves or returns with a reason",
        ],
    )
