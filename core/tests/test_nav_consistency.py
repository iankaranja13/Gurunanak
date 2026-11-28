from importlib import import_module

from django.test import SimpleTestCase
from django.urls import resolve, reverse

from core.nav import APPS_WITH_NAV
from core.roles import ALL_ROLES


class NavMatchesViewPermissionsTest(SimpleTestCase):
    """A menu entry must be shown to exactly the roles its view lets in.

    Otherwise people see links that 403, or can open pages they can't find.
    Fix by making the NavItem roles in <app>/nav.py match the view's @role_required.
    """

    def test_every_nav_item_matches_its_view(self):
        for app in APPS_WITH_NAV:
            for item in import_module(f"{app}.nav").NAV_ITEMS:
                view = resolve(reverse(item.url_name)).func
                allowed = getattr(view, "allowed_roles", None)
                if allowed is None:  # open to every signed-in user (e.g. home)
                    continue
                shown_to = item.roles or ALL_ROLES
                with self.subTest(item.url_name):
                    self.assertEqual(
                        set(shown_to),
                        set(allowed),
                        f"{item.url_name}: nav.py shows it to {sorted(shown_to)}, view allows {sorted(allowed)}",
                    )
