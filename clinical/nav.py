"""Sidebar entries for clinical. 03:30 rule: set enabled=False to hide a broken screen."""

from core.nav import NavItem
from core.roles import Role

NAV_ITEMS = [
    NavItem(
        "Ward board", "clinical:ward_board", "bed-double", roles=frozenset(), section="Tier 1", order=10, enabled=True
    ),
    NavItem(
        "Patient chart",
        "clinical:chart_search",
        "file-heart",
        roles=frozenset({Role.NURSE, Role.DOCTOR, Role.LAB}),
        section="Tier 1",
        order=20,
        enabled=True,
    ),
    NavItem(
        "Where's my result?",
        "clinical:lab_status",
        "flask-conical",
        roles=frozenset(),
        section="Tier 2",
        order=30,
        enabled=True,
    ),
    NavItem(
        "Visit notes",
        "clinical:visit_notes",
        "notebook-pen",
        roles=frozenset({Role.DOCTOR, Role.NURSE}),
        section="Tier 2",
        order=40,
        enabled=True,
    ),
]
