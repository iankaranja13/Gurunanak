"""Pure tests for the cover ranker — no database."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from core.roles import Role
from staffing.cover import Block, Person, Rules, Slot, evaluate

NBO = ZoneInfo("Africa/Nairobi")
WARD_B, WARD_A = 2, 1
SKILLS_B = frozenset({"adult_medical", "iv_cannulation"})
RULES = Rules(rest_hours=11, weekly_cap_hours=52, fairness_days=28)


def at(day: int, hour: int) -> datetime:
    # 2026-11-30 is a Monday.
    return datetime(2026, 11, 30, hour, tzinfo=NBO) + timedelta(days=day)


SLOT = Slot(shift_id=999, ward_id=WARD_B, ward_name="Ward B", required_skills=SKILLS_B, start=at(2, 19), end=at(3, 7))


def nurse(staff_id: int, name: str, **kw) -> Person:
    defaults = dict(role=Role.NURSE, home_ward_id=WARD_B, skills=SKILLS_B, weekly_cap_hours=None)
    defaults.update(kw)
    return Person(staff_id=staff_id, name=name, **defaults)


def block(i: int, start: datetime, hours: int = 12, ward_id: int = WARD_B, extra: bool = False) -> Block:
    return Block(i, ward_id, "Ward B" if ward_id == WARD_B else "Ward A", start, start + timedelta(hours=hours), extra)


class CoverRankerTest(SimpleTestCase):
    def names(self, result) -> list[str]:
        return [c.staff_name for c in result.ranked]

    def excluded(self, result, name: str) -> tuple[str, ...]:
        return next(e.reasons for e in result.excluded if e.staff_name == name)

    def test_person_on_approved_leave_is_never_ranked(self):
        joyce = nurse(1, "Joyce", approved_leave=((date(2026, 12, 1), date(2026, 12, 3)),))
        result = evaluate(SLOT, [joyce, nurse(2, "Peter")], RULES)
        self.assertEqual(self.names(result), ["Peter"])
        self.assertIn("On approved leave", self.excluded(result, "Joyce"))

    def test_leave_starting_the_morning_after_a_night_shift_still_excludes(self):
        # The night shift runs into 07:00 on day 3; leave that day overlaps it.
        p = nurse(1, "Asha", approved_leave=((SLOT.end.date(), SLOT.end.date()),))
        self.assertEqual(self.names(evaluate(SLOT, [p], RULES)), [])

    def test_clash_is_excluded(self):
        p = nurse(1, "Asha", shifts=(block(1, at(2, 19), ward_id=WARD_A),))
        result = evaluate(SLOT, [p], RULES)
        self.assertEqual(self.names(result), [])
        self.assertTrue(any("clash" in r for r in self.excluded(result, "Asha")))

    def test_rest_hours_before_and_after_are_enforced(self):
        before = nurse(1, "Before", shifts=(block(1, at(2, 7), hours=10),))  # ends 17:00, 2h before
        after = nurse(2, "After", shifts=(block(2, at(3, 15)),))  # starts 8h after 07:00
        ok = nurse(3, "Rested", shifts=(block(3, at(2, 7), hours=1),))  # ends 08:00, 11h before
        result = evaluate(SLOT, [before, after, ok], RULES)
        self.assertEqual(self.names(result), ["Rested"])
        self.assertTrue(any("2h rest" in r for r in self.excluded(result, "Before")))
        self.assertTrue(any("8h rest" in r for r in self.excluded(result, "After")))

    def test_rest_hours_follow_the_rule_value(self):
        p = nurse(1, "Asha", shifts=(block(1, at(2, 7), hours=4),))  # 8h rest
        self.assertEqual(self.names(evaluate(SLOT, [p], RULES)), [])
        relaxed = Rules(rest_hours=8, weekly_cap_hours=52, fairness_days=28)
        self.assertEqual(self.names(evaluate(SLOT, [p], relaxed)), ["Asha"])

    def test_weekly_cap_is_enforced_including_personal_cap(self):
        # 3 × 12h = 36h already this week (Mon, Tue, Sat days); the 12h slot makes 48h.
        three = (block(1, at(0, 7)), block(2, at(1, 7)), block(3, at(5, 7)))
        full = nurse(1, "Full", shifts=three + (block(4, at(6, 7)),))  # 48h → 60h
        part_time = nurse(2, "Part", weekly_cap_hours=36, shifts=three)  # 36h → 48h > 36
        fine = nurse(3, "Fine", shifts=three)  # 36h → 48h ≤ 52
        result = evaluate(SLOT, [full, part_time, fine], RULES)
        self.assertEqual(self.names(result), ["Fine"])
        self.assertTrue(any("cap 52h" in r for r in self.excluded(result, "Full")))
        self.assertTrue(any("cap 36h" in r for r in self.excluded(result, "Part")))

    def test_wrong_role_and_missing_skills_are_excluded(self):
        doctor = nurse(1, "Dr", role=Role.DOCTOR)
        paeds = nurse(2, "Paeds", skills=frozenset({"paediatric"}), home_ward_id=3)
        result = evaluate(SLOT, [doctor, paeds], RULES)
        self.assertEqual(self.names(result), [])
        self.assertTrue(next(e for e in result.excluded if e.staff_name == "Dr").other_role)
        self.assertTrue(any("Missing Ward B skills" in r for r in self.excluded(result, "Paeds")))

    def test_soft_ranking_prefers_fewer_extra_shifts_home_ward_and_fewer_hours(self):
        busy = nurse(1, "Busy", shifts=(block(1, at(0, 7)), block(2, at(1, 7))))  # 24h, home ward
        float_ = nurse(2, "Float", home_ward_id=None)  # 0h, no ward link
        extra = nurse(3, "Extra", shifts=(block(3, at(-10, 7), extra=True), block(4, at(-7, 7), extra=True)))
        home = nurse(4, "Home")  # 0h, home ward
        result = evaluate(SLOT, [busy, float_, extra, home], RULES)
        self.assertEqual(self.names(result)[0], "Home")
        self.assertLess(self.names(result).index("Float"), self.names(result).index("Extra"))
        top = result.ranked[0]
        self.assertEqual(top.rank, 1)
        self.assertIn("Ward B skills", top.reasons)
        self.assertIn("0h this week (cap 52h)", top.reasons)
        self.assertIn("0 recent extra shifts (last 28 days)", top.reasons)
        extra_reasons = next(c.reasons for c in result.ranked if c.staff_name == "Extra")
        self.assertIn("2 recent extra shifts (last 28 days)", extra_reasons)

    def test_rest_reason_shows_hours(self):
        p = nurse(1, "Asha", shifts=(block(1, at(2, 5) - timedelta(hours=12)),))  # ends 05:00, 14h before
        self.assertIn("14h rest before shift", evaluate(SLOT, [p], RULES).ranked[0].reasons)
