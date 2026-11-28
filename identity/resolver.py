"""Resolver engine — owner: Ian.

THE SCORING CONTRACT (see identity/RESOLVER_CONTRACT.md). Other people build against these signatures
(registration, review queue, camps, ward banner, accuracy page). Change a signature only after telling the team.

Public API
    score_pair(a, b) -> MatchResult             a, b: Patient | PersonFields | dict
    find_candidates(query, limit=5, min_band=Band.REVIEW) -> [(Patient, MatchResult), ...]
    generate_candidates(patient=None) -> int    upserts MatchCandidate rows (idempotent)
    name_similarity(a, b) -> float 0..1         strings, Patients, PersonFields or dicts
    normalise_phone(raw) -> "2547xxxxxxxx" | ""
    normalise_name(raw) -> [tokens]
    band_for(score) -> Band

Rules:
- Flag, never merge. Scoring is plain arithmetic: no LLM, no network, deterministic.
  score_pair() and name_similarity() never touch the database.
- Missing value = unknown (the field drops out of the denominator), never a mismatch.
- Estimated / placeholder birth dates count for less.
- Name variants come from identity/data/name_variants.csv (Delton). Achieng and Akinyi are DIFFERENT names.
- rapidfuzz (Jaro-Winkler) for spelling similarity; jellyfish phonetics only as a small supporting nudge
  because it is English-centric. The variants file is the authority.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import jellyfish
from rapidfuzz.distance import JaroWinkler, Levenshtein

from identity.models import Band

# ---------------------------------------------------------------------------------------------
# ASSUMPTIONS — every tunable number lives here (band thresholds live in core.settings_store:
# resolver.band_likely / resolver.band_review). These are assumptions, not validated values.
# ---------------------------------------------------------------------------------------------
ASSUMPTIONS: dict[str, Any] = {
    # Maximum points per field. They sum to 100.
    "weights": {"name": 40, "national_id": 20, "dob": 20, "phone": 15, "sex": 5},
    # An estimated / placeholder birth date is only worth this many points (instead of 20).
    "dob_estimated_max": 8,
    # Estimated birth years within this many years count as agreeing.
    "dob_estimated_year_tolerance": 2,
    # Share of DOB points for a day/month swap (05/03 vs 03/05) and for the same birth year only.
    "dob_transposed_share": 0.5,
    "dob_same_year_share": 0.25,
    # A phone number on this many records or more is treated as a shared (family) phone...
    "shared_phone_min_records": 3,
    # ...and is only worth this many points (instead of 15).
    "shared_phone_max": 5,
    # Name similarity below this earns no name points.
    "name_min_similarity": 0.6,
    # Name tokens less similar than this earn nothing. Jaro-Winkler gives ~0.5 to unrelated names and ~0.77 to
    # different names like Erick/Patrick or Atieno/Achieng, so only near-identical spellings count.
    "token_partial_floor": 0.85,
    # Two name tokens at or above this similarity are "the same name".
    "token_match": 0.85,
    # Possible married-name change: share of name points (never full credit).
    "married_name_share": 0.5,
    # Same national ID floors the score at 'likely' only if names are at least this similar.
    "national_id_name_floor": 0.5,
    # Points subtracted when both records state a different sex.
    "sex_conflict_penalty": 5,
}

HONORIFICS = frozenset(
    {"mr", "mrs", "ms", "miss", "mx", "dr", "prof", "rev", "fr", "sr", "sister", "pastor", "hon", "eng", "jr", "snr"}
)

# Pairs that look alike but are DIFFERENT names. Never treated as variants or spelling slips.
# Extend via name_variants.csv rows with note "distinct".
# Source: identity/data/name_variants.csv header (Delton): "never pair different names that only sound close".
DISTINCT_NAMES: frozenset[frozenset[str]] = frozenset(
    frozenset(pair)
    for pair in (("achieng", "akinyi"), ("atieno", "achieng"), ("wanjiru", "wanjiku"), ("njeri", "njoki"))
)

VARIANTS_FILE = Path(__file__).resolve().parent / "data" / "name_variants.csv"

BAND_ORDER = {Band.DIFFERENT: 0, Band.REVIEW: 1, Band.LIKELY: 2}


# ---------------------------------------------------------------------------------------------
# Data shapes (frozen dataclasses — part of the contract)
# ---------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class PersonFields:
    """What the resolver compares. Build from a Patient, a registration form, a camp referral or a dict."""

    first_name: str = ""
    middle_name: str = ""
    last_name: str = ""
    date_of_birth: date | None = None
    dob_is_estimated: bool = False
    phone: str = ""  # any format; normalise_phone() is applied inside
    national_id: str | None = None
    sex: str = "U"

    @classmethod
    def from_patient(cls, patient) -> PersonFields:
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

    @classmethod
    def from_dict(cls, data: dict) -> PersonFields:
        """Accepts form-style dicts. `name` (one string) is split if first/last are absent.
        date_of_birth may be a date, "YYYY-MM-DD", "DD/MM/YYYY" or "YYYY" (year only = estimated)."""
        first, middle, last = data.get("first_name") or "", data.get("middle_name") or "", data.get("last_name") or ""
        if not (first or last) and data.get("name"):
            parts = str(data["name"]).split()
            first, last = parts[0], parts[-1] if len(parts) > 1 else ""
            middle = " ".join(parts[1:-1])
        dob, estimated = _parse_dob(data.get("date_of_birth"))
        return cls(
            first_name=str(first),
            middle_name=str(middle),
            last_name=str(last),
            date_of_birth=dob,
            dob_is_estimated=bool(data.get("dob_is_estimated")) or estimated,
            phone=str(data.get("phone") or ""),
            national_id=(str(data["national_id"]) if data.get("national_id") else None),
            sex=str(data.get("sex") or "U").upper()[:1] or "U",
        )


@dataclass(frozen=True)
class FieldScore:
    points: int  # contribution to the total (negative for a sex conflict)
    note: str  # plain words, e.g. "same phone", "name order swapped"
    max_points: int = 0  # what this field could have earned; 0 = unknown, left out of the score


@dataclass(frozen=True)
class MatchResult:
    score: int  # 0-100
    band: Band
    reasons: dict[str, FieldScore] = field(default_factory=dict)  # keys: name, dob, phone, national_id, sex
    caps: tuple[str, ...] = ()  # plain-words notes on caps/floors applied, e.g. "name only: needs review at most"

    def reasons_json(self) -> dict:
        """Shape stored in MatchCandidate.reasons."""
        data = {k: {"points": v.points, "max_points": v.max_points, "note": v.note} for k, v in self.reasons.items()}
        if self.caps:
            data["_caps"] = list(self.caps)
        return data

    @property
    def summary(self) -> str:
        """One line for a banner or table row: the agreeing evidence first, e.g. "same phone, same name"."""
        known = [r for r in self.reasons.values() if r.max_points]
        known.sort(key=lambda r: (-r.points, r.note))
        return ", ".join(r.note for r in known) or "too little information to compare"

    @property
    def band_label(self) -> str:
        return Band(self.band).label


# ---------------------------------------------------------------------------------------------
# Normalisers
# ---------------------------------------------------------------------------------------------
def normalise_phone(raw: str | None) -> str:
    """07xx / 01xx / 7xx / 1xx / +2547xx / 2547xx (spaces, dashes, brackets ok) → 2547xxxxxxxx or 2541xxxxxxxx.
    Returns "" (unknown) if it can't be read as a Kenyan mobile number."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if digits.startswith("254") and len(digits) == 12:
        local = digits[3:]
    elif digits.startswith("0") and len(digits) == 10:
        local = digits[1:]
    elif len(digits) == 9:
        local = digits
    else:
        return ""
    return "254" + local if local[0] in "71" else ""


def normalise_national_id(raw: str | None) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(raw or "")).upper()


def _strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def clean_name_tokens(raw: str | None) -> list[str]:
    """Lower-case, accents and punctuation removed, honorifics dropped. Spelling variants NOT mapped."""
    text = _strip_accents(str(raw or "")).lower()
    text = re.sub(r"[^a-z\s]", " ", text.replace("'", ""))
    return [t for t in text.split() if t not in HONORIFICS]


def normalise_name(raw: str | None) -> list[str]:
    """Lower-case tokens with punctuation removed and known spelling variants mapped to their canonical form."""
    variants, _ = _load_variants()
    return [variants.get(t, t) for t in clean_name_tokens(raw)]


@lru_cache(maxsize=1)
def _load_variants() -> tuple[dict[str, str], frozenset[frozenset[str]]]:
    """name_variants.csv → ({variant: canonical}, distinct pairs). Lines starting with # are ignored."""
    mapping: dict[str, str] = {}
    distinct = set(DISTINCT_NAMES)
    if VARIANTS_FILE.exists():
        with VARIANTS_FILE.open(encoding="utf-8") as fh:
            rows = csv.DictReader(line for line in fh if line.strip() and not line.lstrip().startswith("#"))
            for row in rows:
                canonical = "".join(clean_name_tokens(row.get("canonical")))
                variant = "".join(clean_name_tokens(row.get("variant")))
                if not canonical or not variant:
                    continue
                if (row.get("note") or "").strip().lower() == "distinct":
                    distinct.add(frozenset({canonical, variant}))
                else:
                    mapping[variant] = canonical
                    mapping.setdefault(canonical, canonical)
    # A distinct pair must never be merged through the variants map.
    for pair in distinct:
        x, y = sorted(pair) if len(pair) == 2 else (next(iter(pair)),) * 2
        if mapping.get(x, x) == mapping.get(y, y) and x != y:
            mapping.pop(x, None)
            mapping.pop(y, None)
    return mapping, frozenset(distinct)


def _parse_dob(value: Any) -> tuple[date | None, bool]:
    """→ (date, is_year_only). Unparseable = unknown."""
    if value is None or value == "":
        return None, False
    if isinstance(value, date):
        return value, False
    text = str(value).strip()
    if re.fullmatch(r"\d{4}", text):
        return date(int(text), 1, 1), True
    for pattern, order in ((r"(\d{4})-(\d{1,2})-(\d{1,2})", "ymd"), (r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", "dmy")):
        m = re.fullmatch(pattern, text)
        if m:
            parts = dict(zip(order, map(int, m.groups()), strict=True))
            try:
                return date(parts["y"], parts["m"], parts["d"]), False
            except ValueError:
                return None, False
    return None, False


def is_placeholder_dob(dob: date | None, estimated: bool = False) -> bool:
    """Estimated, 1 January of any year (the usual "don't know" entry), or 1900-era dates."""
    if dob is None:
        return False
    return estimated or (dob.month == 1 and dob.day == 1) or dob.year <= 1901


def as_fields(x: Any) -> PersonFields:
    if isinstance(x, PersonFields):
        return x
    if isinstance(x, dict):
        return PersonFields.from_dict(x)
    if hasattr(x, "gnh_id") and hasattr(x, "first_name"):
        return PersonFields.from_patient(x)
    raise TypeError(f"Can't score a {type(x).__name__}; pass a Patient, PersonFields or dict.")


# ---------------------------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------------------------
def _token_similarity(x: str, y: str) -> tuple[float, str]:
    """Similarity of two cleaned tokens → (0..1, kind) with kind in same|variant|initial|similar|distinct|different."""
    if x == y:
        return 1.0, "same"
    variants, distinct = _load_variants()
    if frozenset({x, y}) in distinct:
        return 0.0, "distinct"
    if len(x) == 1 or len(y) == 1:
        return (0.85, "initial") if x[0] == y[0] else (0.0, "different")
    if variants.get(x, x) == variants.get(y, y):
        return 0.95, "variant"
    sim = JaroWinkler.normalized_similarity(x, y)
    if jellyfish.metaphone(x) == jellyfish.metaphone(y):
        sim = min(0.94, sim + 0.05)  # sound-alike: small supporting nudge only
    return sim, ("similar" if sim >= ASSUMPTIONS["token_match"] else "different")


@dataclass(frozen=True)
class _NameParts:
    first: list[str]
    middle: list[str]
    last: list[str]

    @property
    def core(self) -> list[str]:
        """First + last name tokens that are not bare initials."""
        return [t for t in self.first + self.last if len(t) > 1]

    @property
    def all(self) -> list[str]:
        return self.first + self.middle + self.last


def _name_parts(p: PersonFields) -> _NameParts:
    first, middle, last = (
        clean_name_tokens(p.first_name),
        clean_name_tokens(p.middle_name),
        clean_name_tokens(p.last_name),
    )
    # "Mary W." typed as first name: move trailing initials to the middle.
    while len(first) > 1 and len(first[-1]) == 1:
        middle = [first.pop()] + middle
    return _NameParts(first, middle, last)


def _best(token: str, others: list[str]) -> tuple[float, str]:
    return max((_token_similarity(token, o) for o in others), default=(0.0, "different"))


def _directional(a: _NameParts, b: _NameParts, k: int) -> list[tuple[float, str]]:
    """Best match for each of a's core tokens among all of b's tokens, keeping a's best k."""
    floor = ASSUMPTIONS["token_partial_floor"]
    scored = sorted((_best(t, b.all) for t in a.core), key=lambda s: -s[0])
    return [(sim if sim >= floor else 0.0, kind) for sim, kind in scored[:k]]


def _compare_names(a: _NameParts, b: _NameParts) -> tuple[float, list[str]]:
    """→ (similarity 0..1, plain-words notes). Symmetric; middle names are optional."""
    if not a.core or not b.core:
        return 0.0, []
    k = min(len(a.core), len(b.core))
    ab, ba = _directional(a, b, k), _directional(b, a, k)
    sim = (sum(s for s, _ in ab) / k + sum(s for s, _ in ba) / k) / 2
    kinds = {kind for _, kind in ab + ba}
    notes: list[str] = []

    match = ASSUMPTIONS["token_match"]
    if a.first and b.first and a.last and b.last:
        straight = (
            _token_similarity(a.first[0], b.first[0])[0] >= match
            and _token_similarity(a.last[-1], b.last[-1])[0] >= match
        )
        swapped = (
            _token_similarity(a.first[0], b.last[-1])[0] >= match
            and _token_similarity(a.last[-1], b.first[0])[0] >= match
        )
        if swapped and not straight:
            notes.append("name order swapped")

    # Middle names: an initial that agrees is a small plus; two different full middle names a small minus.
    mid_a, mid_b = a.middle, b.middle
    if mid_a and mid_b:
        msim = max(_token_similarity(x, y)[0] for x in mid_a for y in mid_b)
        if msim >= match:
            if any(len(t) == 1 for t in mid_a + mid_b):
                notes.append("middle initial matches")
        elif all(len(t) > 1 for t in mid_a + mid_b):
            sim *= 0.9
            notes.append("different middle names")
    elif mid_a or mid_b:
        lone = mid_a or mid_b
        other = b if mid_a else a
        if any(len(t) == 1 and _best(t, other.all)[0] >= match for t in lone):
            notes.append("middle initial matches")

    _, distinct = _load_variants()
    clash = next((sorted((x, y)) for x in a.all for y in b.all if frozenset({x, y}) in distinct), None)
    if clash:
        notes.append(f"{clash[0].title()} and {clash[1].title()} are different names")
    if sim >= match:
        if "variant" in kinds:
            notes.insert(0, "name spelling variant")
        elif "similar" in kinds:
            notes.insert(0, "similar name spelling")
        elif kinds <= {"same", "initial"}:
            notes.insert(0, "same name")
        else:
            notes.insert(0, "names partly match")
    elif sim >= ASSUMPTIONS["name_min_similarity"]:
        notes.insert(0, "names partly match")
    else:
        notes.insert(0, "names differ")
    return round(sim, 4), notes


def name_similarity(a: Any, b: Any) -> float:
    """0..1 similarity of two names. Accepts full-name strings ("Mohamed Ahmed"), Patients, PersonFields or dicts.
    For the same-name banner: Mohammed Ahmed vs Mohamed Ahmed ≈ 0.97. Pure; no database."""
    pa = _name_parts(as_fields({"name": a}) if isinstance(a, str) else as_fields(a))
    pb = _name_parts(as_fields({"name": b}) if isinstance(b, str) else as_fields(b))
    return _compare_names(pa, pb)[0]


# ---------------------------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------------------------
def _thresholds() -> tuple[int, int]:
    from core.settings_store import get

    return int(get("resolver.band_likely")), int(get("resolver.band_review"))


def band_for(score: int, thresholds: tuple[int, int] | None = None) -> Band:
    likely, review = thresholds or _thresholds()
    if score >= likely:
        return Band.LIKELY
    if score >= review:
        return Band.REVIEW
    return Band.DIFFERENT


def _score_dob(a: PersonFields, b: PersonFields) -> tuple[FieldScore, bool]:
    """→ (score, exact real-date agreement)."""
    w = ASSUMPTIONS["weights"]["dob"]
    if a.date_of_birth is None or b.date_of_birth is None:
        return FieldScore(0, "date of birth missing on one record", 0), False
    da, db = a.date_of_birth, b.date_of_birth
    if is_placeholder_dob(da, a.dob_is_estimated) or is_placeholder_dob(db, b.dob_is_estimated):
        m = ASSUMPTIONS["dob_estimated_max"]
        if abs(da.year - db.year) <= ASSUMPTIONS["dob_estimated_year_tolerance"]:
            return FieldScore(m, "birth year close (estimated date)", m), False
        return FieldScore(0, "birth year differs (estimated date)", m), False
    if da == db:
        return FieldScore(w, "same date of birth", w), True
    if da.year == db.year and da.day == db.month and da.month == db.day:
        return FieldScore(
            round(w * ASSUMPTIONS["dob_transposed_share"]), "day and month swapped in date of birth", w
        ), False
    if da.year == db.year:
        return FieldScore(round(w * ASSUMPTIONS["dob_same_year_share"]), "same birth year, different day", w), False
    return FieldScore(0, "different date of birth", w), False


def _score_phone(a: PersonFields, b: PersonFields, shared_phones: frozenset[str]) -> tuple[FieldScore, bool]:
    """→ (score, strong agreement)."""
    w = ASSUMPTIONS["weights"]["phone"]
    pa, pb = normalise_phone(a.phone), normalise_phone(b.phone)
    if not pa or not pb:
        return FieldScore(0, "phone missing on one record", 0), False
    if pa == pb:
        if pa in shared_phones:
            m = ASSUMPTIONS["shared_phone_max"]
            return FieldScore(m, "same phone, but it is shared by several patients (family phone?)", m), False
        return FieldScore(w, "same phone", w), True
    return FieldScore(0, "different phone", w), False


def _score_national_id(a: PersonFields, b: PersonFields) -> tuple[FieldScore, str]:
    """→ (score, state) with state in unknown|same|conflict|typo."""
    w = ASSUMPTIONS["weights"]["national_id"]
    na, nb = normalise_national_id(a.national_id), normalise_national_id(b.national_id)
    if not na or not nb:
        return FieldScore(0, "national ID missing on one record", 0), "unknown"
    if na == nb:
        return FieldScore(w, "same national ID", w), "same"
    if Levenshtein.distance(na, nb) == 1:
        return FieldScore(round(w / 2), "national ID differs by one character", w), "typo"
    return FieldScore(0, "different national ID", w), "conflict"


def _score_sex(a: PersonFields, b: PersonFields) -> FieldScore:
    w = ASSUMPTIONS["weights"]["sex"]
    sa, sb = (a.sex or "U").upper(), (b.sex or "U").upper()
    if sa not in ("F", "M") or sb not in ("F", "M"):
        return FieldScore(0, "sex not recorded on one record", 0)
    if sa == sb:
        return FieldScore(w, "same sex", w)
    return FieldScore(-ASSUMPTIONS["sex_conflict_penalty"], "different sex recorded", w)


def score_pair(
    a: Any,
    b: Any,
    *,
    shared_phones: frozenset[str] = frozenset(),
    thresholds: tuple[int, int] | None = None,
) -> MatchResult:
    """Score two people 0-100 with plain-words reasons. Symmetric, deterministic, no DB writes.

    a, b: Patient, PersonFields or dict. shared_phones: numbers known to belong to several patients
    (find_candidates/generate_candidates pass this in). thresholds: (likely, review); read from Setting if omitted.
    """
    fa, fb = as_fields(a), as_fields(b)
    likely, review = thresholds or _thresholds()
    W = ASSUMPTIONS["weights"]
    reasons: dict[str, FieldScore] = {}
    caps: list[str] = []

    # Name
    na, nb = _name_parts(fa), _name_parts(fb)
    name_sim, name_notes = _compare_names(na, nb)
    reasons["dob"], dob_exact = _score_dob(fa, fb)
    reasons["phone"], phone_strong = _score_phone(fa, fb, shared_phones)
    reasons["national_id"], nid_state = _score_national_id(fa, fb)
    reasons["sex"] = _score_sex(fa, fb)

    if not na.core or not nb.core:
        name = FieldScore(0, "name missing on one record", 0)
    else:
        first_same = (
            bool(na.first and nb.first) and _token_similarity(na.first[0], nb.first[0])[0] >= ASSUMPTIONS["token_match"]
        )
        last_differs = bool(na.last and nb.last) and _token_similarity(na.last[-1], nb.last[-1])[0] < 0.7
        distinct_names = any("are different names" in n for n in name_notes)
        if (
            first_same
            and last_differs
            and not distinct_names
            and (dob_exact or phone_strong)
            and name_sim < ASSUMPTIONS["token_match"]
        ):
            pts = round(W["name"] * ASSUMPTIONS["married_name_share"])
            name = FieldScore(pts, "same first name, different surname (possible married-name change)", W["name"])
        else:
            pts = round(W["name"] * name_sim) if name_sim >= ASSUMPTIONS["name_min_similarity"] else 0
            name = FieldScore(pts, ", ".join(name_notes), W["name"])
    reasons = {"name": name, **reasons}

    earned = sum(r.points for r in reasons.values())
    available = sum(r.max_points for r in reasons.values())
    score = round(100 * max(earned, 0) / available) if available else 0

    # Evidence caps and floors (assumptions, documented in RESOLVER.md).
    if nid_state == "same":
        if name_sim >= ASSUMPTIONS["national_id_name_floor"] or "married" in name.note:
            if score < likely:
                caps.append("same national ID: raised to likely same person")
            score = max(score, likely)
        else:
            caps.append("same national ID but names are very different: needs review")
            score = min(max(score, review), likely - 1)
    elif nid_state == "conflict" and score >= likely:
        caps.append("different national IDs: needs review at most")
        score = likely - 1
    elif not (dob_exact or phone_strong or nid_state == "typo") and score >= likely:
        caps.append("not enough evidence beyond the name: needs review at most")
        score = likely - 1

    score = max(0, min(100, score))
    return MatchResult(score=score, band=band_for(score, (likely, review)), reasons=reasons, caps=tuple(caps))


# ---------------------------------------------------------------------------------------------
# Database helpers (read-only except generate_candidates)
# ---------------------------------------------------------------------------------------------
def shared_phone_numbers() -> frozenset[str]:
    """Phones attached to `shared_phone_min_records` or more patient records."""
    from django.db.models import Count

    from identity.models import Patient

    rows = (
        Patient.objects.exclude(phone="")
        .values("phone")
        .annotate(n=Count("id"))
        .filter(n__gte=ASSUMPTIONS["shared_phone_min_records"])
    )
    return frozenset(r["phone"] for r in rows)


def _prefilter(q: PersonFields):
    """Cheap DB lookups so we only score plausible records: phone, national ID, name prefixes, birth year."""
    from django.db.models import Q

    from identity.models import Patient

    cond = Q(pk__in=[])
    phone = normalise_phone(q.phone)
    if phone:
        cond |= Q(phone=phone)
    if q.national_id and normalise_national_id(q.national_id):
        cond |= Q(national_id__iexact=q.national_id.strip())
    for tok in set(clean_name_tokens(" ".join((q.first_name, q.middle_name, q.last_name)))):
        if len(tok) >= 3:
            cond |= Q(last_name__istartswith=tok[:3]) | Q(first_name__istartswith=tok[:3])
    if q.date_of_birth and not is_placeholder_dob(q.date_of_birth, q.dob_is_estimated):
        cond |= Q(date_of_birth=q.date_of_birth)
    return Patient.objects.filter(cond)


def find_candidates(
    query: Any,
    limit: int | None = 5,
    min_band: str = Band.REVIEW,
) -> list[tuple[Any, MatchResult]]:
    """Live duplicate check: existing Patients most likely to be `query`, best first.

    query: Patient, PersonFields or dict (unsaved registration input works). Returns [(patient, MatchResult), ...]
    at min_band or above. A Patient query never returns itself. Read-only.
    """
    q = as_fields(query)
    thresholds = _thresholds()
    shared = shared_phone_numbers()
    floor = BAND_ORDER[Band(min_band)]
    qs = _prefilter(q)
    if getattr(query, "pk", None):
        qs = qs.exclude(pk=query.pk)
    out = []
    for patient in qs:
        result = score_pair(q, patient, shared_phones=shared, thresholds=thresholds)
        if BAND_ORDER[result.band] >= floor:
            out.append((patient, result))
    out.sort(key=lambda pr: (-pr[1].score, pr[0].gnh_id))
    return out[:limit] if limit else out


def candidate_pairs(patients: list) -> set[tuple[int, int]]:
    """Blocking for whole-table runs: pairs (lower pk, higher pk) sharing a phone, national ID,
    3-letter name prefix (any name part, any order, variants mapped) or real birth date."""
    from collections import defaultdict

    blocks: dict[str, list[int]] = defaultdict(list)
    variants, _ = _load_variants()
    for p in patients:
        keys = set()
        if p.phone:
            keys.add("p:" + p.phone)
        if p.national_id:
            keys.add("n:" + normalise_national_id(p.national_id))
        for tok in clean_name_tokens(f"{p.first_name} {p.middle_name} {p.last_name}"):
            if len(tok) >= 3:
                keys.add("t:" + tok[:3])
                keys.add("t:" + variants.get(tok, tok)[:3])
        if p.date_of_birth and not is_placeholder_dob(p.date_of_birth, p.dob_is_estimated):
            keys.add(f"d:{p.date_of_birth.isoformat()}")
        for k in keys:
            blocks[k].append(p.pk)
    pairs: set[tuple[int, int]] = set()
    for ids in blocks.values():
        ids = sorted(set(ids))
        for i, x in enumerate(ids):
            for y in ids[i + 1 :]:
                pairs.add((x, y))
    return pairs


def score_all_pairs() -> list[tuple[Any, Any, MatchResult]]:
    """Score every blocked pair in the Patient table. Read-only. Used by generate_candidates and accuracy."""
    from identity.models import Patient

    patients = {p.pk: p for p in Patient.objects.all()}
    shared, thresholds = shared_phone_numbers(), _thresholds()
    out = []
    for x, y in sorted(candidate_pairs(list(patients.values()))):
        out.append(
            (
                patients[x],
                patients[y],
                score_pair(patients[x], patients[y], shared_phones=shared, thresholds=thresholds),
            )
        )
    return out


def generate_candidates(patient: Any = None) -> int:
    """Create/update MatchCandidate rows for pairs at 'needs review' or above. Idempotent.

    patient=None scans the whole table; otherwise only pairs involving `patient`. Pairs are stored with the lower
    pk as patient_a. Candidates that already have a staff decision keep their score as it was decided.
    Never edits or deletes Patient rows. Returns the number of candidate rows created or updated.
    """
    from django.db import transaction

    from identity.models import MatchCandidate

    if patient is not None:
        scored = [(patient, other, result) for other, result in find_candidates(patient, limit=None)]
    else:
        scored = [(a, b, r) for a, b, r in score_all_pairs() if r.band != Band.DIFFERENT]
    count = 0
    with transaction.atomic():
        for x, y, result in scored:
            a, b = (x, y) if x.pk < y.pk else (y, x)
            existing = MatchCandidate.objects.filter(patient_a=a, patient_b=b).first()
            if existing is None:
                MatchCandidate.objects.create(
                    patient_a=a, patient_b=b, score=result.score, band=result.band, reasons=result.reasons_json()
                )
                count += 1
            elif not existing.decisions.exists() and (existing.score, existing.band) != (result.score, result.band):
                existing.score, existing.band, existing.reasons = result.score, result.band, result.reasons_json()
                existing.save(update_fields=["score", "band", "reasons"])
                count += 1
    return count
