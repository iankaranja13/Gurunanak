"""Rules and timers engine — stale and due flags shared by lab status (Nelson),
booking age (Nelson) and follow-ups (Rich).
"""

from datetime import datetime

from django.utils import timezone


def hours_since(moment: datetime, now: datetime | None = None) -> float:
    now = now or timezone.now()
    return (now - moment).total_seconds() / 3600


def is_stale(step_time: datetime, allowed_hours: float, now: datetime | None = None) -> bool:
    """True when a step has waited longer than allowed. Wording on screen: 'please verify'."""
    return hours_since(step_time, now) > allowed_hours
