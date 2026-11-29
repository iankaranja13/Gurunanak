"""Sidebar entries for identity. 03:30 rule: set enabled=False to hide a broken screen."""

from core.nav import NavItem
from core.roles import Role

NAV_ITEMS = [
    NavItem(
        "Register patient",
        "identity:register",
        "user-plus",
        roles=frozenset({Role.RECEPTIONIST, Role.ADMIN}),
        section="Front Desk",
        order=10,
        enabled=True,
    ),
    NavItem(
        "Duplicate review",
        "identity:review_queue",
        "git-compare",
        roles=frozenset({Role.SUPERVISOR, Role.DOCTOR, Role.NURSE, Role.ADMIN}),
        section="Admin & Quality",
        order=10,
        enabled=True,
    ),
    NavItem(
        "Resolver accuracy",
        "identity:accuracy",
        "target",
        roles=frozenset(),
        section="Admin & Quality",
        order=20,
        enabled=True,
    ),
]
