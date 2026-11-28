"""Patient safety engine for the ward board — owner: Mike.

Two pure, deterministic pieces (no AI, no database writes):

1. look_alike(a, b)  — are two patient names easy to confuse? Returns the rule that fired and why.
   Rules, strongest first:
     identical     same first and last name once spelling variants are mapped (Mohammed = Mohamed)
     sound_alike   first and last names each sound the same (metaphone) or are near-identical spellings
     similar       whole-name similarity at or above `ward.similar_name_threshold` (rapidfuzz)
   Spelling variants come from identity/data/name_variants.csv (a data file, not code).
   Achieng and Akinyi are different names and stay different.

2. safety_score(factors) — adds up points for each risk factor and puts the total in a band:
     Green  "Low risk"              total <  ward.score_amber
     Amber  "Review recommended"    ward.score_amber <= total < ward.score_red
     Red    "Immediate attention"   total >= ward.score_red
   Every point on screen comes with the reason that produced it.

Tunable numbers are read through core.settings_store (rule 9). Until Nelson adds the ward.* keys to
DEFAULTS, a Setting row still overrides them and WARD_DEFAULTS below is the fallback.
"""

import csv
import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path

import jellyfish
from rapidfuzz import fuzz

VARIANTS_FILE = Path(__file__).resolve().parent.parent / "identity" / "data" / "name_variants.csv"

WARD_DEFAULTS: dict[str, int] = {
    "ward.similar_name_threshold": 85,  # rapidfuzz token_sort_ratio, 0-100
    "ward.points_same_ward_lookalike": 60,
    "ward.points_other_ward_lookalike": 25,
    "ward.points_pending_review": 20,
    "ward.points_unsure_decision": 25,
    "ward.points_estimated_dob": 10,
    "ward.score_amber": 20,
    "ward.score_red": 60,
}


def setting(key: str) -> int:
    """Read a ward rule. Setting row → core DEFAULTS → WARD_DEFAULTS."""
    from core.settings_store import get

    try:
        return int(get(key))
    except KeyError:
        return WARD_DEFAULTS[key]


# ---------------------------------------------------------------- names


@lru_cache(maxsize=1)
def _variants() -> dict[str, str]:
    """variant → canonical, from the editable CSV. Missing file = no variants."""
    mapping: dict[str, str] = {}
    try:
        with VARIANTS_FILE.open(encoding="utf-8") as handle:
            rows = (line for line in handle if line.strip() and not line.lstrip().startswith("#"))
            for row in csv.DictReader(rows):
                canonical = _clean(row.get("canonical") or "")
                variant = _clean(row.get("variant") or "")
                if canonical and variant:
                    mapping[variant] = canonical
                    mapping.setdefault(canonical, canonical)
    except FileNotFoundError:
        pass
    return mapping


def _clean(token: str) -> str:
    text = unicodedata.normalize("NFKD", token).encode("ascii", "ignore").decode("ascii").casefold()
    return re.sub(r"[^a-z]", "", text)


def name_tokens(*parts: str) -> list[str]:
    """Lower-case tokens with punctuation removed and spelling variants mapped to one form."""
    tokens: list[str] = []
    for part in parts:
        for raw in (part or "").split():
            token = _clean(raw)
            if token:
                tokens.append(_variants().get(token, token))
    return tokens


class LookAlikeRule(StrEnum):
    IDENTICAL = "identical"
    SOUND_ALIKE = "sound_alike"
    SIMILAR = "similar"


@dataclass(frozen=True)
class NameParts:
    first: str
    middle: str
    last: str

    @property
    def display(self) -> str:
        return " ".join(p for p in (self.first, self.middle, self.last) if p)


@dataclass(frozen=True)
class LookAlike:
    rule: LookAlikeRule
    similarity: int  # 0-100, rapidfuzz on the mapped names
    reason: str  # plain English, shown on the banner


def _token_match(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    # Metaphone alone is too loose for short names (John/Jane are both "JN"), so a sound-alike
    # also needs similar spelling. Achieng/Akinyi fail both tests and stay different.
    closeness = jellyfish.jaro_winkler_similarity(a, b)
    if jellyfish.metaphone(a) == jellyfish.metaphone(b) and closeness >= 0.80:
        return True
    return closeness >= 0.94


def look_alike(a: NameParts, b: NameParts, threshold: int | None = None) -> LookAlike | None:
    """Decide whether two names are easy to confuse on a ward. None means 'not a look-alike'."""
    a_first, a_last = name_tokens(a.first), name_tokens(a.last)
    b_first, b_last = name_tokens(b.first), name_tokens(b.last)
    a_all = " ".join(name_tokens(a.first, a.middle, a.last))
    b_all = " ".join(name_tokens(b.first, b.middle, b.last))
    if not a_all or not b_all:
        return None
    # Similarity is reported on the names as written, so "Mohammed" vs "Mohamed" reads 96%, not 100%.
    a_raw = " ".join(_clean(t) for t in a.display.split())
    b_raw = " ".join(_clean(t) for t in b.display.split())
    written = round(fuzz.token_sort_ratio(a_raw, b_raw))
    similarity = max(written, round(fuzz.token_sort_ratio(a_all, b_all)))
    threshold = setting("ward.similar_name_threshold") if threshold is None else threshold

    # Names entered in a different order (Ahmed Mohammed / Mohammed Ahmed) are compared both ways.
    a_core = sorted(a_first + a_last)
    b_core = sorted(b_first + b_last)
    if a_core and a_core == b_core:
        same_order = name_tokens(a.first, a.last) == name_tokens(b.first, b.last)
        if a.display.casefold() == b.display.casefold():
            reason = "Identical names"
        elif same_order:
            reason = "Same name, different spelling"
        else:
            reason = "Same names in a different order"
        return LookAlike(LookAlikeRule.IDENTICAL, written, reason)

    def pair_sounds_alike(firsts: tuple[list[str], list[str]], lasts: tuple[list[str], list[str]]) -> bool:
        return bool(firsts[0] and firsts[1] and lasts[0] and lasts[1]) and (
            _token_match(" ".join(firsts[0]), " ".join(firsts[1]))
            and _token_match(" ".join(lasts[0]), " ".join(lasts[1]))
        )

    if pair_sounds_alike((a_first, b_first), (a_last, b_last)) or pair_sounds_alike(
        (a_first, b_last), (a_last, b_first)
    ):
        return LookAlike(LookAlikeRule.SOUND_ALIKE, similarity, "Names sound alike")

    if similarity >= threshold:
        return LookAlike(LookAlikeRule.SIMILAR, similarity, f"Names {similarity}% similar")
    return None


# ---------------------------------------------------------------- score


class SafetyLevel(StrEnum):
    GREEN = "green"
    AMBER = "amber"
    RED = "red"

    @property
    def label(self) -> str:
        return {"green": "Low risk", "amber": "Review recommended", "red": "Immediate attention"}[self.value]


@dataclass(frozen=True)
class SafetyFactor:
    key: str  # same_ward_lookalike | other_ward_lookalike | pending_review | unsure_decision | estimated_dob
    label: str  # "Similar name on this ward"
    detail: str  # "Mohamed Ahmed, bed B-07 — same name with a spelling difference"
    points: int


@dataclass(frozen=True)
class SafetyScore:
    total: int
    level: SafetyLevel
    factors: tuple[SafetyFactor, ...]
    amber_at: int
    red_at: int

    @property
    def label(self) -> str:
        return self.level.label

    @property
    def explanation(self) -> str:
        if not self.factors:
            return "No identity risks found for this patient."
        return "; ".join(f"{f.label} (+{f.points})" for f in self.factors)


def safety_score(factors: list[SafetyFactor] | tuple[SafetyFactor, ...]) -> SafetyScore:
    total = sum(f.points for f in factors)
    amber_at, red_at = setting("ward.score_amber"), setting("ward.score_red")
    if total >= red_at:
        level = SafetyLevel.RED
    elif total >= amber_at:
        level = SafetyLevel.AMBER
    else:
        level = SafetyLevel.GREEN
    ordered = tuple(sorted(factors, key=lambda f: -f.points))
    return SafetyScore(total=total, level=level, factors=ordered, amber_at=amber_at, red_at=red_at)
