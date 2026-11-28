from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from clinical.chart import build_chart, search_patients
from clinical.models import ClinicalNote, LabStep, NoteStatus, Visit
from clinical.tests import factories as f
from core.models import AuditLog
from core.roles import Role
from frontdesk.models import Clinic
from identity.models import Band, MatchCandidate

ALL_STEPS = [LabStep.ORDERED, LabStep.COLLECTED, LabStep.PROCESSING, LabStep.READY, LabStep.REVIEWED]


class LinkedChartTest(TestCase):
    """Done when: a linked patient's chart shows CBC and FBC as one test."""

    @classmethod
    def setUpTestData(cls):
        cls.doctor = f.user("dr", Role.DOCTOR, "Daniel", "Ochieng")
        cls.ward = f.ward("Ward A", beds=4)
        cls.fbc = f.full_blood_count()
        cls.first = f.patient("Mary", "Kamau", sex="F", middle_name="W.", phone="254711222333")
        cls.second = f.patient("Mary", "Kamau", sex="F", middle_name="Wanjiku", phone="254711222333")
        cls.stranger = f.patient("Peter", "Mwangi")
        f.link(cls.first, cls.second)

        cls.cbc = f.lab_order(cls.first, cls.fbc, "CBC", cls.doctor, hours_ago=700, steps=ALL_STEPS, result="Hb 8.9")
        cls.fbc_order = f.lab_order(
            cls.second, cls.fbc, "FBC", cls.doctor, hours_ago=20, steps=ALL_STEPS[:4], result="Hb 7.4"
        )
        cls.pending = f.lab_order(cls.second, cls.fbc, "Full Haemogram", cls.doctor, hours_ago=2, steps=ALL_STEPS[:2])
        f.lab_order(cls.stranger, cls.fbc, "FBC", cls.doctor, hours_ago=1, result="NOT THIS PATIENT")
        cls.admission = f.admit(cls.second, f.bed(cls.ward, "A-02"), cls.doctor, "Symptomatic anaemia", days_ago=1)

        dept = cls.ward.department
        clinic = Clinic.objects.create(name="General Outpatients", department=dept)
        cls.visit = Visit.objects.create(
            patient=cls.first, clinic=clinic, clinician=cls.doctor, time=timezone.now() - timedelta(days=29)
        )
        cls.signed = ClinicalNote.objects.create(
            visit=cls.visit,
            raw_text="tired",
            status=NoteStatus.SIGNED,
            signed_by=cls.doctor,
            sections={"plan": "iron", "complaint": "tired"},
        )
        ClinicalNote.objects.filter(pk=cls.signed.pk).update(created_at=cls.visit.time)
        cls.draft = ClinicalNote.objects.create(
            visit=cls.visit, raw_text="dizzy, consider transfusion", status=NoteStatus.DRAFT
        )

    def chart(self, patient=None):
        return build_chart(patient or self.second)

    # ---- aggregation

    def test_chart_covers_both_linked_records_and_nothing_else(self):
        chart = self.chart()
        self.assertEqual({r.gnh_id for r in chart.records}, {self.first.gnh_id, self.second.gnh_id})
        self.assertTrue(chart.records[0].is_primary)
        sources = {e.source.record_gnh_id for e in chart.timeline}
        self.assertEqual(sources, {self.first.gnh_id, self.second.gnh_id})
        self.assertFalse(any("NOT THIS PATIENT" in e.body for e in chart.timeline))
        self.assertEqual(chart.counts["lab_orders"], 3)
        self.assertEqual(self.chart(self.first).counts, chart.counts)  # same chart from either record

    def test_cbc_fbc_and_full_haemogram_show_as_one_test(self):
        chart = self.chart()
        self.assertEqual(len(chart.tests), 1)
        test = chart.tests[0]
        self.assertEqual(test.standard_name, "Full Blood Count")
        self.assertEqual(test.count, 3)
        self.assertEqual(set(test.originals), {"CBC", "FBC", "Full Haemogram"})
        orders = [e for e in chart.timeline if e.kind == "lab_order"]
        self.assertEqual({e.title for e in orders}, {"Lab order: Full Blood Count"})
        self.assertEqual({e.term.original for e in orders}, {"CBC", "FBC", "Full Haemogram"})

    def test_timeline_is_newest_first(self):
        times = [e.when for e in self.chart().timeline]
        self.assertEqual(times, sorted(times, reverse=True))

    def test_every_entry_has_a_working_source_link(self):
        self.client.force_login(f.user("n", Role.NURSE))
        for entry in self.chart().timeline:
            self.assertRegex(entry.source.label, r"^(Admission|Visit|Clinical note|Lab order) #\d+$")
            self.assertEqual(self.client.get(entry.source.url).status_code, 200, entry.source.url)
        labels = {e.source.label for e in self.chart().timeline}
        self.assertIn(f"Lab order #{self.cbc.pk}", labels)
        self.assertIn(f"Admission #{self.admission.pk}", labels)
        self.assertIn(f"Clinical note #{self.draft.pk}", labels)

    # ---- open items

    def test_open_items_are_listed_not_resolved(self):
        texts = [i.text for i in self.chart().open_items]
        self.assertIn("Result ready, no review recorded", texts)  # FBC: ready, no reviewed event
        self.assertIn("Note not signed", texts)  # the draft
        self.assertEqual(len(texts), 2)  # CBC was reviewed; Full Haemogram has no result yet
        self.cbc.refresh_from_db()
        self.assertEqual(self.cbc.events.count(), 5)  # nothing was changed

    def test_result_text_alone_does_not_count_as_reviewed(self):
        f.lab_order(self.first, self.fbc, "CBC", self.doctor, hours_ago=3, steps=[], result="Hb 9.0")
        texts = [i.text for i in self.chart().open_items]
        self.assertEqual(texts.count("Result ready, no review recorded"), 2)

    def test_unreviewed_duplicate_is_an_open_item(self):
        MatchCandidate.objects.create(patient_a=self.second, patient_b=self.stranger, score=70, band=Band.REVIEW)
        self.assertTrue(any("not yet reviewed" in i.text for i in self.chart().open_items))

    # ---- screens

    def test_chart_page_shows_standard_names_originals_and_please_verify(self):
        self.client.force_login(f.user("d", Role.DOCTOR))
        html = self.client.get(reverse("clinical:chart_detail", args=[self.second.gnh_id])).content.decode()
        self.assertIn("Full Blood Count", html)
        for original in ("CBC", "FBC", "Full Haemogram"):
            self.assertIn(f"“{original}”", html)
        self.assertIn("Result ready, no review recorded, please verify", html)
        self.assertIn("This chart combines 2 linked records", html)
        self.assertIn(reverse("clinical:chart_source", args=["lab-order", self.cbc.pk]), html)
        self.assertNotIn("care was missed", html.lower())

    def test_opening_a_chart_is_audited(self):
        user = f.user("d", Role.DOCTOR)
        self.client.force_login(user)
        self.client.get(reverse("clinical:chart_detail", args=[self.second.gnh_id]))
        entry = AuditLog.objects.get(action="clinical.chart_viewed")
        self.assertEqual(entry.who, user)
        self.assertEqual(entry.object_id, str(self.second.pk))

    def test_source_page_shows_the_record_as_typed(self):
        self.client.force_login(f.user("l", Role.LAB))
        html = self.client.get(reverse("clinical:chart_source", args=["lab-order", self.cbc.pk])).content.decode()
        self.assertIn("Full Blood Count", html)
        self.assertIn("CBC", html)
        self.assertIn("Reviewed", html)

    def test_unknown_source_kind_is_404(self):
        self.client.force_login(f.user("l", Role.LAB))
        self.assertEqual(self.client.get(reverse("clinical:chart_source", args=["billing", 1])).status_code, 404)

    def test_chart_screens_are_clinical_only(self):
        urls = [
            reverse("clinical:chart_detail", args=[self.second.gnh_id]),
            reverse("clinical:chart_source", args=["lab-order", self.cbc.pk]),
            reverse("clinical:chart_source", args=["admission", self.admission.pk]),
            reverse("clinical:chart_search") + "?q=kamau",
        ]
        for role in f.ALL_ROLES:
            self.client.force_login(f.user(f"t-{role}", role))
            expected = 200 if role in (Role.NURSE, Role.DOCTOR, Role.LAB) else 403
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, expected, f"{role} {url}")

    def test_search_by_name_id_and_phone(self):
        self.assertEqual({p.pk for p in search_patients("mary kamau")}, {self.first.pk, self.second.pk})
        self.assertEqual([p.pk for p in search_patients(self.stranger.gnh_id)], [self.stranger.pk])
        self.assertEqual({p.pk for p in search_patients("0711 222 333")}, {self.first.pk, self.second.pk})
        self.assertEqual(search_patients("m"), [])
