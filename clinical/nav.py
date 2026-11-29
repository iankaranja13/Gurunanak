"""Sidebar entries for clinical. 03:30 rule: set enabled=False to hide a broken screen."""

from core.nav import NavItem
from core.roles import Role

NAV_ITEMS = [
    NavItem(
        "Ward board",
        "clinical:ward_board",
        "bed-double",
        roles=frozenset(),
        section="Clinical Care",
        order=10,
        enabled=True,
    ),
    NavItem(
        "Patient chart",
        "clinical:chart_search",
        "file-heart",
        roles=frozenset({Role.NURSE, Role.DOCTOR, Role.LAB}),
        section="Clinical Care",
        order=20,
        enabled=True,
    ),
    NavItem(
        "Visit notes",
        "clinical:visit_notes",
        "notebook-pen",
        roles=frozenset({Role.DOCTOR, Role.NURSE}),
        section="Clinical Care",
        order=30,
        enabled=True,
    ),
    NavItem(
        "Lab tracking",
        "clinical:lab_status",
        "flask-conical",
        roles=frozenset(),
        section="Clinical Care",
        order=40,
        enabled=True,
    ),
]
