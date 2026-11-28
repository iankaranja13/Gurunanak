"""Resolver unit tests — named cases from the brief plus properties. Owner: Ian."""

import itertools
from datetime import date

from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from identity.models import Band
from identity.resolver import (
    PersonFields,
    clean_name_tokens,
    is_placeholder_dob,
    name_similarity,
    normalise_name,
    normalise_phone,
    score_pair,
)

T = (85, 60)  # thresholds passed explicitly so these tests need no DB


def s(a: dict, b: dict, **kw):
    return score_pair(a, b, thresholds=T, **kw)


class PhoneTest(SimpleTestCase):
    def test_every_format(self):
        for raw in (
            "0712345678",
            "0712 345 678",
            "0712-345-678",
            "712345678",
            "+254712345678",
            "254712345678",
            "+254 (712) 345-678",
        ):
            self.assertEqual(normalise_phone(raw), "254712345678", raw)
        for raw in ("0112345678", "112345678", "+254112345678"):
            self.assertEqual(normalise_phone(raw), "254112345678", raw)

    def test_invalid_is_unknown(self):
        for raw in ("", None, "12", "0812345678", "abc", "071234567890123"):
            self.assertEqual(normalise_phone(raw), "", raw)


class NameNormaliseTest(SimpleTestCase):
    def test_punctuation_diacritics_honorifics(self):
        self.assertEqual(clean_name_tokens("Dr. José  O'Brien-Ñúñez"), ["jose", "obrien", "nunez"])
        self.assertEqual(clean_name_tokens("Mrs Mary W. Kamau"), ["mary", "w", "kamau"])

    def test_variants_mapped(self):
        self.assertEqual(normalise_name("Mohamed Otiyeno"), normalise_name("Muhammad Otieno"))

    def test_none_empty_unicode(self):
        self.assertEqual(clean_name_tokens(None), [])
        self.assertEqual(clean_name_tokens("  "), [])
        self.assertEqual(clean_name_tokens("Wanjirũ"), ["wanjiru"])
        r = s({}, {})
        self.assertEqual((r.score, r.band), (0, Band.DIFFERENT))
        s({"name": "李 明", "phone": None, "national_id": ""}, {"first_name": "Ñ"})  # must not crash


class NameMatchTest(SimpleTestCase):
    def test_mohamed_vs_mohammed_ahmed_never_likely(self):
        self.assertGreater(name_similarity("Mohammed Ahmed", "Mohamed Ahmed"), 0.9)  # ward banner signal
        a = {"name": "Mohamed Ahmed", "date_of_birth": "1980-03-04", "phone": "0711000001", "sex": "M"}
        b = {"name": "Mohammed Ahmed", "date_of_birth": "1975-06-01", "phone": "0722000002", "sex": "M"}
        self.assertNotEqual(s(a, b).band, Band.LIKELY)
        # Even with nothing else to compare, a name alone is never 'likely same'.
        self.assertEqual(
            s({"name": "Mohamed Ahmed", "sex": "M"}, {"name": "Mohammed Ahmed", "sex": "M"}).band, Band.REVIEW
        )

    def test_otieno_otiyeno_same_dob_and_phone_is_likely(self):
        r = s(
            {"name": "John Otieno", "date_of_birth": "1990-05-06", "phone": "0712345678"},
            {"name": "John Otiyeno", "date_of_birth": "1990-05-06", "phone": "+254 712 345 678"},
        )
        self.assertEqual(r.band, Band.LIKELY)
        self.assertIn("name spelling variant", r.summary)
        self.assertIn("same phone", r.summary)

    def test_name_order_swap(self):
        r = s(
            {"first_name": "Kamau", "last_name": "Mary", "phone": "0712345678"},
            {"name": "Mary Kamau", "phone": "712345678"},
        )
        self.assertEqual(r.band, Band.LIKELY)
        self.assertIn("name order swapped", r.reasons["name"].note)

    def test_initials_mary_w_kamau(self):
        a = PersonFields(first_name="Mary W.", last_name="Kamau", phone="0712 345 678")
        b = PersonFields(first_name="Mary", middle_name="Wanjiru", last_name="Kamau", phone="254712345678")
        r = s(a, b)
        self.assertEqual(r.band, Band.LIKELY)
        self.assertIn("middle initial matches", r.reasons["name"].note)

    def test_achieng_and_akinyi_are_distinct(self):
        self.assertLess(name_similarity("Grace Achieng", "Grace Akinyi"), 0.85)
        self.assertNotEqual(normalise_name("Achieng"), normalise_name("Akinyi"))
        r = s(
            {"name": "Grace Achieng", "date_of_birth": "1990-05-06"},
            {"name": "Grace Akinyi", "date_of_birth": "1990-05-06"},
        )
        self.assertNotEqual(r.band, Band.LIKELY)
        self.assertNotIn("married", r.summary)

    def test_names_that_only_sound_close_are_not_the_same(self):
        dob = {"date_of_birth": "1990-05-06", "sex": "F"}
        for x, y in (("Wanjiru", "Wanjiku"), ("Njeri", "Njoki"), ("Atieno", "Achieng")):
            r = s({"name": f"Grace {x}", **dob}, {"name": f"Grace {y}", **dob})
            self.assertNotEqual(r.band, Band.LIKELY, (x, y))
            self.assertIn("are different names", r.reasons["name"].note)
        # Erick vs Patrick (Jaro-Winkler ~0.76) is not a spelling slip and must not say "same name".
        r = s(
            {"name": "Erick Ochieng", "date_of_birth": "1992", "sex": "M"},
            {"name": "Patrick Ochieng", "date_of_birth": "2006", "sex": "M"},
        )
        self.assertEqual(r.band, Band.DIFFERENT)
        self.assertNotIn("same name", r.summary)

    def test_married_name_change_reduced_never_full(self):
        r = s(
            {"name": "Jane Wambui", "date_of_birth": "1988-02-03", "phone": "0700111222", "sex": "F"},
            {"name": "Jane Otieno", "date_of_birth": "1988-02-03", "phone": "0700111222", "sex": "F"},
        )
        self.assertIn("possible married-name change", r.reasons["name"].note)
        self.assertLess(r.reasons["name"].points, r.reasons["name"].max_points)
        self.assertIn(r.band, (Band.REVIEW, Band.LIKELY))


class FieldRulesTest(SimpleTestCase):
    def test_missing_phone_is_unknown_not_mismatch(self):
        with_phone = s(
            {"name": "Ann Njeri", "date_of_birth": "1991-07-08", "phone": "0712000111"},
            {"name": "Ann Njeri", "date_of_birth": "1991-07-08"},
        )
        self.assertEqual(with_phone.reasons["phone"].max_points, 0)
        self.assertEqual(with_phone.score, 100)

    def test_placeholder_dobs(self):
        self.assertTrue(is_placeholder_dob(date(1980, 1, 1)))
        self.assertTrue(is_placeholder_dob(date(1900, 6, 6)))
        self.assertTrue(is_placeholder_dob(date(1980, 6, 6), estimated=True))
        self.assertFalse(is_placeholder_dob(date(1980, 6, 6)))
        r = s(
            {"name": "Peter Kariuki", "date_of_birth": "1970"}, {"name": "Peter Kariuki", "date_of_birth": "1971-01-01"}
        )
        self.assertLess(r.reasons["dob"].max_points, 20)
        self.assertNotEqual(r.band, Band.LIKELY)  # placeholder DOB is not strong evidence

    def test_transposed_dob_small_credit(self):
        r = s(
            {"name": "Jane Wambui", "date_of_birth": "1988-02-03"},
            {"name": "Jane Wambui", "date_of_birth": "1988-03-02"},
        )
        self.assertEqual(r.reasons["dob"].note, "day and month swapped in date of birth")
        self.assertTrue(0 < r.reasons["dob"].points < r.reasons["dob"].max_points)

    def test_national_id_mismatch_caps_band(self):
        a = {"name": "Jane Wambui", "date_of_birth": "1988-02-03", "phone": "0700111222", "national_id": "12345678"}
        b = {**a, "national_id": "87654321"}
        self.assertEqual(s(a, b).band, Band.REVIEW)

    def test_national_id_match_floors_at_likely_unless_names_differ(self):
        a = {"name": "Jane Wambui", "national_id": "12345678", "phone": "0700111222"}
        self.assertEqual(
            s(a, {"name": "Jane Wambui", "national_id": "12345678", "phone": "0799000000"}).band, Band.LIKELY
        )
        self.assertEqual(s(a, {"name": "Peter Kariuki", "national_id": "12345678"}).band, Band.REVIEW)

    def test_shared_family_phone_cut(self):
        a = {"name": "Brian Mwangi", "phone": "0712345678"}
        b = {"name": "Brian Mwangi", "phone": "0712345678"}
        normal = s(a, b)
        shared = s(a, b, shared_phones=frozenset({"254712345678"}))
        self.assertEqual(normal.band, Band.LIKELY)
        self.assertNotEqual(shared.band, Band.LIKELY)
        self.assertIn("shared", shared.reasons["phone"].note)

    def test_sex_conflict_penalty_missing_neutral(self):
        base = {"name": "Sam Kip", "date_of_birth": "1990-05-06", "phone": "0712345678"}
        same = s({**base, "sex": "M"}, {**base, "sex": "M"}).score
        unknown = s({**base, "sex": "M"}, {**base, "sex": "U"}).score
        diff = s({**base, "sex": "M"}, {**base, "sex": "F"}).score
        self.assertEqual(unknown, 100)
        self.assertLess(diff, same)


CASES = [
    {},
    {"name": "Mary W. Kamau", "phone": "0712 345 678", "sex": "F"},
    {
        "first_name": "Mary",
        "middle_name": "Wanjiru",
        "last_name": "Kamau",
        "phone": "254712345678",
        "date_of_birth": "1985-04-12",
        "sex": "F",
    },
    {"name": "Kamau Mary", "date_of_birth": "1985-12-04", "national_id": "22334455"},
    {"name": "Mohamed Ahmed", "date_of_birth": "1970", "sex": "M"},
    {"name": "Mohammed Ahmed", "date_of_birth": "1970-01-01", "sex": "M", "phone": "0711000001"},
    {"name": "Grace Achieng", "national_id": "22334455", "sex": "F"},
    {"name": "Grace Akinyi", "phone": "0711000001", "sex": "M"},
    {"name": "José Ñúñez", "phone": "abc"},
]


class PropertyTest(TestCase):
    def test_symmetric_bounded_deterministic_and_no_db(self):
        with CaptureQueriesContext(connection) as ctx:
            for a, b in itertools.product(CASES, repeat=2):
                r1, r2 = s(a, b), s(b, a)
                self.assertEqual((r1.score, r1.band), (r2.score, r2.band), (a, b))
                self.assertTrue(0 <= r1.score <= 100)
                self.assertEqual(s(a, b), r1)  # deterministic
                self.assertAlmostEqual(
                    name_similarity(PersonFields.from_dict(a), PersonFields.from_dict(b)),
                    name_similarity(PersonFields.from_dict(b), PersonFields.from_dict(a)),
                )
        self.assertEqual(len(ctx.captured_queries), 0, "score_pair must not touch the database")
