"""Cover ranker — owner: Arthur.

Ranks who can cover an uncovered shift, with reasons: role and ward skills, not on leave,
no clash, enough rest (core setting staffing.rest_hours), under the weekly cap
(staffing.weekly_cap_hours), fewer recent extra shifts (fairness).

`evaluate()` is pure: it takes plain dataclasses and returns ranked + excluded people, so it can be
tested without a database. `evaluate_shift()` / `rank_cover()` load the data for a real Shift.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from core.roles import Role

# ASSUMPTION (confirm with hospital): ward shifts are nursing shifts, so only nurses are offered cover.
COVER_ROLES: frozenset[str] = frozenset({Role.NURSE})
# ASSUMPTION (confirm with hospital): fairness looks back this many days unless the
# core setting "staffing.fairness_days" exists (it is not in core.settings_store.DEFAULTS yet).
FAIRNESS_DAYS_FALLBACK = 28

# Soft-ranking weights. Higher score = better candidate.
BASE_SCORE = 100
HOME_WARD_BONUS = 15
WORKED_WARD_BONUS = 10
PER_EXTRA_SHIFT_PENALTY = 8
PER_WEEK_HOUR_PENALTY = 0.5


@dataclass(frozen=True)
class Block:
    """A shift a person already works."""

    shift_id: int
    ward_id: int
    ward_name: str
    start: datetime
    end: datetime
    is_extra: bool = False


@dataclass(frozen=True)
class Person:
    staff_id: int
    name: str
    role: str
    home_ward_id: int | None
    skills: frozenset[str]
    weekly_cap_hours: int | None  # None = use the rule default
    shifts: tuple[Block, ...] = ()
    approved_leave: tuple[tuple[date, date], ...] = ()


@dataclass(frozen=True)
class Slot:
    """The uncovered shift. Datetimes must be in hospital local time."""

    shift_id: int
    ward_id: int
    ward_name: str
    required_skills: frozenset[str]
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Rules:
    rest_hours: float
    weekly_cap_hours: float
    fairness_days: int
    roles: frozenset[str] = COVER_ROLES


@dataclass(frozen=True)
class CoverCandidate:
    staff_id: int
    staff_name: str
    rank: int  # 1 = best
    score: int
    reasons: tuple[str, ...] = ()  # stored in CoverOffer.reasons


@dataclass(frozen=True)
class Excluded:
    staff_id: int
    staff_name: str
    reasons: tuple[str, ...]
    other_role: bool = False  # excluded only because of role (doctors, lab...) — shown collapsed


@dataclass(frozen=True)
class CoverResult:
    ranked: tuple[CoverCandidate, ...]
    excluded: tuple[Excluded, ...]


def _hours(delta: timedelta) -> float:
    return delta.total_seconds() / 3600


def _fmt_hours(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".") + "h"


def _dates_touched(start: datetime, end: datetime) -> list[date]:
    """Calendar dates a shift touches (a 19:00–07:00 night touches two)."""
    last = (end - timedelta(seconds=1)).date()
    days, d = [], start.date()
    while d <= last:
        days.append(d)
        d += timedelta(days=1)
    return days


def _week_bounds(day: date) -> tuple[date, date]:
    monday = day - timedelta(days=day.weekday())
    return monday, monday + timedelta(days=6)


def evaluate(slot: Slot, people: list[Person], rules: Rules) -> CoverResult:
    """Split people into ranked candidates (best first) and excluded people (with the reasons)."""
    slot_hours = _hours(slot.end - slot.start)
    slot_dates = _dates_touched(slot.start, slot.end)
    week_start, week_end = _week_bounds(slot.start.date())
    fairness_from = slot.start - timedelta(days=rules.fairness_days)
    rest = timedelta(hours=rules.rest_hours)

    scored: list[tuple[float, str, Person, list[str]]] = []
    excluded: list[Excluded] = []

    for person in people:
        if person.role not in rules.roles:
            excluded.append(Excluded(person.staff_id, person.name, ("Different role for this shift",), other_role=True))
            continue

        hard: list[str] = []
        missing = sorted(slot.required_skills - person.skills)
        if missing:
            hard.append(f"Missing {slot.ward_name} skills: {', '.join(s.replace('_', ' ') for s in missing)}")

        if any(start <= d <= end for start, end in person.approved_leave for d in slot_dates):
            hard.append("On approved leave")

        others = [b for b in person.shifts if b.shift_id != slot.shift_id]
        rest_before: timedelta | None = None
        for b in others:
            if b.start < slot.end and slot.start < b.end:
                hard.append(f"Already on {b.ward_name} {b.start:%a %H:%M}–{b.end:%H:%M} (clash)")
            elif b.end <= slot.start:
                gap = slot.start - b.end
                rest_before = gap if rest_before is None else min(rest_before, gap)
                if gap < rest:
                    hard.append(
                        f"Only {_fmt_hours(_hours(gap))} rest after {b.ward_name} shift "
                        f"(needs {_fmt_hours(rules.rest_hours)})"
                    )
            elif b.start >= slot.end and b.start - slot.end < rest:
                gap = b.start - slot.end
                hard.append(
                    f"Only {_fmt_hours(_hours(gap))} rest before next {b.ward_name} shift "
                    f"(needs {_fmt_hours(rules.rest_hours)})"
                )

        week_shifts = [b for b in others if week_start <= b.start.date() <= week_end]
        week_hours = sum(_hours(b.end - b.start) for b in week_shifts)
        cap = person.weekly_cap_hours or rules.weekly_cap_hours
        if week_hours + slot_hours > cap:
            hard.append(f"Would reach {_fmt_hours(week_hours + slot_hours)} this week (cap {_fmt_hours(cap)})")

        if hard:
            excluded.append(Excluded(person.staff_id, person.name, tuple(hard)))
            continue

        recent_extra = sum(1 for b in others if b.is_extra and fairness_from <= b.start < slot.start)
        home = person.home_ward_id == slot.ward_id
        worked_ward = any(b.ward_id == slot.ward_id for b in week_shifts)

        score = BASE_SCORE - PER_EXTRA_SHIFT_PENALTY * recent_extra - PER_WEEK_HOUR_PENALTY * week_hours
        reasons = [f"{slot.ward_name} skills"]
        if home:
            score += HOME_WARD_BONUS
            reasons.append(f"{slot.ward_name} is home ward")
        elif worked_ward:
            score += WORKED_WARD_BONUS
            reasons.append(f"Already working {slot.ward_name} this week")
        reasons.append(f"{_fmt_hours(week_hours)} this week (cap {_fmt_hours(cap)})")
        reasons.append(
            f"{recent_extra} recent extra shift{'s' if recent_extra != 1 else ''} (last {rules.fairness_days} days)"
        )
        if rest_before is None or rest_before >= timedelta(hours=48):
            reasons.append("2+ days off before shift")
        else:
            reasons.append(f"{_fmt_hours(_hours(rest_before))} rest before shift")
        scored.append((score, person.name, person, reasons))

    scored.sort(key=lambda row: (-row[0], row[1]))
    ranked = tuple(
        CoverCandidate(p.staff_id, p.name, rank=i, score=round(score), reasons=tuple(reasons))
        for i, (score, _, p, reasons) in enumerate(scored, start=1)
    )
    excluded.sort(key=lambda e: (e.other_role, e.staff_name))
    return CoverResult(ranked=ranked, excluded=tuple(excluded))


# ------------------------------------------------------------------ database adapters


def current_rules() -> Rules:
    from core import settings_store

    try:
        fairness = int(settings_store.get("staffing.fairness_days"))
    except KeyError:
        fairness = FAIRNESS_DAYS_FALLBACK
    return Rules(
        rest_hours=float(settings_store.get("staffing.rest_hours")),
        weekly_cap_hours=float(settings_store.get("staffing.weekly_cap_hours")),
        fairness_days=fairness,
    )


def evaluate_shift(shift, rules: Rules | None = None) -> CoverResult:
    """Load every staff member's shifts and approved leave around `shift` and evaluate them."""
    from django.utils import timezone

    from staffing.models import LeaveRequest, LeaveStatus, Shift, Staff

    rules = rules or current_rules()
    local = timezone.localtime
    slot = Slot(
        shift_id=shift.pk,
        ward_id=shift.ward_id,
        ward_name=shift.ward.name,
        required_skills=frozenset(shift.ward.required_skills or []),
        start=local(shift.start),
        end=local(shift.end),
    )
    # Window wide enough for rest checks, the whole week and the fairness look-back.
    window_start = slot.start - timedelta(days=max(rules.fairness_days, 8))
    window_end = slot.end + timedelta(days=8)

    blocks: dict[int, list[Block]] = {}
    for s in (
        Shift.objects.filter(staff__isnull=False, start__lt=window_end, end__gt=window_start)
        .exclude(pk=shift.pk)
        .select_related("ward")
    ):
        blocks.setdefault(s.staff_id, []).append(
            Block(s.pk, s.ward_id, s.ward.name, local(s.start), local(s.end), s.is_extra)
        )
    leave: dict[int, list[tuple[date, date]]] = {}
    for lv in LeaveRequest.objects.filter(
        status=LeaveStatus.APPROVED, start_date__lte=slot.end.date(), end_date__gte=slot.start.date()
    ):
        leave.setdefault(lv.staff_id, []).append((lv.start_date, lv.end_date))

    people = [
        Person(
            staff_id=st.pk,
            name=st.name,
            role=st.role,
            home_ward_id=st.ward_id,
            skills=frozenset(st.skills or []),
            weekly_cap_hours=st.weekly_cap_hours,
            shifts=tuple(blocks.get(st.pk, ())),
            approved_leave=tuple(leave.get(st.pk, ())),
        )
        for st in Staff.objects.all()
    ]
    return evaluate(slot, people, rules)


def rank_cover(shift) -> list[CoverCandidate]:
    """Eligible staff only, best first. People on leave or clashing are excluded, not ranked low."""
    return list(evaluate_shift(shift).ranked)
