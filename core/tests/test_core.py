from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.audit import log
from core.models import AuditLog
from core.nav import items_for
from core.roles import Role
from identity.resolver import normalise_phone
from identity.services import create_patient, next_gnh_id


class AuditLogTest(TestCase):
    def test_entries_are_append_only(self):
        entry = log(None, "test.action", note="x")
        with self.assertRaises(ValueError):
            entry.save()
        with self.assertRaises(ValueError):
            entry.delete()
        self.assertEqual(AuditLog.objects.count(), 1)


class PatientNumberingTest(TestCase):
    def test_gnh_ids_are_sequential_per_year(self):
        a = create_patient(first_name="Mary", last_name="Kamau")
        b = create_patient(first_name="John", last_name="Otieno")
        year = a.gnh_id.split("-")[1]
        self.assertEqual(a.gnh_id, f"GNH-{year}-0001")
        self.assertEqual(b.gnh_id, f"GNH-{year}-0002")
        self.assertEqual(next_gnh_id(1999), "GNH-1999-0001")


class PhoneNormaliseTest(TestCase):
    def test_kenyan_formats_normalise_to_2547(self):
        for raw in ("0712 345 678", "+254712345678", "254712345678", "712345678"):
            self.assertEqual(normalise_phone(raw), "254712345678", raw)
        self.assertEqual(normalise_phone("12"), "")


class NavAndLoginTest(TestCase):
    def test_reception_does_not_see_clinical_chart(self):
        user = get_user_model().objects.create_user(username="r", password="x", role=Role.RECEPTIONIST)
        names = {item.url_name for item, _ in items_for(user)}
        self.assertIn("identity:register", names)
        self.assertNotIn("clinical:chart_search", names)

    def test_anonymous_users_are_sent_to_login(self):
        response = self.client.get(reverse("core:home"))
        self.assertRedirects(response, f"{reverse('core:login')}?next=/")
