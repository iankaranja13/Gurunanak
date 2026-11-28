"""Sidebar entries for outreach. 03:30 rule: set enabled=False to hide a broken screen."""

from core.nav import NavItem
from core.roles import Role

NAV_ITEMS = [
    NavItem(
        "Health camps",
        "outreach:camps",
        "tent",
        roles=frozenset({Role.RECEPTIONIST, Role.NURSE, Role.SUPERVISOR, Role.ADMIN}),
        section="Tier 2",
        order=10,
        enabled=True,
    ),
    NavItem(
        "Discharge follow-up",
        "outreach:follow_ups",
        "phone-call",
        roles=frozenset({Role.RECEPTIONIST, Role.NURSE, Role.DOCTOR, Role.SUPERVISOR, Role.ADMIN}),
        section="Tier 2",
        order=20,
        enabled=True,
    ),
]
