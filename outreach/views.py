"""outreach views. Keep views thin: logic goes in services.py / engine modules."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.SUPERVISOR, Role.ADMIN)
def camps(request: HttpRequest) -> HttpResponse:
    # Owner: Rich. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Health camps",
        owner="Rich",
        problem="Problem 5 — lost after the health camp",
        todo=[
            "Camps, participants, referrals",
            "Link referral to patient via identity.resolver",
            "Status booked / waiting / unreachable and a call list",
        ],
    )


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.SUPERVISOR, Role.ADMIN)
def follow_ups(request: HttpRequest) -> HttpResponse:
    # Owner: Rich. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Discharge follow-up",
        owner="Rich",
        problem="Problem 2 — follow-up after discharge",
        todo=[
            "Follow-up task created at discharge",
            "Call log with outcome and service rating",
            "Escalation list for 'worse' or no answer after 2 tries — 'please verify'",
        ],
    )
