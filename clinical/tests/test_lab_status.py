from django.test import TestCase
from django.urls import reverse

from clinical.lab_status import can_record, status_for
from clinical.models import LabOrder, LabStep
from core.models import AuditLog
from core.roles import Role
from core.tests import factories as f


def fresh(order):
    return LabOrder.objects.prefetch_related("events").select_related("service").get(pk=order.pk)


class LabStatusEngineTest(TestCase):
    def test_new_order_is_at_ordered_with_default_desk(self):
        status = status_for(fresh(f.lab_order(hours_ago=1)))
        self.assertEqual(status.step, LabStep.ORDERED)
        self.assertEqual(status.next_step, LabStep.COLLECTED)
        self.assertIn("Lab reception", status.desk)
        self.assertFalse(status.is_stale)

    def test_order_past_turnaround_is_stale_with_please_verify(self):
        status = status_for(fresh(f.lab_order(hours_ago=10, turnaround=6, steps=[("collected", 9)])))
        self.assertEqual(status.step, LabStep.COLLECTED)
        self.assertTrue(status.is_stale)
        self.assertTrue(status.stale_reason.endswith("please verify"))

    def test_ready_without_review_goes_stale_after_setting(self):
        order = f.lab_order(hours_ago=40, turnaround=48, steps=[("collected", 39), ("processing", 38), ("ready", 30)])
        status = status_for(fresh(order))
        self.assertEqual(status.stale_reason, "Result ready, no review recorded, please verify")

    def test_reviewed_is_never_stale(self):
        order = f.lab_order(
            hours_ago=200, steps=[("collected", 199), ("processing", 198), ("ready", 197), ("reviewed", 150)]
        )
        status = status_for(fresh(order))
        self.assertFalse(status.is_stale)
        self.assertIsNone(status.next_step)
        self.assertTrue(all(t.is_done for t in status.timeline))

    def test_only_doctors_record_review(self):
        self.assertTrue(can_record(Role.LAB, LabStep.READY))
        self.assertFalse(can_record(Role.LAB, LabStep.REVIEWED))
        self.assertTrue(can_record(Role.DOCTOR, LabStep.REVIEWED))
        self.assertFalse(can_record(Role.RECEPTIONIST, LabStep.COLLECTED))


class LabStatusViewsTest(TestCase):
    def setUp(self):
        self.order = f.lab_order(
            hours_ago=5,
            steps=[("collected", 4), ("processing", 3), ("ready", 1)],
            result="Hb 12.1 g/dL — SECRET-RESULT",
        )

    def test_reception_sees_step_and_desk_but_never_the_result(self):
        self.client.force_login(f.user(Role.RECEPTIONIST))
        listing = self.client.get(reverse("clinical:lab_status"))
        detail = self.client.get(reverse("clinical:lab_order_detail", args=[self.order.pk]))
        for response in (listing, detail):
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, "SECRET-RESULT")
        self.assertContains(detail, "Ready")
        self.assertNotContains(detail, "Mark reviewed")

    def test_doctor_sees_result_and_can_mark_reviewed(self):
        self.client.force_login(f.user(Role.DOCTOR))
        detail = self.client.get(reverse("clinical:lab_order_detail", args=[self.order.pk]))
        self.assertContains(detail, "SECRET-RESULT")
        response = self.client.post(reverse("clinical:lab_advance", args=[self.order.pk]), {"desk": "OPD 3"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(status_for(fresh(self.order)).step, LabStep.REVIEWED)
        self.assertTrue(AuditLog.objects.filter(action="clinical.lab_step", details__step="reviewed").exists())

    def test_reception_cannot_advance_a_step(self):
        self.client.force_login(f.user(Role.RECEPTIONIST))
        response = self.client.post(reverse("clinical:lab_advance", args=[self.order.pk]))
        self.assertEqual(response.status_code, 403)

    def test_lab_cannot_skip_to_review(self):
        self.client.force_login(f.user(Role.LAB))
        response = self.client.post(reverse("clinical:lab_advance", args=[self.order.pk]))
        self.assertEqual(response.status_code, 403)

    def test_htmx_search_returns_rows_only(self):
        self.client.force_login(f.user(Role.RECEPTIONIST))
        response = self.client.get(reverse("clinical:lab_status"), {"q": "kamau"}, HTTP_HX_REQUEST="true")
        self.assertContains(response, "Mary Kamau")
        self.assertNotContains(response, "<html")
