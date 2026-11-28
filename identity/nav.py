"""Sidebar entries for identity. 03:30 rule: set enabled=False to hide a broken screen."""

from core.nav import NavItem
from core.roles import Role

NAV_ITEMS = [
    NavItem(
        "Register patient",
        "identity:register",
        "user-plus",
        roles=frozenset({Role.RECEPTIONIST, Role.ADMIN}),
        section="Tier 1",
        order=10,
        enabled=True,
    ),
    NavItem(
        "Review queue",
        "identity:review_queue",
        "git-compare",
        roles=frozenset({Role.SUPERVISOR, Role.DOCTOR, Role.NURSE, Role.ADMIN}),
        section="Tier 1",
        order=20,
        enabled=True,
    ),
    NavItem("Accuracy", "identity:accuracy", "target", roles=frozenset(), section="Tier 1", order=30, enabled=True),
]
