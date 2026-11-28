from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import AuditLog
from core.roles import Role
from identity import review
from identity.models import Band, Decision, MatchCandidate, MatchDecision, Patient, PersonLink
from identity.services import create_patient, linked_records


def key(patient: Patient):
    return PersonLink.objects.get(patient=patient).person_key


class ReviewDecisionTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="s", password="x", role=Role.SUPERVISOR)
        self.a = create_patient(first_name="Mary", middle_name="Wanjiru", last_name="Kamau", phone="254722431908")
        self.b = create_patient(first_name="Mary", middle_name="W.", last_name="Kamau", phone="254722431908")
        self.c = create_patient(first_name="Mary", last_name="Kamau", phone="254722431908")
        self.ab = MatchCandidate.objects.create(patient_a=self.a, patient_b=self.b, score=92, band=Band.LIKELY)
        self.bc = MatchCandidate.objects.create(patient_a=self.b, patient_b=self.c, score=70, band=Band.REVIEW)

    def test_link_shares_key_and_never_touches_records(self):
        before = list(Patient.objects.order_by("pk").values())
        review.decide(self.ab, Decision.LINK, self.user, note="same phone")
        self.assertEqual(key(self.a), key(self.b))
        self.assertNotEqual(key(self.a), key(self.c))
        self.assertEqual(set(linked_records(self.a)), {self.a, self.b})
        self.assertEqual(list(Patient.objects.order_by("pk").values()), before)
        self.assertEqual(AuditLog.objects.filter(action="identity.review.link").count(), 1)

    def test_reverse_splits_again_and_keeps_the_row(self):
        decision = review.decide(self.ab, Decision.LINK, self.user)
        review.reverse(decision, self.user, reason="wrong patient")
        self.assertNotEqual(key(self.a), key(self.b))
        decision.refresh_from_db()
        self.assertIsNotNone(decision.reversed_at)
        self.assertEqual(MatchDecision.objects.count(), 1)
        self.assertTrue(AuditLog.objects.filter(action="identity.review.reversed").exists())

    def test_reversing_one_link_in_a_chain_only_splits_that_link(self):
        review.decide(self.ab, Decision.LINK, self.user)
        second = review.decide(self.bc, Decision.LINK, self.user)
        self.assertEqual(len({key(self.a), key(self.b), key(self.c)}), 1)
        review.reverse(second, self.user)
        self.assertEqual(key(self.a), key(self.b))
        self.assertNotEqual(key(self.b), key(self.c))

    def test_new_decision_replaces_the_old_one(self):
        review.decide(self.ab, Decision.LINK, self.user)
        review.decide(self.ab, Decision.KEEP_SEPARATE, self.user)
        self.assertNotEqual(key(self.a), key(self.b))
        self.assertEqual(self.ab.decisions.filter(reversed_at__isnull=True).count(), 1)
        self.assertEqual(review.active_decision(self.ab).decision, Decision.KEEP_SEPARATE)


class ReviewScreenTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.supervisor = User.objects.create_user(username="s", password="x", role=Role.SUPERVISOR)
        self.reception = User.objects.create_user(username="r", password="x", role=Role.RECEPTIONIST)
        a = create_patient(first_name="Peter", middle_name="Otieno", last_name="Ouma", national_id="23456789")
        b = create_patient(first_name="Peter", middle_name="Otiyeno", last_name="Ouma", national_id="23456789")
        self.candidate = MatchCandidate.objects.create(
            patient_a=a,
            patient_b=b,
            score=100,
            band=Band.LIKELY,
            reasons={
                "name": {"points": 35, "note": "same name"},
                "national_id": {"points": 30, "note": "same national ID"},
            },
        )

    def test_queue_detail_decide_and_undo(self):
        self.client.force_login(self.supervisor)
        queue = self.client.get(reverse("identity:review_queue"))
        self.assertContains(queue, "GNH-")
        self.assertContains(queue, "same name")

        detail = self.client.get(reverse("identity:review_detail", args=[self.candidate.pk]))
        self.assertContains(detail, "Why we matched these")
        self.assertContains(detail, "same national ID")
        self.assertContains(detail, "+30")

        self.client.post(
            reverse("identity:review_decide", args=[self.candidate.pk]), {"decision": "link", "note": "ok"}
        )
        decision = MatchDecision.objects.get()
        self.assertEqual(decision.decision, Decision.LINK)
        self.assertEqual(self.client.get(reverse("identity:review_queue")).context["counts"]["open"], 0)

        self.client.post(reverse("identity:review_reverse", args=[decision.pk]), {"reason": "checked again"})
        decision.refresh_from_db()
        self.assertIsNotNone(decision.reversed_at)
        self.assertEqual(self.client.get(reverse("identity:review_queue")).context["counts"]["open"], 1)

    def test_not_sure_stays_in_the_open_tab(self):
        self.client.force_login(self.supervisor)
        self.client.post(reverse("identity:review_decide", args=[self.candidate.pk]), {"decision": "unsure"})
        self.assertEqual(self.client.get(reverse("identity:review_queue")).context["counts"]["open"], 1)

    def test_bad_decision_and_get_are_rejected(self):
        self.client.force_login(self.supervisor)
        self.client.post(reverse("identity:review_decide", args=[self.candidate.pk]), {"decision": "merge"})
        self.assertEqual(MatchDecision.objects.count(), 0)
        self.assertEqual(self.client.get(reverse("identity:review_decide", args=[self.candidate.pk])).status_code, 405)

    def test_reception_is_blocked_everywhere(self):
        self.client.force_login(self.reception)
        self.assertEqual(self.client.get(reverse("identity:review_detail", args=[self.candidate.pk])).status_code, 403)
        response = self.client.post(reverse("identity:review_decide", args=[self.candidate.pk]), {"decision": "link"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(MatchDecision.objects.count(), 0)
