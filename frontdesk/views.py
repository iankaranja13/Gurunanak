"""frontdesk views. Keep views thin: logic goes in services.py / engine modules."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.RECEPTIONIST, Role.SUPERVISOR, Role.ADMIN)
def bookings(request: HttpRequest) -> HttpResponse:
    # Owner: Nelson. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Booking requests",
        owner="Nelson",
        problem="Problem 4 — booking requests that slip",
        todo=[
            "Request form in English or Kiswahili",
            "frontdesk.keywords.match_clinic() suggests the clinic",
            "Free slots, one-click confirm",
            "Unconfirmed requests show age in hours",
        ],
    )
