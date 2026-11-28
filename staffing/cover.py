"""Cover ranker — owner: Arthur.

Ranks who can cover an uncovered shift, with reasons: role and ward skills, not on leave,
no clash, enough rest (core setting staffing.rest_hours), under the weekly cap
(staffing.weekly_cap_hours), fewer recent extra shifts (fairness).
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class CoverCandidate:
    staff_id: int
    staff_name: str
    rank: int  # 1 = best
    reasons: list[str] = field(default_factory=list)  # stored in CoverOffer.reasons


def rank_cover(shift) -> list[CoverCandidate]:
    """Eligible staff only, best first. People on leave or clashing are excluded, not ranked low."""
    raise NotImplementedError("Arthur: implement cover ranking")
