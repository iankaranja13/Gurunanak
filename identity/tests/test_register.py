from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from clinical.models import Admission, Bed, Department, LabOrder, ServiceCatalogue, Ward
from core.models import AuditLog
from core.roles import Role
from identity.models import Band, MatchCandidate, Patient, Sex
from identity.resolver import PersonFields, find_candidates, normalise_name, score_pair
from identity.services import create_patient


class ResolverEngineTest(TestCase):
    def test_normalise_name_maps_known_variants_and_keeps_distinct_names_separate(self):
        self.assertEqual(normalise_name("Mohamed Otiyeno"), ["mohammed", "otieno"])
        self.assertEqual(normalise_name("Mary Wanjiro Kamau"), ["mary", "wanjiru", "kamau"])
        self.assertNotEqual(normalise_name("Achieng Otieno"), normalise_name("Akinyi Otieno"))

    def test_score_pair_exact_and_variant_matches_likely(self):
        a = PersonFields(
            first_name="Peter",
            middle_name="Otieno",
            last_name="Ouma",
            date_of_birth=date(1988, 4, 12),
            sex=Sex.MALE,
            phone="0722111222",
        )
        b = PersonFields(
            first_name="Peter",
            middle_name="Otiyeno",
            last_name="Ouma",
            date_of_birth=date(1988, 4, 12),
            sex=Sex.MALE,
            phone="+254722111222",
        )
        result = score_pair(a, b)
        self.assertEqual(result.band, Band.LIKELY)
        self.assertGreaterEqual(result.score, 85)
        self.assertEqual(result.reasons["phone"].points, 25)

    def test_sisters_sharing_phone_stay_in_different_band(self):
        achieng = PersonFields(
            first_name="Achieng",
            last_name="Otieno",
            date_of_birth=date(1995, 3, 10),
            sex=Sex.FEMALE,
            phone="0711000111",
        )
        akinyi = PersonFields(
            first_name="Akinyi",
            last_name="Otieno",
            date_of_birth=date(1998, 7, 22),
            sex=Sex.FEMALE,
            phone="0711000111",
        )
        result = score_pair(achieng, akinyi)
        self.assertEqual(result.band, Band.DIFFERENT)
        self.assertLess(result.score, 60)

    def test_missing_fields_are_neutral_and_estimated_dob_counts_for_less(self):
        exact = PersonFields(first_name="Mary", last_name="Kamau", date_of_birth=date(1990, 1, 1), sex=Sex.FEMALE)
        est = PersonFields(
            first_name="Mary",
            last_name="Kamau",
            date_of_birth=date(1990, 1, 1),
            dob_is_estimated=True,
            sex=Sex.FEMALE,
        )
        res_exact = score_pair(exact, exact)
        res_est = score_pair(exact, est)
        self.assertEqual(res_exact.reasons["phone"].points, 0)
        self.assertEqual(res_exact.reasons["national_id"].points, 0)
        self.assertLess(res_est.reasons["dob"].points, res_exact.reasons["dob"].points)

    def test_find_candidates_excludes_different_band(self):
        p1 = create_patient(
            first_name="Mary",
            middle_name="Wanjiru",
            last_name="Kamau",
            date_of_birth=date(1992, 5, 14),
            sex=Sex.FEMALE,
            phone="254722431908",
        )
        create_patient(
            first_name="Samuel",
            last_name="Kipchoge",
            date_of_birth=date(1975, 11, 2),
            sex=Sex.MALE,
            phone="254700999888",
        )
        query = PersonFields(first_name="Mary", middle_name="Wanjiru", last_name="Kamau", phone="0722431908")
        hits = find_candidates(query)
        self.assertEqual([p.pk for p, _ in hits], [p1.pk])


class RegistrationWorkflowTest(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.reception = user_model.objects.create_user(username="rec", password="x", role=Role.RECEPTIONIST)
        self.doctor = user_model.objects.create_user(username="doc", password="x", role=Role.DOCTOR)
        self.existing = create_patient(
            first_name="Mary",
            middle_name="Wanjiru",
            last_name="Kamau",
            date_of_birth=date(1992, 5, 14),
            sex=Sex.FEMALE,
            phone="254722431908",
        )

    def test_permissions_block_non_reception_roles(self):
        self.client.force_login(self.doctor)
        self.assertEqual(self.client.get(reverse("identity:register")).status_code, 403)
        self.assertEqual(self.client.get(reverse("identity:register_matches")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("identity:register_use_existing", args=[self.existing.pk])).status_code, 403
        )

    def test_live_matches_htmx_shows_match_and_hides_clinical_data(self):
        dept = Department.objects.create(name="Medicine")
        ward = Ward.objects.create(name="Ward A", department=dept)
        bed = Bed.objects.create(ward=ward, label="A-01")
        Admission.objects.create(
            patient=self.existing,
            bed=bed,
            doctor=self.doctor,
            diagnosis="SECRET_DIAGNOSIS_SHOULD_NOT_APPEAR",
            admitted_at="2026-11-28T10:00:00Z",
        )
        svc = ServiceCatalogue.objects.create(code="FBC", standard_name="Full Blood Count", department=dept)
        LabOrder.objects.create(
            patient=self.existing,
            service=svc,
            original_name="FBC",
            ordered_by=self.doctor,
            ordered_at="2026-11-28T11:00:00Z",
            result="SECRET_LAB_RESULT_SHOULD_NOT_APPEAR",
        )

        self.client.force_login(self.reception)
        response = self.client.get(
            reverse("identity:register_matches"),
            {"first_name": "Mary", "middle_name": "Wanjiru", "last_name": "Kamau", "phone": "0722431908"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn(self.existing.gnh_id, body)
        self.assertIn("same phone", body)
        self.assertNotIn("SECRET_DIAGNOSIS_SHOULD_NOT_APPEAR", body)
        self.assertNotIn("SECRET_LAB_RESULT_SHOULD_NOT_APPEAR", body)

    def test_register_new_patient_normalises_phone_and_audits(self):
        self.client.force_login(self.reception)
        response = self.client.post(
            reverse("identity:register"),
            {
                "first_name": "David",
                "middle_name": "Kiprop",
                "last_name": "Ngeno",
                "date_of_birth": "1985-08-20",
                "sex": Sex.MALE,
                "phone": "0712 345 678",
                "next_of_kin_name": "Grace Ngeno",
                "next_of_kin_phone": "+254799112233",
                "next_of_kin_relationship": "Spouse",
            },
        )
        self.assertRedirects(response, reverse("identity:register"))
        created = Patient.objects.get(first_name="David", last_name="Ngeno")
        self.assertEqual(created.phone, "254712345678")
        self.assertEqual(created.next_of_kin_phone, "254799112233")
        self.assertTrue(created.gnh_id.startswith("GNH-"))
        self.assertTrue(
            AuditLog.objects.filter(who=self.reception, action="identity.register.created", object_id=str(created.pk)).exists()
        )

    def test_duplicate_guard_pauses_then_flags_review_queue_on_confirm(self):
        self.client.force_login(self.reception)
        payload = {
            "first_name": "Mary",
            "middle_name": "Wanjiru",
            "last_name": "Kamau",
            "date_of_birth": "1992-05-14",
            "sex": Sex.FEMALE,
            "phone": "0722431908",
        }
        # First POST without confirm_new pauses for verification.
        resp1 = self.client.post(reverse("identity:register"), payload)
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(Patient.objects.count(), 1)
        self.assertIn("please verify", resp1.content.decode())

        # Second POST with confirm_new=1 creates the record and flags MatchCandidate for review.
        resp2 = self.client.post(reverse("identity:register"), {**payload, "confirm_new": "1"})
        self.assertRedirects(resp2, reverse("identity:register"))
        self.assertEqual(Patient.objects.count(), 2)
        self.assertEqual(MatchCandidate.objects.count(), 1)
        self.assertTrue(AuditLog.objects.filter(action="identity.register.created").exists())

    def test_use_existing_creates_no_duplicate_and_logs_audit(self):
        self.client.force_login(self.reception)
        resp = self.client.post(
            reverse("identity:register_use_existing", args=[self.existing.pk]),
            {"score": "90", "band": Band.LIKELY},
        )
        self.assertRedirects(resp, reverse("identity:register"))
        self.assertEqual(Patient.objects.count(), 1)
        self.assertTrue(
            AuditLog.objects.filter(
                who=self.reception,
                action="identity.register.used_existing",
                object_id=str(self.existing.pk),
            ).exists()
        )
