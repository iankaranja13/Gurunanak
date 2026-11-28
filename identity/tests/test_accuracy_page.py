import tempfile
from pathlib import Path
from unittest import mock

from django.test import TestCase

from identity.models import Band
from identity.resolver import MatchResult
from identity.services import create_patient
from identity.views_accuracy import evaluate


def fake_score(a, b):
    """Same last name = likely; same first name only = review; else different."""
    if a.last_name == b.last_name:
        return MatchResult(90, Band.LIKELY)
    if a.first_name == b.first_name:
        return MatchResult(70, Band.REVIEW)
    return MatchResult(10, Band.DIFFERENT)


class AccuracyPageTest(TestCase):
    def setUp(self):
        self.p = [
            create_patient(first_name="Mary", last_name="Kamau"),  # 0001
            create_patient(first_name="Mary", last_name="Kamau"),  # 0002  true dup of 0001 -> TP
            create_patient(first_name="John", last_name="Otieno"),  # 0003
            create_patient(first_name="Jon", last_name="Otieno"),  # 0004  different person -> FP
            create_patient(first_name="Akinyi", last_name="Odhiambo"),  # 0005
            create_patient(first_name="Akinyi", last_name="Ouma"),  # 0006  true dup, review band
            create_patient(first_name="Wanjiru", last_name="Njoroge"),  # 0007
            create_patient(first_name="Shiru", last_name="Mwangi"),  # 0008  true dup, missed -> FN
        ]
        self.tmp = Path(tempfile.mkdtemp()) / "planted.csv"
        ids = [x.gnh_id for x in self.p]
        self.tmp.write_text(f"# planted\ngnh_a,gnh_b\n{ids[0]},{ids[1]}\n{ids[4]},{ids[5]}\n{ids[6]},{ids[7]}\n")

    def test_no_answer_key(self):
        self.assertEqual(evaluate(Path("/nonexistent.csv")).status, "no_truth")

    def test_resolver_not_ready(self):
        with mock.patch("identity.views_accuracy.score_pair", side_effect=NotImplementedError):
            self.assertEqual(evaluate(self.tmp).status, "resolver_not_ready")

    def test_counts(self):
        with mock.patch("identity.views_accuracy.score_pair", side_effect=fake_score):
            ev = evaluate(self.tmp)
        self.assertEqual(ev.status, "ok")
        self.assertEqual((ev.likely.true_positives, ev.likely.false_positives, ev.likely.false_negatives), (1, 1, 2))
        self.assertEqual(ev.flagged.true_positives, 2)
        self.assertEqual(len(ev.missed), 1)
        self.assertEqual(len(ev.in_review), 1)
        self.assertEqual(ev.pairs_scored, 28)

    def test_page_renders(self):
        from django.contrib.auth import get_user_model

        self.client.force_login(get_user_model().objects.create_user("r", password="x", role="receptionist"))
        with (
            mock.patch("identity.views_accuracy.PLANTED_FILE", self.tmp),
            mock.patch("identity.views_accuracy.score_pair", side_effect=fake_score),
        ):
            # evaluate() binds the default path at definition time, so patch the view's call instead
            with mock.patch("identity.views_accuracy.evaluate", lambda: evaluate(self.tmp)):
                resp = self.client.get("/identity/accuracy/")
        self.assertContains(resp, "50%")  # precision 1/2
