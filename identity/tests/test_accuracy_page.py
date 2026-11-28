"""Accuracy page (Rich). Guards the bug where the page read the answer key with the wrong column names,
so all 25 real duplicates showed as false alarms. These tests use the seed's real file format and resolver."""

import tempfile
from datetime import date
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from core.roles import Role
from identity.services import create_patient

# Exactly what core/management/commands/seed_demo.py writes (writer.writerow(["gnh_id_a", "gnh_id_b", "kind"])).
SEED_HEADER = "gnh_id_a,gnh_id_b,kind"


class AccuracyPageTest(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("r", password="x", role=Role.RECEPTIONIST))
        mary = create_patient(
            first_name="Mary",
            middle_name="Wanjiru",
            last_name="Kamau",
            sex="F",
            date_of_birth=date(1990, 5, 12),
            phone="254712345678",
        )
        dup = create_patient(
            first_name="Mary",
            middle_name="W.",
            last_name="Kamau",
            sex="F",
            date_of_birth=date(1990, 5, 12),
            phone="254712345678",
        )
        create_patient(
            first_name="John", last_name="Otieno", sex="M", date_of_birth=date(1975, 3, 2), phone="254722000111"
        )
        self.answer = Path(tempfile.mkdtemp()) / "planted_duplicates.csv"
        self.answer.write_text(f"{SEED_HEADER}\n{mary.gnh_id},{dup.gnh_id},initials\n")

    def get(self):
        with mock.patch("identity.views_accuracy.ANSWER_FILE", self.answer):
            return self.client.get(reverse("identity:accuracy"))

    def test_seed_column_names_are_read(self):
        resp = self.get()
        r = resp.context["r"]
        self.assertTrue(r["available"])
        self.assertEqual(r["planted_pairs"], 1)  # the bug read this as 0
        self.assertEqual(r["strict"]["all"]["true_positives"], 1)
        self.assertEqual(r["strict"]["false_positives"], [])
        self.assertContains(resp, "1 of 1 planted duplicates")

    def test_missing_answer_key_is_explained(self):
        self.answer.unlink()
        self.assertContains(self.get(), "No ground truth yet")

    def test_false_alarm_is_listed_with_names_and_reasons(self):
        ids = sorted(self.answer.read_text().splitlines()[1].split(",")[:2])
        self.answer.write_text(f"{SEED_HEADER}\n")  # file present, no planted pairs: Mary's pair is a false alarm
        resp = self.get()
        fp = resp.context["r"]["strict"]["false_positives"]
        self.assertEqual([(p["a"], p["b"]) for p in fp], [tuple(ids)])
        self.assertEqual(fp[0]["a_name"], "Mary Wanjiru Kamau")
        self.assertContains(resp, "same phone")


class AccuracyPageOnSeedTest(TestCase):
    """End to end on the real seed: the page must agree with `manage.py resolver_accuracy`."""

    def test_page_matches_evaluate_on_seed(self):
        from identity.accuracy import evaluate

        call_command("seed_demo", verbosity=0)
        self.client.force_login(get_user_model().objects.get(username="reception"))
        r = self.client.get(reverse("identity:accuracy")).context["r"]
        expected = evaluate()
        self.assertEqual(r["planted_pairs"], expected["planted_pairs"])
        self.assertGreater(r["planted_pairs"], 0)
        for view in ("strict", "lenient"):
            self.assertEqual(r[view]["all"], expected[view]["all"])
        self.assertGreater(r["strict"]["all"]["recall"], 0.8)
