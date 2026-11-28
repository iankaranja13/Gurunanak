from django.test import SimpleTestCase, TestCase

from clinical.safety import (
    LookAlikeRule,
    NameParts,
    SafetyFactor,
    SafetyLevel,
    look_alike,
    name_tokens,
    safety_score,
)
from core.models import Setting


def names(first: str, last: str, middle: str = "") -> NameParts:
    return NameParts(first, middle, last)


class LookAlikeTest(SimpleTestCase):
    def test_mohammed_and_mohamed_ahmed_are_the_same_name(self):
        match = look_alike(names("Mohammed", "Ahmed"), names("Mohamed", "Ahmed"), threshold=85)
        self.assertIsNotNone(match)
        self.assertEqual(match.rule, LookAlikeRule.IDENTICAL)
        self.assertEqual(match.reason, "Same name, different spelling")
        self.assertGreaterEqual(match.similarity, 90)
        self.assertLess(match.similarity, 100)  # reported on the names as written

    def test_names_in_a_different_order_are_caught(self):
        match = look_alike(names("Ahmed", "Mohammed"), names("Mohammed", "Ahmed"), threshold=85)
        self.assertEqual(match.rule, LookAlikeRule.IDENTICAL)
        self.assertEqual(match.reason, "Same names in a different order")

    def test_sound_alike_names(self):
        match = look_alike(names("Fatuma", "Hassan"), names("Fatma", "Hassan"), threshold=85)
        self.assertEqual(match.rule, LookAlikeRule.SOUND_ALIKE)

    def test_achieng_and_akinyi_are_different_names(self):
        self.assertIsNone(look_alike(names("Mary", "Achieng"), names("Mary", "Akinyi"), threshold=85))

    def test_short_names_that_only_share_consonants_do_not_alert(self):
        self.assertIsNone(look_alike(names("John", "Kamau"), names("Jane", "Kamau"), threshold=85))

    def test_unrelated_names_do_not_alert(self):
        self.assertIsNone(look_alike(names("Grace", "Atieno"), names("Peter", "Mwangi"), threshold=85))

    def test_variants_come_from_the_data_file(self):
        self.assertEqual(name_tokens("Mohamed"), ["mohammed"])
        self.assertEqual(name_tokens("Otiyeno"), ["otieno"])
        self.assertEqual(name_tokens("Achieng"), ["achieng"])


class SafetyScoreTest(TestCase):
    def test_bands_follow_the_points(self):
        self.assertEqual(safety_score([]).level, SafetyLevel.GREEN)
        amber = safety_score([SafetyFactor("pending_review", "Possible duplicate", "1 match", 20)])
        self.assertEqual(amber.level, SafetyLevel.AMBER)
        self.assertEqual(amber.label, "Review recommended")
        red = safety_score([SafetyFactor("same_ward_lookalike", "Similar name on this ward", "x", 60)])
        self.assertEqual(red.level, SafetyLevel.RED)
        self.assertEqual(red.label, "Immediate attention")

    def test_every_point_is_explained(self):
        score = safety_score(
            [
                SafetyFactor("estimated_dob", "Estimated date of birth", "x", 10),
                SafetyFactor("same_ward_lookalike", "Similar name on this ward", "x", 60),
            ]
        )
        self.assertEqual(score.total, 70)
        self.assertEqual(score.factors[0].key, "same_ward_lookalike")  # biggest reason first
        self.assertEqual(score.explanation, "Similar name on this ward (+60); Estimated date of birth (+10)")

    def test_thresholds_are_settings_not_code(self):
        Setting.objects.create(key="ward.score_red", value=80)
        score = safety_score([SafetyFactor("same_ward_lookalike", "Similar name on this ward", "x", 60)])
        self.assertEqual(score.level, SafetyLevel.AMBER)
        self.assertEqual(score.red_at, 80)
