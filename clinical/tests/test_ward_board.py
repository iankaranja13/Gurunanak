from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from clinical.safety import LookAlikeRule, SafetyLevel
from clinical.tests import factories as f
from clinical.ward import age_text, build_board
from core.roles import Role
from identity.models import Band, Decision, MatchCandidate, MatchDecision
from staffing.models import Shift, ShiftStatus, Staff


class AhmedsOnWardBTest(TestCase):
    """Done when: both Ahmeds show the banner on Ward B."""

    @classmethod
    def setUpTestData(cls):
        cls.dr_ochieng = f.user("dr.ochieng", Role.DOCTOR, "Daniel", "Ochieng")
        cls.dr_wekesa = f.user("dr.wekesa", Role.DOCTOR, "Amina", "Wekesa")
        cls.ward_b = f.ward("Ward B")
        cls.ward_a = f.ward("Ward A")
        cls.m1 = f.patient("Mohammed", "Ahmed", date(1979, 3, 14))
        cls.m2 = f.patient("Mohamed", "Ahmed", date(1984, 7, 2))
        f.admit(cls.m1, f.bed(cls.ward_b, "B-04"), cls.dr_ochieng, "Community-acquired pneumonia")
        f.admit(cls.m2, f.bed(cls.ward_b, "B-07"), cls.dr_wekesa, "Diabetic ketoacidosis")
        cls.other = f.patient("Grace", "Atieno", sex="F")
        f.admit(cls.other, f.bed(cls.ward_b, "B-01"), cls.dr_ochieng, "Typhoid fever")

    def board(self, ward=None, clinical=True):
        return build_board(ward or self.ward_b, shows_clinical=clinical)

    def card(self, board, bed):
        return next(c for c in board.cards if c.bed == bed)

    # ---- engine

    def test_both_ahmeds_carry_an_alert_naming_the_other(self):
        board = self.board()
        b04, b07 = self.card(board, "B-04"), self.card(board, "B-07")
        self.assertEqual(len(board.pairs), 1)
        self.assertEqual(board.pairs[0].match.rule, LookAlikeRule.IDENTICAL)
        self.assertEqual([a.other.gnh_id for a in b04.alerts], [self.m2.gnh_id])
        self.assertEqual([a.other.gnh_id for a in b07.alerts], [self.m1.gnh_id])
        alert = b04.alerts[0]
        self.assertTrue(alert.same_ward)
        self.assertEqual(alert.bed, "B-07")
        self.assertEqual(alert.doctor, "Amina Wekesa")
        self.assertEqual(alert.other.age, age_text(self.m2.date_of_birth, False, timezone.localdate()))

    def test_ahmeds_score_red_and_others_green(self):
        board = self.board()
        self.assertEqual(self.card(board, "B-04").score.level, SafetyLevel.RED)
        self.assertEqual(self.card(board, "B-07").score.level, SafetyLevel.RED)
        self.assertEqual(self.card(board, "B-01").score.level, SafetyLevel.GREEN)
        self.assertEqual(self.card(board, "B-04").score.factors[0].key, "same_ward_lookalike")
        self.assertEqual(board.counts["pairs"], 1)
        self.assertEqual(board.counts["red"], 2)

    def test_empty_beds_are_listed(self):
        board = self.board()
        self.assertEqual(board.counts["beds"], 10)
        self.assertEqual(board.counts["occupied"], 3)
        self.assertFalse(self.card(board, "B-02").occupied)

    def test_ward_tab_shows_alert_count(self):
        tabs = {t.name: t for t in self.board().tabs}
        self.assertEqual(tabs["Ward B"].alerts, 1)
        self.assertEqual(tabs["Ward A"].alerts, 0)

    def test_look_alike_on_another_ward_is_amber_not_red(self):
        fatma = f.patient("Fatma", "Hassan", sex="F")
        fatuma = f.patient("Fatuma", "Hassan", sex="F")
        f.admit(fatma, f.bed(self.ward_a, "A-01"), self.dr_ochieng)
        f.admit(fatuma, f.bed(self.ward_b, "B-09"), self.dr_wekesa)
        card = self.card(self.board(), "B-09")
        self.assertEqual(card.score.level, SafetyLevel.AMBER)
        self.assertFalse(card.alerts[0].same_ward)
        self.assertEqual(card.alerts[0].ward, "Ward A")
        self.assertEqual(len(self.board().pairs), 1)  # only the Ahmeds are a same-ward pair

    def test_discharged_patients_leave_the_board(self):
        twin = f.patient("Mohammed", "Ahmed", date(2000, 1, 1))
        f.admit(twin, f.bed(self.ward_b, "B-05"), self.dr_ochieng, discharged=True)
        self.assertEqual(len(self.board().pairs), 1)
        self.assertFalse(self.card(self.board(), "B-05").occupied)

    def test_pending_review_and_unsure_decision_raise_the_score(self):
        dup = f.patient("Grace", "Atieno", None, sex="F")
        candidate = MatchCandidate.objects.create(patient_a=self.other, patient_b=dup, score=75, band=Band.REVIEW)
        card = self.card(self.board(), "B-01")
        self.assertEqual(card.score.level, SafetyLevel.AMBER)
        self.assertEqual([x.key for x in card.score.factors], ["pending_review"])

        MatchDecision.objects.create(candidate=candidate, decision=Decision.NOT_SURE, reviewer=self.dr_ochieng)
        card = self.card(self.board(), "B-01")
        self.assertEqual([x.key for x in card.score.factors], ["unsure_decision"])

        MatchDecision.objects.create(candidate=candidate, decision=Decision.KEEP_SEPARATE, reviewer=self.dr_ochieng)
        self.assertEqual(self.card(self.board(), "B-01").score.factors, ())

    def test_different_band_candidates_are_not_flags(self):
        dup = f.patient("Grace", "Atieno", None, sex="F")
        MatchCandidate.objects.create(patient_a=self.other, patient_b=dup, score=20, band=Band.DIFFERENT)
        self.assertEqual(self.card(self.board(), "B-01").score.level, SafetyLevel.GREEN)

    def test_diagnosis_is_never_loaded_for_non_clinical_viewers(self):
        board = self.board(clinical=False)
        self.assertTrue(all(c.diagnosis is None for c in board.cards))
        self.assertEqual(self.card(self.board(clinical=True), "B-04").diagnosis, "Community-acquired pneumonia")

    def test_staff_on_shift_now_including_uncovered(self):
        now = timezone.now()
        nurse = Staff.objects.create(name="Esther Chebet", role=Role.NURSE, ward=self.ward_b)
        Shift.objects.create(
            ward=self.ward_b, staff=nurse, start=now - timedelta(hours=2), end=now + timedelta(hours=10)
        )
        Shift.objects.create(
            ward=self.ward_b,
            staff=None,
            start=now - timedelta(hours=2),
            end=now + timedelta(hours=10),
            status=ShiftStatus.UNCOVERED,
        )
        Shift.objects.create(
            ward=self.ward_b, staff=nurse, start=now - timedelta(days=1), end=now - timedelta(hours=12)
        )
        people = self.board().on_shift
        self.assertEqual([(p.name, p.uncovered) for p in people], [("Esther Chebet", False), ("Uncovered shift", True)])

    # ---- screen

    def get(self, role, **params):
        self.client.force_login(f.user(f"u-{role}", role))
        return self.client.get(reverse("clinical:ward_board"), {"ward": self.ward_b.pk, **params})

    def test_banner_on_both_cards_for_every_role(self):
        for role in f.ALL_ROLES:
            html = self.get(role).content.decode()
            self.assertIn("Patient safety alert", html, role)
            self.assertEqual(html.count("Same-name alert"), 2, role)
            for value in (self.m1.gnh_id, self.m2.gnh_id, "B-04", "B-07", "Daniel Ochieng", "Amina Wekesa"):
                self.assertIn(value, html, role)
            self.client.logout()

    def test_reception_never_sees_diagnoses_in_page_or_fragment(self):
        page = self.get(Role.RECEPTIONIST).content.decode()
        fragment = self.client.get(
            reverse("clinical:ward_board"), {"ward": self.ward_b.pk}, HTTP_HX_REQUEST="true"
        ).content.decode()
        for html in (page, fragment):
            for diagnosis in ("pneumonia", "ketoacidosis", "Typhoid", "Diagnosis</dt>"):
                self.assertNotIn(diagnosis, html)
            self.assertNotIn(reverse("clinical:chart_detail", args=[self.m1.gnh_id]), html)  # no chart links

    def test_non_clinical_roles_see_no_diagnosis(self):
        for role in (Role.RECEPTIONIST, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN):
            self.assertNotIn("pneumonia", self.get(role).content.decode(), role)
            self.client.logout()

    def test_clinical_roles_see_diagnosis_and_chart_link(self):
        html = self.get(Role.DOCTOR).content.decode()
        self.assertIn("Community-acquired pneumonia", html)
        self.assertIn(reverse("clinical:chart_detail", args=[self.m1.gnh_id]), html)

    def test_htmx_returns_the_fragment_only(self):
        self.client.force_login(f.user("n", Role.NURSE))
        response = self.client.get(reverse("clinical:ward_board"), {"ward": self.ward_b.pk}, HTTP_HX_REQUEST="true")
        self.assertNotIn("<html", response.content.decode())
        self.assertIn("Same-name alert", response.content.decode())

    def test_unknown_ward_is_404(self):
        self.client.force_login(f.user("n", Role.NURSE))
        self.assertEqual(self.client.get(reverse("clinical:ward_board"), {"ward": 9999}).status_code, 404)


class EmptyHospitalTest(TestCase):
    def test_board_without_wards_still_renders(self):
        self.client.force_login(f.user("r", Role.RECEPTIONIST))
        response = self.client.get(reverse("clinical:ward_board"))
        self.assertContains(response, "No wards set up yet")


class AgeTextTest(TestCase):
    def test_age_wording(self):
        today = date(2026, 11, 29)
        self.assertEqual(age_text(date(1979, 3, 14), False, today), "47 y")
        self.assertEqual(age_text(date(1950, 1, 1), True, today), "about 76 y")
        self.assertEqual(age_text(date(2026, 8, 1), False, today), "3 mo")
        self.assertEqual(age_text(None, False, today), "Age unknown")
