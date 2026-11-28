"""Sidebar entries for pharmacy. 03:30 rule: set enabled=False to hide a broken screen."""

from core.nav import NavItem
from core.roles import Role

NAV_ITEMS = [
    NavItem(
        "Medicine requests",
        "pharmacy:medicine_requests",
        "pill",
        roles=frozenset({Role.DOCTOR, Role.NURSE, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN}),
        section="Tier 2",
        order=10,
        enabled=True,
    ),
]
