"""Resolver engine — owner: Ian.

THE SCORING CONTRACT. Other people build against these signatures (registration, review queue,
camps, accuracy page). Change a signature only after telling the team.

Rules from the proposal:
- Plain arithmetic, no LLM. rapidfuzz for similarity, jellyfish for sound-alikes.
- Fields: name, date of birth, phone, national ID, sex. Score 0-100, three bands.
- Missing value = unknown (0 points), never a mismatch. Estimated DOBs count for less.
- Name variants come from identity/data/name_variants.csv (Achieng and Akinyi are DIFFERENT names).
"""

import re
from dataclasses import dataclass, field
from datetime import date

from identity.models import Band


@dataclass(frozen=True)
class PersonFields:
    """What the resolver compares. Build from a Patient, a registration form or a camp referral."""

    first_name: str = ""
    middle_name: str = ""
    last_name: str = ""
    date_of_birth: date | None = None
    dob_is_estimated: bool = False
    phone: str = ""  # any format; normalise_phone() is applied inside
    national_id: str | None = None
    sex: str = "U"

    @classmethod
    def from_patient(cls, patient) -> "PersonFields":
        return cls(
            first_name=patient.first_name,
            middle_name=patient.middle_name,
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            dob_is_estimated=patient.dob_is_estimated,
            phone=patient.phone,
            national_id=patient.national_id,
            sex=patient.sex,
        )


@dataclass(frozen=True)
class FieldScore:
    points: int  # contribution to the 0-100 total (may be negative for a hard mismatch)
    note: str  # human reason, e.g. "same phone", "names in different order"


@dataclass(frozen=True)
class MatchResult:
    score: int  # 0-100
    band: Band
    reasons: dict[str, FieldScore] = field(default_factory=dict)  # keys: name, dob, phone, national_id, sex

    def reasons_json(self) -> dict:
        """Shape stored in MatchCandidate.reasons."""
        return {k: {"points": v.points, "note": v.note} for k, v in self.reasons.items()}


def normalise_phone(raw: str) -> str:
    """07xx / +2547xx / 2547xx / 7xx → 2547xxxxxxxx. Returns "" if it can't be read."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("254") and len(digits) == 12:
        return digits
    if digits.startswith("0") and len(digits) == 10:
        return "254" + digits[1:]
    if len(digits) == 9 and digits[0] in "71":
        return "254" + digits
    return ""


def normalise_name(raw: str) -> list[str]:
    """Lower-case tokens with punctuation removed and known spelling variants mapped. Owner: Ian."""
    raise NotImplementedError("Ian: implement name normaliser")


def score_pair(a: PersonFields, b: PersonFields) -> MatchResult:
    """Score two people. Owner: Ian."""
    raise NotImplementedError("Ian: implement scoring")


def band_for(score: int) -> Band:
    from core.settings_store import get

    if score >= get("resolver.band_likely"):
        return Band.LIKELY
    if score >= get("resolver.band_review"):
        return Band.REVIEW
    return Band.DIFFERENT


def find_candidates(query: PersonFields, limit: int = 5) -> list[tuple["object", MatchResult]]:
    """Live duplicate check: existing Patients most likely to be `query`, best first.

    Returns [(patient, MatchResult), ...] excluding the DIFFERENT band. Owner: Ian.
    """
    raise NotImplementedError("Ian: implement candidate search")
