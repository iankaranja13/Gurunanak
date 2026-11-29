"""Sidebar entries for frontdesk. 03:30 rule: set enabled=False to hide a broken screen."""

from core.nav import NavItem
from core.roles import Role

NAV_ITEMS = [
    NavItem(
        "Booking requests",
        "frontdesk:bookings",
        "calendar-plus",
        roles=frozenset({Role.RECEPTIONIST, Role.SUPERVISOR, Role.ADMIN}),
        section="Front Desk",
        order=20,
        enabled=True,
    ),
]
