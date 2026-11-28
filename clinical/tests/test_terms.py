from django.test import SimpleTestCase, TestCase

from clinical.models import ServiceAlias
from clinical.terms import StandardTerm, TermIndex, group_terms, normalise_term, standard_name
from clinical.tests.factories import full_blood_count


class NormaliseTermTest(SimpleTestCase):
    def test_case_spaces_and_punctuation(self):
        self.assertEqual(normalise_term("  F.B.C "), "fbc")
        self.assertEqual(normalise_term("Full   Haemogram"), "full haemogram")
        self.assertEqual(normalise_term("U/E"), "u e")


class StandardNameTest(TestCase):
    def setUp(self):
        self.service = full_blood_count()

    def test_cbc_fbc_and_full_haemogram_all_show_as_full_blood_count(self):
        for typed in ("CBC", "FBC", "Full Haemogram", "cbc", "F.B.C", "full haemogram "):
            term = standard_name(typed)
            self.assertEqual(term.standard_name, "Full Blood Count", typed)
            self.assertEqual(term.code, "FBC")
            self.assertEqual(term.original, typed)  # the original is kept, never overwritten

    def test_standard_name_and_code_are_recognised(self):
        self.assertEqual(standard_name("Full Blood Count").code, "FBC")

    def test_unmatched_names_come_back_unchanged(self):
        term = standard_name("Lipid profile")
        self.assertEqual(term, StandardTerm("Lipid profile", "Lipid profile", None))
        self.assertFalse(term.is_matched)

    def test_other_languages_fall_back_to_english_aliases(self):
        self.assertEqual(standard_name("CBC", language="sw").code, "FBC")
        ServiceAlias.objects.create(service=self.service, alias="Kipimo cha damu", language="sw")
        self.assertEqual(standard_name("kipimo cha damu", language="sw").standard_name, "Full Blood Count")

    def test_a_new_alias_needs_a_data_change_only(self):
        self.assertIsNone(standard_name("Haemogram").code)
        ServiceAlias.objects.create(service=self.service, alias="Haemogram", language="en")
        self.assertEqual(standard_name("Haemogram").code, "FBC")

    def test_index_is_reusable_for_many_lookups(self):
        index = TermIndex.load()
        with self.assertNumQueries(0):
            names = {index.lookup(t).standard_name for t in ("CBC", "FBC", "Full Haemogram")}
        self.assertEqual(names, {"Full Blood Count"})

    def test_original_is_shown_only_when_it_differs(self):
        self.assertTrue(standard_name("CBC").show_original)
        self.assertFalse(standard_name("full blood count").show_original)


class GroupTermsTest(SimpleTestCase):
    def test_cbc_and_fbc_group_as_one_test(self):
        groups = group_terms(
            [
                StandardTerm("Full Blood Count", "CBC", "FBC"),
                StandardTerm("Full Blood Count", "FBC", "FBC"),
                StandardTerm("Random Blood Sugar", "RBS", "RBS"),
            ]
        )
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0].standard_name, "Full Blood Count")
        self.assertEqual(groups[0].count, 2)
        self.assertEqual(groups[0].originals, ("CBC", "FBC"))
