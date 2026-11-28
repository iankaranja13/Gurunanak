"""'Where's my result?' engine — owner: Nelson (problem 6).

Each lab order moves ordered → collected → processing → ready → reviewed.
Reception sees the latest step, which desk to ask and a stale flag. Never the result.

Stale rules (assumptions, shown in the app):
- Before 'ready': stale when the order is older than the test's expected turnaround.
- At 'ready' with no review: stale after `lab.default_stale_hours` → "Result ready, no review recorded, please verify".
- 'reviewed' is never stale.
"""

from dataclasses import dataclass
from datetime import datetime

from django.utils import timezone

from clinical.models import LabOrder, LabStep
from core import settings_store
from core.timers import hours_since, is_stale

STEP_ORDER = [LabStep.ORDERED, LabStep.COLLECTED, LabStep.PROCESSING, LabStep.READY, LabStep.REVIEWED]

# Where to send someone asking about an order, when the event didn't record a desk.
DEFAULT_DESK = {
    LabStep.ORDERED: "Lab reception (sample not yet taken)",
    LabStep.COLLECTED: "Lab reception",
    LabStep.PROCESSING: "Main lab",
    LabStep.READY: "Ordering clinician's desk",
    LabStep.REVIEWED: "Ordering clinician's desk",
}

# Which roles may record each step. Lab moves the sample; a doctor records the review.
STEP_ROLES = {
    LabStep.COLLECTED: {"lab", "nurse"},
    LabStep.PROCESSING: {"lab"},
    LabStep.READY: {"lab"},
    LabStep.REVIEWED: {"doctor"},
}


@dataclass(frozen=True)
class TimelineStep:
    step: str
    label: str
    time: datetime | None
    desk: str
    is_done: bool
    is_current: bool


@dataclass(frozen=True)
class LabStatus:
    order: LabOrder
    step: str
    step_label: str
    since: datetime
    hours_waiting: float
    desk: str
    is_stale: bool
    stale_reason: str  # empty when not stale; already ends in "please verify" where relevant
    next_step: str | None
    timeline: tuple[TimelineStep, ...]


def next_step(step: str) -> str | None:
    index = STEP_ORDER.index(step)
    return STEP_ORDER[index + 1] if index + 1 < len(STEP_ORDER) else None


def status_for(order: LabOrder, now: datetime | None = None) -> LabStatus:
    """Works on a LabOrder whose `events` were prefetched (ordered by time)."""
    now = now or timezone.now()
    events = list(order.events.all())
    reached = {e.step: e for e in events}
    latest = events[-1] if events else None
    step = latest.step if latest else LabStep.ORDERED
    since = latest.time if latest else order.ordered_at
    desk = (latest.desk if latest else "") or DEFAULT_DESK[step]

    stale_reason = ""
    if step == LabStep.READY:
        if is_stale(since, settings_store.get("lab.default_stale_hours"), now):
            stale_reason = "Result ready, no review recorded, please verify"
    elif step != LabStep.REVIEWED:
        turnaround = order.service.expected_turnaround_hours
        if is_stale(order.ordered_at, turnaround, now):
            stale_reason = f"Past the {turnaround}h expected turnaround, please verify"

    current_index = STEP_ORDER.index(step)
    timeline = tuple(
        TimelineStep(
            step=s,
            label=LabStep(s).label,
            time=reached[s].time if s in reached else (order.ordered_at if s == LabStep.ORDERED else None),
            desk=(reached[s].desk if s in reached else "") or DEFAULT_DESK[s],
            is_done=i <= current_index,
            is_current=i == current_index,
        )
        for i, s in enumerate(STEP_ORDER)
    )
    return LabStatus(
        order=order,
        step=step,
        step_label=LabStep(step).label,
        since=since,
        hours_waiting=hours_since(since, now),
        desk=desk,
        is_stale=bool(stale_reason),
        stale_reason=stale_reason,
        next_step=next_step(step),
        timeline=timeline,
    )


def can_record(role: str, step: str | None) -> bool:
    return step is not None and role in STEP_ROLES.get(step, set())
