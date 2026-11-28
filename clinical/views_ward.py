"""clinical views — owner: Mike."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.DOCTOR, Role.LAB, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN)
def ward_board(request: HttpRequest) -> HttpResponse:
    # Owner: Mike. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Ward board",
        owner="Mike",
        problem="Problem 1 — ward board with same-name alert",
        todo=[
            "Patients by bed",
            "Red banner on both cards for similar names: age, bed, doctor, ID",
            "Who is on shift",
            "No diagnosis for non-clinical roles",
        ],
    )
