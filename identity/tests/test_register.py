"""Registration view tests. Owner: Ian."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import AuditLog
from core.roles import Role
from identity.models import MatchCandidate, Patient
from identity.services import create_patient

CLINICAL_WORDS = ("diagnos", "result", "malaria", "hiv", "haemogram", "admission", "ward")


class RegisterTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="rec", password="x", role=Role.RECEPTIONIST)
        self.client.force_login(self.user)
        self.mary = create_patient(
            first_name="Mary", middle_name="Wanjiru", last_name="Kamau", phone="254712345678", sex="F"
        )
        self.form = {"first_name": "Mary W.", "last_name": "Kamau", "phone": "0712 345 678", "sex": "F"}

    def test_partial_shows_known_duplicate_with_plain_reason(self):
        r = self.client.get(reverse("identity:register_check"), self.form, HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("may already exist as", html)
        self.assertIn(self.mary.gnh_id, html)
        self.assertIn("same phone", html)
        self.assertNotIn("254712345678", html)  # phone is masked
        for word in CLINICAL_WORDS:
            self.assertNotIn(word, html.lower(), word)
        self.assertEqual(Patient.objects.count(), 1)  # the check creates nothing

    def test_partial_with_too_little_input(self):
        r = self.client.get(reverse("identity:register_check"), {"first_name": "M"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(self.mary.gnh_id, r.content.decode())

    def test_post_rechecks_and_blocks_likely_duplicate_without_confirmation(self):
        r = self.client.post(reverse("identity:register"), self.form)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(Patient.objects.count(), 1)

    def test_create_despite_match_needs_reason_and_is_audited(self):
        r = self.client.post(
            reverse("identity:register"),
            {**self.form, "confirm_new": "on", "confirm_reason": "Twin sister, checked ID"},
        )
        self.assertEqual(r.status_code, 302)
        entry = AuditLog.objects.get(action="registration.created_new_despite_match")
        self.assertEqual(entry.details["reason"], "Twin sister, checked ID")
        self.assertEqual(entry.details["candidates"][0]["gnh_id"], self.mary.gnh_id)
        new = Patient.objects.get(gnh_id=entry.details["gnh_id"])
        self.assertTrue(MatchCandidate.objects.filter(patient_a=self.mary, patient_b=new).exists())

    def test_create_new_and_id_sequence(self):
        r = self.client.post(
            reverse("identity:register"),
            {"first_name": "Otieno", "last_name": "Ochieng", "phone": "0733 000 111", "sex": "M"},
        )
        self.assertEqual(r.status_code, 302)
        p = Patient.objects.get(last_name="Ochieng")
        year = self.mary.gnh_id.split("-")[1]
        self.assertEqual(p.gnh_id, f"GNH-{year}-0002")
        self.assertEqual(p.phone, "254733000111")
        self.assertTrue(AuditLog.objects.filter(action="registration.created_new", object_id=str(p.pk)).exists())

    def test_open_existing_is_audited_and_creates_nothing(self):
        r = self.client.post(reverse("identity:register"), {**self.form, "open_existing": self.mary.pk})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Patient.objects.count(), 1)
        entry = AuditLog.objects.get(action="registration.opened_existing")
        self.assertEqual(entry.details["gnh_id"], self.mary.gnh_id)

    def test_national_id_typed_with_spaces_is_found(self):
        mohamed = create_patient(first_name="Mohamed", last_name="Abdi", national_id="33190372")
        r = self.client.get(reverse("identity:register_check"), {"national_id": "3319 0372"})
        self.assertIn(mohamed.gnh_id, r.content.decode())

    def test_open_existing_with_bad_id_is_404_not_500(self):
        for bad in ("abc", "999999"):
            self.assertEqual(self.client.post(reverse("identity:register"), {"open_existing": bad}).status_code, 404)
        self.assertFalse(AuditLog.objects.filter(action="registration.opened_existing").exists())

    def test_permissions(self):
        for role in Role.values:
            u = get_user_model().objects.create_user(username=f"u-{role}", password="x", role=role)
            self.client.force_login(u)
            allowed = role in (Role.RECEPTIONIST, Role.SUPERVISOR, Role.ADMIN)
            for url in (reverse("identity:register"), reverse("identity:register_check")):
                self.assertEqual(self.client.get(url).status_code, 200 if allowed else 403, (role, url))
            r = self.client.post(reverse("identity:register"), {"first_name": "X", "last_name": "Y"})
            if not allowed:
                self.assertEqual(r.status_code, 403)
