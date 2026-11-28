from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from clinical.models import Admission, Bed, Department, Ward
from core.models import AuditLog
from core.roles import Role
from frontdesk.models import Clinic
from identity.services import create_patient
from outreach.models import ContactAttempt, FollowUp, FollowUpStatus, Outcome


class DischargeFollowUpTest(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.reception = user_model.objects.create_user(username="fu-rec", password="x", role=Role.RECEPTIONIST)
        self.nurse = user_model.objects.create_user(username="fu-nurse", password="x", role=Role.NURSE)
        self.doctor = user_model.objects.create_user(username="fu-doc", password="x", role=Role.DOCTOR)
        self.lab = user_model.objects.create_user(username="fu-lab", password="x", role=Role.LAB)

        dept = Department.objects.create(name="Medicine")
        ward = Ward.objects.create(name="Ward B", department=dept)
        bed = Bed.objects.create(ward=ward, label="B-01")
        clinic = Clinic.objects.create(name="Medical Outpatient", department=dept)
        self.patient = create_patient(first_name="Omar", last_name="Hassan", phone="254712345678")
        admission = Admission.objects.create(
            patient=self.patient,
            bed=bed,
            doctor=self.doctor,
            diagnosis="PRIVATE_DIAGNOSIS_TEXT",
            admitted_at=timezone.now() - timedelta(days=5),
            discharged_at=timezone.now() - timedelta(days=2),
        )
        self.follow_up = FollowUp.objects.create(
            admission=admission,
            patient=self.patient,
            due_date=date.today(),
            next_clinic=clinic,
            doctor=self.doctor,
        )

    def test_permissions_enforce_allowed_roles(self):
        self.client.force_login(self.lab)
        self.assertEqual(self.client.get(reverse("outreach:follow_ups")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("outreach:follow_up_attempt", args=[self.follow_up.pk])).status_code, 403
        )
        self.assertEqual(
            self.client.post(reverse("outreach:follow_up_resolve", args=[self.follow_up.pk])).status_code, 403
        )

    def test_reception_never_sees_diagnosis_while_nurse_can(self):
        self.client.force_login(self.reception)
        rec_body = self.client.get(reverse("outreach:follow_ups")).content.decode()
        self.assertIn(self.patient.gnh_id, rec_body)
        self.assertNotIn("PRIVATE_DIAGNOSIS_TEXT", rec_body)

        self.client.force_login(self.nurse)
        nurse_body = self.client.get(reverse("outreach:follow_ups")).content.decode()
        self.assertIn("PRIVATE_DIAGNOSIS_TEXT", nurse_body)

    def test_improved_call_marks_done_and_audits(self):
        self.client.force_login(self.reception)
        resp = self.client.post(
            reverse("outreach:follow_up_attempt", args=[self.follow_up.pk]),
            {"outcome": Outcome.IMPROVED, "service_rating": "5", "note": "Feeling much better"},
        )
        self.assertRedirects(resp, reverse("outreach:follow_ups"))
        self.follow_up.refresh_from_db()
        self.assertEqual(self.follow_up.status, FollowUpStatus.DONE)
        self.assertEqual(ContactAttempt.objects.filter(follow_up=self.follow_up, service_rating=5).count(), 1)
        self.assertTrue(
            AuditLog.objects.filter(
                who=self.reception, action="outreach.followup.attempt", object_id=str(self.follow_up.pk)
            ).exists()
        )

    def test_worse_outcome_escalates_with_please_verify(self):
        self.client.force_login(self.reception)
        resp = self.client.post(
            reverse("outreach:follow_up_attempt", args=[self.follow_up.pk]),
            {"outcome": Outcome.WORSE, "service_rating": "3", "note": "Fever returned"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(resp.status_code, 200)
        self.follow_up.refresh_from_db()
        self.assertEqual(self.follow_up.status, FollowUpStatus.ESCALATED)
        self.assertIn("please verify", resp.content.decode())

    def test_two_no_answers_escalate_and_can_be_resolved(self):
        self.client.force_login(self.reception)
        url = reverse("outreach:follow_up_attempt", args=[self.follow_up.pk])

        # First no-answer stays DUE
        self.client.post(url, {"outcome": Outcome.NO_ANSWER})
        self.follow_up.refresh_from_db()
        self.assertEqual(self.follow_up.status, FollowUpStatus.DUE)

        # Second no-answer reaches followup.max_attempts (2) and escalates
        self.client.post(url, {"outcome": Outcome.NO_ANSWER})
        self.follow_up.refresh_from_db()
        self.assertEqual(self.follow_up.status, FollowUpStatus.ESCALATED)

        # Resolve escalation
        self.client.force_login(self.nurse)
        resp = self.client.post(reverse("outreach:follow_up_resolve", args=[self.follow_up.pk]))
        self.assertRedirects(resp, reverse("outreach:follow_ups"))
        self.follow_up.refresh_from_db()
        self.assertEqual(self.follow_up.status, FollowUpStatus.DONE)
        self.assertTrue(
            AuditLog.objects.filter(
                who=self.nurse, action="outreach.followup.resolved", object_id=str(self.follow_up.pk)
            ).exists()
        )
