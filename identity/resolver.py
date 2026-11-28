"""Resolver engine — owner: Ian.

THE SCORING CONTRACT. Other people build against these signatures (registration, review queue,
camps, accuracy page). Change a signature only after telling the team.

Rules from the proposal:
- Plain arithmetic, no LLM. rapidfuzz for similarity, jellyfish for sound-alikes.
- Fields: name, date of birth, phone, national ID, sex. Score 0-100, three bands.
- Missing value = unknown (0 points), never a mismatch. Estimated DOBs count for less.
- Name variants come from identity/data/name_variants.csv (Achieng and Akinyi are DIFFERENT names).
"""

import csv
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

import jellyfish
from rapidfuzz import fuzz

from identity.models import Band, Sex

VARIANTS_CSV = Path(__file__).resolve().parent / "data" / "name_variants.csv"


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


@lru_cache(maxsize=1)
def _name_variants() -> dict[str, str]:
    """Load variant → canonical mapping from identity/data/name_variants.csv."""
    mapping: dict[str, str] = {}
    try:
        with VARIANTS_CSV.open(encoding="utf-8") as handle:
            lines = (ln for ln in handle if ln.strip() and not ln.lstrip().startswith("#"))
            for row in csv.DictReader(lines):
                canonical = _clean_token(row.get("canonical") or "")
                variant = _clean_token(row.get("variant") or "")
                if canonical and variant:
                    mapping[variant] = canonical
                    mapping.setdefault(canonical, canonical)
    except FileNotFoundError:
        pass
    return mapping


def _clean_token(raw: str) -> str:
    text = unicodedata.normalize("NFKD", raw or "").encode("ascii", "ignore").decode("ascii").casefold()
    return re.sub(r"[^a-z]", "", text)


def _raw_tokens(raw: str) -> list[str]:
    text = unicodedata.normalize("NFKD", raw or "").encode("ascii", "ignore").decode("ascii").casefold()
    return [tok for tok in re.sub(r"[^a-z\s]", " ", text).split() if tok]


def normalise_name(raw: str) -> list[str]:
    """Lower-case tokens with punctuation removed and known spelling variants mapped. Owner: Ian."""
    variants = _name_variants()
    return [variants.get(tok, tok) for tok in _raw_tokens(raw)]


def _normalise_national_id(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"[^a-z0-9]", "", raw.strip().lower())


def _token_similarity(a: str, b: str) -> tuple[float, str]:
    """Compare two normalised name tokens. Returns (0.0..1.0, kind)."""
    if a == b:
        return 1.0, "exact"
    ratio = fuzz.ratio(a, b)
    if ratio >= 88:
        return ratio / 100.0, "typo"
    if len(a) >= 3 and len(b) >= 3 and jellyfish.metaphone(a) == jellyfish.metaphone(b) and ratio >= 72:
        return 0.88, "sound"
    if ratio >= 80:
        return ratio / 100.0, "similar"
    return 0.0, "none"


def _score_names(a: PersonFields, b: PersonFields) -> FieldScore:
    raw_a = " ".join(p for p in (a.first_name, a.middle_name, a.last_name) if p)
    raw_b = " ".join(p for p in (b.first_name, b.middle_name, b.last_name) if p)
    orig_a, orig_b = _raw_tokens(raw_a), _raw_tokens(raw_b)
    tok_a, tok_b = normalise_name(raw_a), normalise_name(raw_b)
    if not tok_a or not tok_b:
        return FieldScore(0, "name not recorded on one record")

    if tok_a == tok_b:
        if orig_a == orig_b:
            return FieldScore(40, "same name")
        return FieldScore(40, "same name (spelling variant)")

    if sorted(tok_a) == sorted(tok_b):
        return FieldScore(38, "names in different order")

    # Match each token in the shorter list greedily to the best unmatched token in the longer list.
    shorter, longer = (tok_a, tok_b) if len(tok_a) <= len(tok_b) else (tok_b, tok_a)
    remaining = list(longer)
    matched_scores: list[float] = []
    kinds: list[str] = []
    for tok in shorter:
        best_idx = -1
        best_sim = 0.0
        best_kind = "none"
        for idx, cand in enumerate(remaining):
            sim, kind = _token_similarity(tok, cand)
            if sim > best_sim:
                best_sim, best_kind, best_idx = sim, kind, idx
        if best_idx >= 0 and best_sim > 0:
            remaining.pop(best_idx)
            matched_scores.append(best_sim)
            kinds.append(best_kind)
        else:
            matched_scores.append(0.0)
            kinds.append("none")

    matched_count = sum(1 for s in matched_scores if s > 0)
    if matched_count == 0:
        return FieldScore(0, "different names")

    avg = sum(matched_scores) / len(shorter)

    # Single-token query (e.g. live search while typing first name only): cap below review threshold.
    if len(shorter) == 1:
        pts = round(22 * avg)
        note = "partial name match" if kinds[0] == "exact" else "similar partial name"
        return FieldScore(pts, note)

    # All tokens in shorter name matched (e.g. missing middle name, or minor spelling/sound-alike).
    if matched_count == len(shorter):
        if all(k == "exact" for k in kinds):
            return FieldScore(36, "matching names (middle name omitted on one record)")
        pts = round(38 * avg)
        if "sound" in kinds:
            return FieldScore(pts, "names sound alike")
        return FieldScore(pts, "very similar names")

    # Only some tokens matched (e.g. sisters Achieng Otieno & Akinyi Otieno sharing surname).
    pts = round(14 * avg)
    return FieldScore(pts, "partial name overlap (different given name)")


def _band_for_thresholds(score: int, likely: int, review: int) -> Band:
    if score >= likely:
        return Band.LIKELY
    if score >= review:
        return Band.REVIEW
    return Band.DIFFERENT


def _score_pair_with_thresholds(a: PersonFields, b: PersonFields, likely: int, review: int) -> MatchResult:
    reasons: dict[str, FieldScore] = {}

    reasons["name"] = _score_names(a, b)

    if a.date_of_birth and b.date_of_birth:
        estimated = a.dob_is_estimated or b.dob_is_estimated
        if a.date_of_birth == b.date_of_birth:
            reasons["dob"] = FieldScore(
                10 if estimated else 25,
                "same date of birth (estimated)" if estimated else "same date of birth",
            )
        elif estimated and a.date_of_birth.year == b.date_of_birth.year:
            reasons["dob"] = FieldScore(10, "same birth year (one date is estimated)")
        elif estimated:
            reasons["dob"] = FieldScore(0, "different DOB, but one date is estimated")
        else:
            reasons["dob"] = FieldScore(-20, "different date of birth")
    else:
        reasons["dob"] = FieldScore(0, "not recorded on one record")

    phone_a, phone_b = normalise_phone(a.phone), normalise_phone(b.phone)
    if phone_a and phone_b:
        if phone_a == phone_b:
            reasons["phone"] = FieldScore(25, "same phone")
        else:
            reasons["phone"] = FieldScore(0, "different phone")
    else:
        reasons["phone"] = FieldScore(0, "not recorded on one record")

    nid_a, nid_b = _normalise_national_id(a.national_id), _normalise_national_id(b.national_id)
    if nid_a and nid_b:
        if nid_a == nid_b:
            reasons["national_id"] = FieldScore(35, "same national ID")
        else:
            reasons["national_id"] = FieldScore(-35, "different national ID")
    else:
        reasons["national_id"] = FieldScore(0, "not recorded on one record")

    if a.sex != Sex.UNKNOWN and b.sex != Sex.UNKNOWN:
        if a.sex == b.sex:
            reasons["sex"] = FieldScore(5, "same sex")
        else:
            reasons["sex"] = FieldScore(-20, "different sex")
    else:
        reasons["sex"] = FieldScore(0, "not recorded on one record")

    score = max(0, min(100, sum(r.points for r in reasons.values())))
    return MatchResult(score=score, band=_band_for_thresholds(score, likely, review), reasons=reasons)


def score_pair(a: PersonFields, b: PersonFields) -> MatchResult:
    """Score two people (0-100) with transparent per-field reasons. Owner: Ian."""
    from core.settings_store import get

    return _score_pair_with_thresholds(a, b, get("resolver.band_likely"), get("resolver.band_review"))


def band_for(score: int) -> Band:
    from core.settings_store import get

    return _band_for_thresholds(score, get("resolver.band_likely"), get("resolver.band_review"))


def find_candidates(query: PersonFields, limit: int = 5) -> list[tuple["object", MatchResult]]:
    """Live duplicate check: existing Patients most likely to be `query`, best first.

    Returns [(patient, MatchResult), ...] excluding the DIFFERENT band. Owner: Ian.
    """
    from core.settings_store import get
    from identity.models import Patient

    likely, review = get("resolver.band_likely"), get("resolver.band_review")
    hits: list[tuple[object, MatchResult]] = []
    for patient in Patient.objects.all():
        result = _score_pair_with_thresholds(query, PersonFields.from_patient(patient), likely, review)
        if result.band != Band.DIFFERENT:
            hits.append((patient, result))
    hits.sort(key=lambda pair: (-pair[1].score, pair[0].last_name, pair[0].first_name))
    return hits[:limit]


def search_live_matches(query: PersonFields, limit: int = 6) -> list[tuple["object", MatchResult]]:
    """Live registration helper: returns LIKELY/REVIEW matches plus strong single-field partial hits.

    When reception has only typed a phone number, national ID, or name so far, this surfaces
    matching records immediately so duplicates are caught before the whole form is filled.
    """
    from core.settings_store import get
    from identity.models import Patient

    has_name = bool(normalise_name(" ".join((query.first_name, query.middle_name, query.last_name))))
    has_phone = bool(normalise_phone(query.phone))
    has_nid = bool(_normalise_national_id(query.national_id))
    if not (has_name or has_phone or has_nid):
        return []

    likely, review = get("resolver.band_likely"), get("resolver.band_review")
    hits: list[tuple[object, MatchResult]] = []
    for patient in Patient.objects.all():
        result = _score_pair_with_thresholds(query, PersonFields.from_patient(patient), likely, review)
        if result.band != Band.DIFFERENT:
            hits.append((patient, result))
            continue
        # Surface strong single-field hits while typing (exact phone, exact national ID, or strong name match)
        # as long as there is no hard contradicting DOB/national ID/sex mismatch.
        hard_mismatch = any(r.points < 0 for r in result.reasons.values())
        if hard_mismatch:
            continue
        if (
            result.reasons["national_id"].points >= 30
            or result.reasons["phone"].points >= 25
            or result.reasons["name"].points >= 22
        ):
            hits.append((patient, result))
    hits.sort(key=lambda pair: (-pair[1].score, pair[0].last_name, pair[0].first_name))
    return hits[:limit]
