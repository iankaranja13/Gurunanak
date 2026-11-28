"""identity views — owner: Delton."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.SUPERVISOR, Role.DOCTOR, Role.NURSE, Role.ADMIN)
def review_queue(request: HttpRequest) -> HttpResponse:
    # Owner: Delton. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Review queue",
        owner="Delton",
        problem="Problem 1 — resolver review queue",
        todo=[
            "Side-by-side records with points per field ('why we matched')",
            "Link / Keep separate / Not sure — never merge or delete",
            "Every decision logged and reversible",
        ],
    )
