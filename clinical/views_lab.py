"""clinical views — owner: Nelson."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.DOCTOR, Role.LAB, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN)
def lab_status(request: HttpRequest) -> HttpResponse:
    # Owner: Nelson. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Where's my result?",
        owner="Nelson",
        problem="Problem 6 — lab order status",
        todo=[
            "Step timeline ordered → collected → processing → ready → reviewed",
            "Desk to ask + stale flag from core.timers",
            "Reception never sees results",
        ],
    )
