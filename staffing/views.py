"""staffing views. Keep views thin: logic goes in services.py / engine modules."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.SUPERVISOR, Role.NURSE, Role.DOCTOR, Role.ADMIN)
def roster(request: HttpRequest) -> HttpResponse:
    # Owner: Arthur. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Roster & cover",
        owner="Arthur",
        problem="Problem 8 — staff roster, leave and cover",
        todo=[
            "Weekly roster with leave",
            "Sick call marks a shift uncovered",
            "Ranked cover list from staffing.cover.rank_cover() with reasons",
            "Offer → accept/decline cascades",
        ],
    )


@role_required(Role.SUPERVISOR, Role.NURSE, Role.DOCTOR, Role.ADMIN)
def leave(request: HttpRequest) -> HttpResponse:
    # Owner: Arthur. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Leave requests",
        owner="Arthur",
        problem="Problem 8 — leave with supervisor approval",
        todo=[
            "Leave request form",
            "Supervisor approve/reject, logged",
        ],
    )
