import csv
import tempfile
from datetime import date
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.roles import Role
from identity.accuracy import evaluate_resolver, precision_recall
from identity.models import Sex
from identity.services import create_patient


class AccuracyEngineAndViewTest(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.reception = user_model.objects.create_user(username="acc-rec", password="x", role=Role.RECEPTIONIST)

    def test_precision_recall_math(self):
        true_pairs = {frozenset(("GNH-1", "GNH-2")), frozenset(("GNH-3", "GNH-4"))}
        predicted = {frozenset(("GNH-1", "GNH-2")), frozenset(("GNH-5", "GNH-6"))}
        rep = precision_recall(predicted, true_pairs)
        self.assertEqual((rep.true_positives, rep.false_positives, rep.false_negatives), (1, 1, 1))
        self.assertEqual(rep.precision_pct, 50.0)
        self.assertEqual(rep.recall_pct, 50.0)
        self.assertEqual(rep.f1_pct, 50.0)

    def test_evaluate_resolver_with_temp_planted_csv(self):
        a = create_patient(
            first_name="Peter",
            middle_name="Otieno",
            last_name="Ouma",
            date_of_birth=date(1988, 4, 12),
            sex=Sex.MALE,
            phone="254722111222",
        )
        b = create_patient(
            first_name="Peter",
            middle_name="Otiyeno",
            last_name="Ouma",
            date_of_birth=date(1988, 4, 12),
            sex=Sex.MALE,
            phone="254722111222",
        )
        create_patient(
            first_name="Grace",
            last_name="Wambui",
            date_of_birth=date(1995, 1, 10),
            sex=Sex.FEMALE,
            phone="254700000111",
        )
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "planted.csv"
            with csv_path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["gnh_id_a", "gnh_id_b", "kind"])
                writer.writerow([a.gnh_id, b.gnh_id, "spelling"])

            ev = evaluate_resolver(csv_path=csv_path)
            self.assertEqual(ev.planted_count, 1)
            self.assertEqual(ev.likely_report.true_positives, 1)
            self.assertEqual(ev.likely_report.false_positives, 0)
            self.assertEqual(ev.likely_report.precision_pct, 100.0)
            self.assertEqual(ev.likely_report.recall_pct, 100.0)
            self.assertEqual(len(ev.by_kind), 1)
            self.assertEqual(ev.by_kind[0].kind, "spelling")

    def test_accuracy_page_and_htmx_simulator(self):
        self.client.force_login(self.reception)
        resp = self.client.get(reverse("identity:accuracy"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Resolver accuracy", resp.content.decode())

        htmx_resp = self.client.get(
            reverse("identity:accuracy"),
            {"likely": "90", "review": "55", "filter": "all"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(htmx_resp.status_code, 200)
        self.assertNotIn("<!doctype html>", htmx_resp.content.decode().lower())
