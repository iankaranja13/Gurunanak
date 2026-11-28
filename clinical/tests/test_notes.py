from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from clinical.models import ClinicalNote, Department, NoteStatus, Visit
from clinical.notes import SECTIONS, sort_into_sections
from core.models import AuditLog
from core.roles import Role
from frontdesk.models import Clinic
from identity.services import create_patient


class SorterTest(SimpleTestCase):
    def test_headings_place_text_and_are_stripped(self):
        note = sort_into_sections(
            "C/O: fever x3 days\nHx: known asthmatic\nO/E: T 38.4, RR 24\nPlan: FBC, review in 2 days"
        )
        self.assertEqual(note.sections["complaint"], "fever x3 days")
        self.assertEqual(note.sections["history"], "known asthmatic")
        self.assertEqual(note.sections["examination"], "T 38.4, RR 24")
        self.assertEqual(note.sections["plan"], "FBC, review in 2 days")
        self.assertEqual(note.missing, [])

    def test_shorthand_without_headings(self):
        raw = (
            "c/o cough and fever for 3 days. Known diabetic on metformin. "
            "BP 130/80, chest clear. Start amoxicillin 500mg tds, review in 1 week."
        )
        note = sort_into_sections(raw)
        self.assertIn("cough", note.sections["complaint"])
        self.assertIn("diabetic", note.sections["history"])
        self.assertIn("BP 130/80", note.sections["examination"])
        self.assertIn("amoxicillin", note.sections["plan"])

    def test_missing_sections_are_marked_not_filled(self):
        note = sort_into_sections("c/o toothache x1 week.\nPlan: refer Dental clinic.")
        self.assertEqual(note.missing, ["history", "examination"])
        self.assertEqual(note.sections["history"], "")
        self.assertEqual(note.sections["examination"], "")

    def test_nothing_is_invented(self):
        raw = (
            "G2P1 at 28 weeks, here for ANC visit. No complaints. Previous SVD 2021.\n"
            "BP 110/70, FH 28cm, FHR 140, no oedema.\nPlan - continue iron and folate, Hb check."
        )
        note = sort_into_sections(raw)
        for key in SECTIONS:
            for line in note.sections[key].splitlines():
                self.assertIn(line, raw, f"{key}: {line!r} is not in the input")

    def test_decimals_ratios_and_drug_names_are_not_split(self):
        note = sort_into_sections("T 38.5, BP 120/80. Co-amoxiclav 625mg bd.")
        self.assertIn("T 38.5, BP 120/80.", note.sections["examination"])
        self.assertIn("Co-amoxiclav 625mg bd.", note.sections["plan"])

    def test_typed_heading_beats_keywords_for_the_rest_of_its_line(self):
        note = sort_into_sections("Known diabetic.\nPlan: HbA1c. Diabetic education. Review in 2 weeks.")
        self.assertEqual(note.sections["history"], "Known diabetic.")
        self.assertEqual(note.sections["plan"], "HbA1c.\nDiabetic education.\nReview in 2 weeks.")

    def test_bare_heading_holds_until_a_blank_line(self):
        note = sort_into_sections("Plan:\n- known allergies checked, give paracetamol\n- chest x-ray\n\nBP 120/80")
        self.assertIn("known allergies", note.sections["plan"])
        self.assertIn("chest x-ray", note.sections["plan"])
        self.assertEqual(note.sections["examination"], "BP 120/80")

    def test_empty_input(self):
        note = sort_into_sections("   ")
        self.assertEqual(note.missing, list(SECTIONS))


class VisitNoteFlowTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.doctor = User.objects.create_user(username="d", password="x", role=Role.DOCTOR)
        self.reception = User.objects.create_user(username="r", password="x", role=Role.RECEPTIONIST)
        clinic = Clinic.objects.create(name="General OPD", department=Department.objects.create(name="Outpatients"))
        patient = create_patient(first_name="Jane", last_name="Mwangi")
        self.visit = Visit.objects.create(
            patient=patient, clinic=clinic, clinician=self.doctor, time=timezone.now() - timedelta(hours=1)
        )

    def test_draft_edit_sign_and_lock(self):
        self.client.force_login(self.doctor)
        raw = "c/o headache. O/E: BP 150/95. Plan: amlodipine 5mg od."
        response = self.client.post(reverse("clinical:note_start", args=[self.visit.pk]), {"raw_text": raw})
        note = ClinicalNote.objects.get()
        self.assertRedirects(response, reverse("clinical:note_edit", args=[note.pk]))
        self.assertEqual(note.status, NoteStatus.DRAFT)
        self.assertIn("BP 150/95.", note.sections["examination"])

        page = self.client.get(reverse("clinical:note_edit", args=[note.pk]))
        self.assertContains(page, "Missing:")
        self.assertContains(page, "History")

        fields = {f"section_{k}": v for k, v in note.sections.items()}
        fields["section_history"] = "Hypertensive for 5 years"
        self.client.post(reverse("clinical:note_edit", args=[note.pk]), {**fields, "action": "sign"})
        note.refresh_from_db()
        self.assertEqual(note.status, NoteStatus.SIGNED)
        self.assertEqual(note.signed_by, self.doctor)
        self.assertEqual(note.sections["history"], "Hypertensive for 5 years")

        # Signed notes can't be changed.
        self.client.post(
            reverse("clinical:note_edit", args=[note.pk]), {**fields, "section_plan": "changed", "action": "save"}
        )
        note.refresh_from_db()
        self.assertNotEqual(note.sections["plan"], "changed")

        actions = set(AuditLog.objects.values_list("action", flat=True))
        self.assertTrue({"clinical.note_drafted", "clinical.note_signed"} <= actions)

    def test_preview_saves_nothing(self):
        self.client.force_login(self.doctor)
        response = self.client.post(reverse("clinical:note_preview"), {"raw_text": "c/o cough"}, HTTP_HX_REQUEST="true")
        self.assertContains(response, "cough")
        self.assertEqual(ClinicalNote.objects.count(), 0)

    def test_reception_cannot_open_notes(self):
        note = ClinicalNote.objects.create(visit=self.visit, raw_text="c/o pain", sections={"complaint": "c/o pain"})
        self.client.force_login(self.reception)
        for url in (
            reverse("clinical:visit_notes"),
            reverse("clinical:note_start", args=[self.visit.pk]),
            reverse("clinical:note_edit", args=[note.pk]),
        ):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(reverse("clinical:note_preview"), {"raw_text": "x"}).status_code, 403)
