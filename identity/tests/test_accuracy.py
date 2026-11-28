"""Accuracy floors. Fails loudly if the resolver's recall or precision collapses. Owner: Ian."""

import unittest

from django.core.management import call_command
from django.test import TestCase

from identity.accuracy import evaluate, ground_truth_pairs
from identity.tests import fixtures

# Agreed floors (assumption — revisit with the team). Lenient = 'needs review' or above.
MIN_LENIENT_RECALL = 0.85
MIN_STRICT_PRECISION = 0.85


class FixtureAccuracyTest(TestCase):
    def test_floors_on_synthetic_planted_pairs(self):
        truth = fixtures.build()
        report = evaluate(true_pairs=truth)
        self.assertTrue(report["available"])
        lenient, strict = report["lenient"]["all"], report["strict"]["all"]
        self.assertGreaterEqual(lenient["recall"], MIN_LENIENT_RECALL, report["lenient"]["false_negatives"])
        self.assertGreaterEqual(strict["precision"], MIN_STRICT_PRECISION, report["strict"]["false_positives"])
        # Look-alike different people are never 'likely same'.
        self.assertEqual(report["strict"]["false_positives"], [])

    def test_no_ground_truth_is_reported_not_crashed(self):
        from pathlib import Path

        self.assertIsNone(ground_truth_pairs(Path("/nonexistent.csv")))


@unittest.skipIf(ground_truth_pairs() is None, "Delton's seed has not written identity/data/planted_duplicates.csv yet")
class SeedAccuracyTest(TestCase):
    def test_floors_on_seed_data(self):
        call_command("seed_demo", verbosity=0)
        report = evaluate()
        self.assertGreaterEqual(
            report["lenient"]["all"]["recall"], MIN_LENIENT_RECALL, report["lenient"]["false_negatives"]
        )
        self.assertGreaterEqual(
            report["strict"]["all"]["precision"], MIN_STRICT_PRECISION, report["strict"]["false_positives"]
        )
