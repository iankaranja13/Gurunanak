from itertools import groupby

from django.http import HttpRequest

from core.nav import items_for
from core.permissions import can_see_clinical


def shell(request: HttpRequest) -> dict:
    """Sidebar, role badge and clinical flag for base.html."""
    user = request.user
    if not user.is_authenticated:
        return {}
    items = items_for(user)
    sections = [(name, list(group)) for name, group in groupby(items, key=lambda pair: pair[0].section)]
    return {
        "nav_sections": sections,
        "can_see_clinical": can_see_clinical(user),
    }
