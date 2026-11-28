"""End-to-end staffing tests on the real seed data (seed_demo): sick call → ranked list → offers."""

import io

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog, User
from staffing import services
from staffing.cover import evaluate_shift
from staffing.models import CoverOffer, LeaveRequest, LeaveStatus, OfferStatus, Shift, ShiftStatus, Staff


class SeededTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", "--no-files", stdout=io.StringIO())
        cls.supervisor = User.objects.get(username="supervisor")
        cls.nurse_user = User.objects.get(username="nurse")  # Esther Chebet, Ward B

    def tonight_ward_b(self) -> Shift:
        return Shift.objects.select_related("ward", "staff").get(
            ward__name="Ward B", start__date=timezone.localdate(), start__hour__gte=17
        )

    def htmx_post(self, user, url, data=None):
        self.client.force_login(user)
        return self.client.post(url, data or {}, HTTP_HX_REQUEST="true")


class DemoStoryTest(SeededTestCase):
    def test_sick_call_ranking_excludes_leave_and_accept_fills_shift(self):
        shift = self.tonight_ward_b()
        absent = shift.staff
        self.htmx_post(self.supervisor, reverse("staffing:sick_call", args=[shift.pk]))
        shift.refresh_from_db()
        self.assertEqual(shift.status, ShiftStatus.UNCOVERED)
        self.assertIsNone(shift.staff)
        self.assertTrue(AuditLog.objects.filter(action="staffing.sick_call", object_id=str(shift.pk)).exists())
        self.assertTrue(AuditLog.objects.filter(action="staffing.shift_uncovered", object_id=str(shift.pk)).exists())

        result = evaluate_shift(shift)
        ranked = [c.staff_name for c in result.ranked]
        self.assertTrue(ranked, "seed data should give at least one cover candidate")
        self.assertNotIn("Joyce Akoth", ranked)  # approved leave
        self.assertNotIn(absent.name, ranked)  # the person who called in sick
        joyce = next(e for e in result.excluded if e.staff_name == "Joyce Akoth")
        self.assertIn("On approved leave", joyce.reasons)
        for c in result.ranked:
            self.assertTrue(any("this week" in r for r in c.reasons))

        self.htmx_post(self.supervisor, reverse("staffing:offer_next", args=[shift.pk]))
        offer = CoverOffer.objects.get(shift=shift, status=OfferStatus.PENDING)
        self.assertEqual(offer.staff.name, ranked[0])
        self.assertEqual(offer.rank, 1)
        self.assertTrue(offer.reasons)

        self.htmx_post(self.supervisor, reverse("staffing:respond_offer", args=[offer.pk]), {"answer": "accept"})
        shift.refresh_from_db()
        self.assertEqual(shift.status, ShiftStatus.COVERED)
        self.assertEqual(shift.staff_id, offer.staff_id)
        self.assertTrue(shift.is_extra)
        self.assertTrue(AuditLog.objects.filter(action="staffing.shift_filled", object_id=str(shift.pk)).exists())
        self.assertTrue(AuditLog.objects.filter(action="staffing.cover_accepted").exists())

    def test_decline_cascades_to_next_ranked(self):
        shift = services.sick_call(self.supervisor, self.tonight_ward_b())
        ranked = list(evaluate_shift(shift).ranked)
        self.assertGreaterEqual(len(ranked), 2)
        first = services.offer_next(self.supervisor, shift)
        nxt = services.decline_offer(self.supervisor, first)
        first.refresh_from_db()
        self.assertEqual(first.status, OfferStatus.DECLINED)
        self.assertEqual(nxt.staff_id, ranked[1].staff_id)
        self.assertEqual(nxt.status, OfferStatus.PENDING)
        self.assertTrue(AuditLog.objects.filter(action="staffing.cover_declined").exists())
        self.assertEqual(AuditLog.objects.filter(action="staffing.cover_offered").count(), 2)

    def test_cascade_ends_when_everyone_declines(self):
        shift = services.sick_call(self.supervisor, self.tonight_ward_b())
        offer = services.offer_next(self.supervisor, shift)
        while offer is not None:
            offer = services.decline_offer(self.supervisor, offer)
        shift.refresh_from_db()
        self.assertEqual(shift.status, ShiftStatus.UNCOVERED)
        self.assertTrue(AuditLog.objects.filter(action="staffing.cover_list_exhausted").exists())

    def test_accept_closes_other_pending_offers_and_cannot_be_repeated(self):
        shift = services.sick_call(self.supervisor, self.tonight_ward_b())
        offer = services.offer_next(self.supervisor, shift)
        services.accept_offer(self.supervisor, offer)
        with self.assertRaises(services.ServiceError):
            services.accept_offer(self.supervisor, offer)
        with self.assertRaises(services.ServiceError):
            services.offer_next(self.supervisor, shift)


class PermissionTest(SeededTestCase):
    def test_non_supervisor_cannot_approve_leave(self):
        pending = LeaveRequest.objects.filter(status=LeaveStatus.PENDING).first()
        for username in ("nurse", "doctor"):
            response = self.htmx_post(
                User.objects.get(username=username),
                reverse("staffing:leave_decide", args=[pending.pk]),
                {"decision": "approve"},
            )
            self.assertEqual(response.status_code, 403)
        pending.refresh_from_db()
        self.assertEqual(pending.status, LeaveStatus.PENDING)
        with self.assertRaises(services.ServiceError):
            services.decide_leave(self.nurse_user, pending, approve=True)

    def test_supervisor_approves_leave_and_it_is_audited(self):
        pending = LeaveRequest.objects.filter(status=LeaveStatus.PENDING).first()
        self.htmx_post(self.supervisor, reverse("staffing:leave_decide", args=[pending.pk]), {"decision": "approve"})
        pending.refresh_from_db()
        self.assertEqual(pending.status, LeaveStatus.APPROVED)
        self.assertEqual(pending.approved_by, self.supervisor)
        self.assertTrue(AuditLog.objects.filter(action="staffing.leave_approved", object_id=str(pending.pk)).exists())

    def test_nurse_submits_own_leave_as_pending(self):
        self.client.force_login(self.nurse_user)
        today = timezone.localdate()
        self.client.post(
            reverse("staffing:leave"),
            {"start_date": today, "end_date": today, "type": "annual", "note": "Family event"},
        )
        esther = Staff.objects.get(user=self.nurse_user)
        leave = LeaveRequest.objects.filter(staff=esther).latest("pk")
        self.assertEqual(leave.status, LeaveStatus.PENDING)
        entry = AuditLog.objects.get(action="staffing.leave_requested", object_id=str(leave.pk))
        self.assertEqual(entry.details["note"], "Family event")

    def test_nurse_cannot_offer_cover_or_sick_call_someone_else(self):
        shift = self.tonight_ward_b()
        self.assertNotEqual(shift.staff.user_id, self.nurse_user.pk)
        self.assertEqual(
            self.htmx_post(self.nurse_user, reverse("staffing:sick_call", args=[shift.pk])).status_code, 403
        )
        services.sick_call(self.supervisor, shift)
        self.assertEqual(
            self.htmx_post(self.nurse_user, reverse("staffing:offer_next", args=[shift.pk])).status_code, 403
        )

    def test_only_the_offered_person_or_supervisor_can_answer(self):
        shift = services.sick_call(self.supervisor, self.tonight_ward_b())
        offer = services.offer_next(self.supervisor, shift)
        self.assertNotEqual(offer.staff.user_id, self.nurse_user.pk)
        response = self.htmx_post(
            self.nurse_user, reverse("staffing:respond_offer", args=[offer.pk]), {"answer": "accept"}
        )
        self.assertEqual(response.status_code, 403)
        offer.refresh_from_db()
        self.assertEqual(offer.status, OfferStatus.PENDING)

    def test_cover_list_is_supervisor_only(self):
        shift = services.sick_call(self.supervisor, self.tonight_ward_b())
        self.client.force_login(self.nurse_user)
        body = self.client.get(
            reverse("staffing:shift_panel", args=[shift.pk]), HTTP_HX_REQUEST="true"
        ).content.decode()
        self.assertNotIn("Ranked cover list", body)
        self.client.force_login(self.supervisor)
        body = self.client.get(
            reverse("staffing:shift_panel", args=[shift.pk]), HTTP_HX_REQUEST="true"
        ).content.decode()
        self.assertIn("Ranked cover list", body)


class RosterScreenTest(SeededTestCase):
    def test_roster_filters_render(self):
        self.client.force_login(self.supervisor)
        for qs in ("", "?leave_only=1", "?ward=1", "?week=2020-01-01"):
            self.assertEqual(self.client.get(reverse("staffing:roster") + qs).status_code, 200, qs)
        body = self.client.get(reverse("staffing:roster") + "?leave_only=1").content.decode()
        self.assertIn("Joyce Akoth", body)
        self.assertIn("assumption, confirm with hospital", body)
