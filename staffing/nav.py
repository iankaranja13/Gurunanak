"""Sidebar entries for staffing. 03:30 rule: set enabled=False to hide a broken screen."""

from core.nav import NavItem
from core.roles import Role

NAV_ITEMS = [
    NavItem(
        "Roster & cover",
        "staffing:roster",
        "calendar-clock",
        roles=frozenset({Role.SUPERVISOR, Role.NURSE, Role.DOCTOR, Role.ADMIN}),
        section="Operations",
        order=10,
        enabled=True,
    ),
    NavItem(
        "Leave requests",
        "staffing:leave",
        "plane",
        roles=frozenset({Role.SUPERVISOR, Role.NURSE, Role.DOCTOR, Role.ADMIN}),
        section="Operations",
        order=20,
        enabled=True,
    ),
]
