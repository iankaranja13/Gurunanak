from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import resolve, reverse

from core.roles import Role

SCREENS = ["camps", "follow_ups"]


class OutreachScreensTest(TestCase):
    def test_every_screen_allows_its_roles_and_blocks_the_rest(self):
        user_model = get_user_model()
        for role in Role.values:
            self.client.force_login(user_model.objects.create_user(username=f"t-{role}", password="x", role=role))
            for name in SCREENS:
                url = reverse(f"outreach:{name}")
                expected = 200 if role in resolve(url).func.allowed_roles else 403
                self.assertEqual(self.client.get(url).status_code, expected, f"{role} on outreach:{name}")
