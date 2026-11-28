from datetime import date, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from clinical.models import Admission, Bed, Department, Ward
from core.models import AuditLog
from core.roles import Role
from frontdesk.models import Clinic
from identity.models import Band
from identity.resolver import FieldScore, MatchResult
from identity.services import create_patient
from outreach.models import Camp, CampReferral, FollowUp, FollowUpStatus, Outcome, ReferralStatus
from outreach.rules import follow_up_after_call, referral_after_no_answer, split_name


class RulesTest(SimpleTestCase):
    def test_worse_escalates_immediately(self):
        self.assertEqual(follow_up_after_call(Outcome.WORSE, 0, 2).status, FollowUpStatus.ESCALATED)

    def test_no_answer_escalates_only_at_max_attempts(self):
        self.assertEqual(follow_up_after_call(Outcome.NO_ANSWER, 1, 2).status, FollowUpStatus.DUE)
        self.assertEqual(follow_up_after_call(Outcome.NO_ANSWER, 2, 2).status, FollowUpStatus.ESCALATED)

    def test_answered_calls_close_the_task(self):
        for outcome in (Outcome.IMPROVED, Outcome.SAME, Outcome.RETURNED):
            self.assertEqual(follow_up_after_call(outcome, 1, 2).status, FollowUpStatus.DONE)

    def test_referral_unreachable_after_max_attempts(self):
        self.assertEqual(referral_after_no_answer(1, 2).status, ReferralStatus.WAITING)
        self.assertEqual(referral_after_no_answer(2, 2).status, ReferralStatus.UNREACHABLE)

    def test_split_name(self):
        self.assertEqual(split_name("Mary Wanjiru Kamau"), ("Mary", "Wanjiru", "Kamau"))
        self.assertEqual(split_name("  Otieno  "), ("Otieno", "", ""))
        self.assertEqual(split_name(""), ("", "", ""))


class OutreachFixture(TestCase):
    def setUp(self):
        User = get_user_model()
        self.doctor = User.objects.create_user("doc", password="x", role=Role.DOCTOR)
        self.nurse = User.objects.create_user("nur", password="x", role=Role.NURSE)
        self.reception = User.objects.create_user("rec", password="x", role=Role.RECEPTIONIST)
        dept = Department.objects.create(name="Medicine")
        self.clinic = Clinic.objects.create(name="Medical Outpatient", department=dept)
        self.bed = Bed.objects.create(ward=Ward.objects.create(name="Ward B", department=dept), label="B-04")
        self.patient = create_patient(first_name="Mary", middle_name="Wanjiru", last_name="Kamau", phone="254712345678")

    def admit(self, **kw) -> Admission:
        return Admission.objects.create(
            patient=self.patient, bed=self.bed, doctor=self.doctor, admitted_at=timezone.now(), **kw
        )


class DischargeCreatesFollowUpTest(OutreachFixture):
    def test_discharge_creates_exactly_one_follow_up(self):
        adm = self.admit(diagnosis="Pneumonia")
        self.assertFalse(FollowUp.objects.exists())
        adm.discharged_at = timezone.now()
        adm.save()
        adm.save()  # saving again must not duplicate
        f = FollowUp.objects.get()
        self.assertEqual((f.patient, f.doctor, f.next_clinic), (self.patient, self.doctor, self.clinic))
        self.assertEqual(f.due_date, timezone.localdate() + timedelta(days=7))
        self.assertTrue(AuditLog.objects.filter(action="outreach.follow_up_created").exists())

    def test_admission_inserted_already_discharged_is_left_to_its_creator(self):
        """Seed data inserts past stays already discharged and adds its own follow-up: no double task."""
        adm = self.admit(discharged_at=timezone.now())
        self.assertFalse(FollowUp.objects.exists())
        FollowUp.objects.create(admission=adm, patient=self.patient, due_date=timezone.localdate())
        adm.save()
        self.assertEqual(FollowUp.objects.count(), 1)

    def test_historical_discharge_without_follow_up_shows_in_backstop(self):
        self.admit(discharged_at=timezone.now())
        self.client.force_login(self.nurse)
        self.assertContains(self.client.get(reverse("outreach:follow_ups")), "Discharged without a follow-up task")


class FollowUpCallTest(OutreachFixture):
    def setUp(self):
        super().setUp()
        adm = self.admit(diagnosis="Pneumonia")
        adm.discharged_at = timezone.now()
        adm.save()
        self.f = FollowUp.objects.get()
        self.url = reverse("outreach:follow_up_detail", args=[self.f.pk])

    def call(self, outcome, **extra):
        return self.client.post(self.url, {"outcome": outcome, "service_rating": "", "note": "", **extra})

    def test_worse_goes_to_escalations_with_please_verify(self):
        self.client.force_login(self.nurse)
        self.call(Outcome.WORSE, service_rating="4")
        self.f.refresh_from_db()
        self.assertEqual(self.f.status, FollowUpStatus.ESCALATED)
        self.assertEqual(self.f.attempts.get().service_rating, 4)
        page = self.client.get(reverse("outreach:follow_ups") + "?tab=escalated").content.decode()
        self.assertIn("Patient reports feeling worse, please verify", page)
        self.assertNotIn("missed", page.lower())
        entry = AuditLog.objects.get(action="outreach.follow_up_call")
        self.assertEqual(entry.details["status_to"], FollowUpStatus.ESCALATED)

    def test_two_no_answers_escalate(self):
        self.client.force_login(self.nurse)
        self.call(Outcome.NO_ANSWER)
        self.f.refresh_from_db()
        self.assertEqual(self.f.status, FollowUpStatus.DUE)
        self.call(Outcome.NO_ANSWER)
        self.f.refresh_from_db()
        self.assertEqual(self.f.status, FollowUpStatus.ESCALATED)

    def test_reception_never_sees_diagnosis(self):
        self.client.force_login(self.reception)
        for url in (reverse("outreach:follow_ups"), self.url):
            self.assertNotIn("Pneumonia", self.client.get(url).content.decode())


def fake_candidates(query, limit=5):
    from identity.models import Patient

    p = Patient.objects.first()
    return [(p, MatchResult(88, Band.LIKELY, {"phone": FieldScore(30, "same phone")}))]


class CampReferralTest(OutreachFixture):
    def setUp(self):
        super().setUp()
        self.camp = Camp.objects.create(name="Eastleigh camp", date=date(2026, 11, 1), place="Eastleigh")

    def add(self):
        self.client.post(
            reverse("outreach:camp_detail", args=[self.camp.pk]),
            {
                "participant_name": "Mary W. Kamau",
                "participant_phone": "0712 345 678",
                "reason": "High BP 170/100",
                "referred_to": self.clinic.pk,
            },
        )
        return CampReferral.objects.get()

    @mock.patch("outreach.services.find_candidates", side_effect=fake_candidates)
    def test_add_suggest_link_and_undo(self, _):
        self.client.force_login(self.nurse)
        r = self.add()
        self.assertEqual(r.participant_phone, "254712345678")
        self.assertIsNone(r.linked_patient)  # never auto-linked
        page = self.client.get(reverse("outreach:referral_detail", args=[r.pk])).content.decode()
        self.assertIn("88%", page)
        self.assertIn("same phone", page)
        self.client.post(reverse("outreach:referral_link", args=[r.pk]), {"gnh_id": self.patient.gnh_id, "score": "88"})
        r.refresh_from_db()
        self.assertEqual(r.linked_patient, self.patient)
        self.assertEqual(AuditLog.objects.get(action="outreach.referral_linked").details["score"], 88)
        self.client.post(reverse("outreach:referral_unlink", args=[r.pk]))
        r.refresh_from_db()
        self.assertIsNone(r.linked_patient)

    @mock.patch("outreach.services.find_candidates", side_effect=NotImplementedError)
    def test_works_before_resolver_is_ready(self, _):
        self.client.force_login(self.nurse)
        r = self.add()
        resp = self.client.get(reverse("outreach:referral_detail", args=[r.pk]))
        self.assertContains(resp, "Link by Patient ID")

    @mock.patch("outreach.services.find_candidates", return_value=[])
    def test_call_list_and_unreachable(self, _):
        self.client.force_login(self.reception)
        r = self.add()
        self.assertContains(self.client.get(reverse("outreach:camps")), "Mary W. Kamau")
        for _i in range(2):
            self.client.post(reverse("outreach:referral_no_answer", args=[r.pk]), {"next": "http://evil.example/"})
        r.refresh_from_db()
        self.assertEqual(r.status, ReferralStatus.UNREACHABLE)
        self.assertContains(self.client.get(reverse("outreach:camps")), "Still waiting · 0 people")

    @mock.patch("outreach.services.find_candidates", return_value=[])
    def test_next_redirect_stays_on_site(self, _):
        self.client.force_login(self.nurse)
        r = self.add()
        resp = self.client.post(
            reverse("outreach:referral_status", args=[r.pk]), {"status": "booked", "next": "http://evil.example/"}
        )
        self.assertEqual(resp.url, reverse("outreach:referral_detail", args=[r.pk]))

    @mock.patch("outreach.services.find_candidates", return_value=[])
    def test_referral_reason_hidden_from_reception(self, _):
        self.client.force_login(self.nurse)
        r = self.add()
        self.assertContains(self.client.get(reverse("outreach:referral_detail", args=[r.pk])), "High BP")
        self.client.force_login(self.reception)
        self.assertNotContains(self.client.get(reverse("outreach:referral_detail", args=[r.pk])), "High BP")


class DischargeButtonTest(OutreachFixture):
    def setUp(self):
        super().setUp()
        self.adm = self.admit(diagnosis="Pneumonia")
        self.url = reverse("outreach:discharge", args=[self.adm.pk])
        self.eye = Clinic.objects.create(name="Eye Clinic", department=self.clinic.department)

    def post(self, **extra):
        data = {"due_in_days": "3", "next_clinic": self.eye.pk, "confirm": "on", **extra}
        return self.client.post(self.url, data)

    def test_nurse_discharges_and_follow_up_uses_their_choices(self):
        self.client.force_login(self.nurse)
        page = self.client.get(self.url)
        self.assertContains(page, self.patient.gnh_id)
        self.assertNotContains(page, "Pneumonia")  # no diagnosis needed to discharge
        resp = self.post(next="/clinical/wards/")
        self.assertEqual(resp.url, "/clinical/wards/")
        self.adm.refresh_from_db()
        self.assertIsNotNone(self.adm.discharged_at)
        f = FollowUp.objects.get()
        self.assertEqual((f.next_clinic, f.due_date), (self.eye, timezone.localdate() + timedelta(days=3)))
        self.assertEqual(AuditLog.objects.get(action="outreach.follow_up_created").who, self.nurse)
        self.assertEqual(AuditLog.objects.get(action="outreach.discharged").who, self.nurse)

    def test_confirmation_required(self):
        self.client.force_login(self.nurse)
        self.post(confirm="")
        self.adm.refresh_from_db()
        self.assertIsNone(self.adm.discharged_at)

    def test_second_discharge_changes_nothing(self):
        self.client.force_login(self.nurse)
        self.post()
        first = Admission.objects.get().discharged_at
        self.post()
        self.assertEqual(Admission.objects.get().discharged_at, first)
        self.assertEqual(FollowUp.objects.count(), 1)

    def test_offsite_next_is_ignored(self):
        self.client.force_login(self.nurse)
        self.assertEqual(self.post(next="https://evil.example/").url, reverse("outreach:follow_ups"))

    def test_reception_cannot_discharge(self):
        self.client.force_login(self.reception)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.post().status_code, 403)
        page = self.client.get(reverse("outreach:follow_ups") + "?tab=ward").content.decode()
        self.assertNotIn(self.url, page)
        self.assertNotIn("On the ward", page)

    def test_ward_tab_lists_patient_with_button(self):
        self.client.force_login(self.doctor)
        self.assertContains(self.client.get(reverse("outreach:follow_ups") + "?tab=ward"), self.url)
