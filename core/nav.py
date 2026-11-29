"""Navigation registry.

Each app declares its menu items in <app>/nav.py as NAV_ITEMS. The sidebar collects them,
filters by role and drops anything with enabled=False.

03:30 rule: to hide a broken screen, set enabled=False in that app's nav.py. Don't delete it.
"""

from dataclasses import dataclass, field
from importlib import import_module

from django.urls import NoReverseMatch, reverse

APPS_WITH_NAV = ["identity", "frontdesk", "clinical", "outreach", "staffing", "pharmacy", "core"]
SECTIONS = ["Home", "Front Desk", "Clinical Care", "Outreach", "Operations", "Admin & Quality"]


@dataclass(frozen=True)
class NavItem:
    label: str
    url_name: str  # namespaced, e.g. "identity:register"
    icon: str  # lucide icon name, e.g. "user-plus"
    roles: frozenset[str] = field(default_factory=frozenset)  # empty = every role
    section: str = "Front Desk"  # one of SECTIONS
    order: int = 100
    enabled: bool = True


def items_for(user) -> list[tuple[NavItem, str]]:
    role = getattr(user, "role", None)
    visible: list[tuple[NavItem, str]] = []
    for app in APPS_WITH_NAV:
        try:
            module = import_module(f"{app}.nav")
        except ModuleNotFoundError:
            continue
        for item in getattr(module, "NAV_ITEMS", []):
            if not item.enabled or (item.roles and role not in item.roles):
                continue
            try:
                visible.append((item, reverse(item.url_name)))
            except NoReverseMatch:
                continue
    return sorted(visible, key=lambda pair: (SECTIONS.index(pair[0].section), pair[0].order, pair[0].label))


NAV_ITEMS = [
    NavItem("Dashboard", "core:home", "layout-dashboard", section="Home", order=0),
    NavItem(
        "Audit log",
        "core:audit_log",
        "scroll-text",
        roles=frozenset({"admin", "supervisor"}),
        section="Admin & Quality",
        order=30,
    ),
]
