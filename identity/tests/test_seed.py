import io

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from clinical.models import Admission, ClinicalNote, LabOrder, LabStep, NoteStatus
from frontdesk.models import BookingRequest
from identity.models import Patient
from staffing.models import LeaveRequest, LeaveStatus, Shift, ShiftStatus, Staff


class SeedDemoTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", "--no-files", stdout=io.StringIO())

    def test_proposal_counts(self):
        self.assertEqual(Patient.objects.count(), 120)
        self.assertEqual(Staff.objects.count(), 30)
        self.assertEqual(Patient.objects.filter(gnh_id__regex=r"^GNH-\d{4}-\d{4}$").count(), 120)
        self.assertEqual(set(BookingRequest.objects.values_list("language", flat=True)), {"en", "sw"})

    def test_both_ahmeds_are_on_ward_b(self):
        names = set(
            Admission.objects.filter(bed__ward__name="Ward B", discharged_at__isnull=True).values_list(
                "patient__first_name", flat=True
            )
        )
        self.assertTrue({"Mohammed", "Mohamed"} <= names)

    def test_lab_orders_at_every_step_and_mixed_names(self):
        latest_steps = {o.events.last().step for o in LabOrder.objects.prefetch_related("events")}
        self.assertEqual(latest_steps, set(LabStep.values))
        fbc_names = set(LabOrder.objects.filter(service__code="FBC").values_list("original_name", flat=True))
        self.assertTrue({"CBC", "FBC"} <= fbc_names)

    def test_roster_and_leave(self):
        self.assertTrue(Shift.objects.filter(status=ShiftStatus.UNCOVERED).exists())
        on_leave = LeaveRequest.objects.get(staff__name="Joyce Akoth", status=LeaveStatus.APPROVED)
        self.assertFalse(
            Shift.objects.filter(
                staff=on_leave.staff, start__date__gte=on_leave.start_date, start__date__lte=on_leave.end_date
            ).exists()
        )

    def test_a_draft_note_is_waiting(self):
        self.assertTrue(ClinicalNote.objects.filter(status=NoteStatus.DRAFT).exists())

    def test_refuses_to_seed_twice(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", "--no-files", stdout=io.StringIO())
