"""Visit-note sorter — owner: Delton.

Sorts the clinician's short notes into template sections and marks what's missing.
Nothing is invented: every line in the output is a piece of the input, unchanged. The only
thing removed is an explicit heading the clinician typed ("O/E:", "Plan -"), because the
section itself now carries that heading.

How a piece of text is placed, in order:
1. An explicit heading at its start ("C/O:", "Hx:", "O/E:", "Plan:") — and later pieces follow it.
2. Clinical shorthand and keywords (BP, temp, "start", "review in", "known diabetic", ...).
3. No signal: it stays with the section before it (the clinician is still on that topic),
   or goes to complaint if it is the very first thing typed.
"""

import re
from dataclasses import dataclass, field

SECTIONS = ("complaint", "history", "examination", "plan")

SECTION_LABELS = {
    "complaint": "Presenting complaint",
    "history": "History",
    "examination": "Examination",
    "plan": "Plan",
}

# Headings a clinician types to open a section. Matched at the start of a piece, followed by ":" or " - ".
_HEADINGS: dict[str, tuple[str, ...]] = {
    "complaint": ("c/o", "cc", "pc", "complaint", "complaints", "chief complaint", "presenting complaint"),
    "history": (
        "hx",
        "h/o",
        "hpi",
        "pmh",
        "history",
        "past history",
        "medical history",
        "history of presenting illness",
    ),
    "examination": ("o/e", "oe", "exam", "examination", "on examination", "findings", "vitals", "signs"),
    "plan": ("plan", "p", "rx", "mx", "tx", "management", "treatment", "impression and plan"),
}

# Keyword signals for pieces with no heading. Each entry is a regex matched against the lower-cased piece.
_SIGNALS: dict[str, tuple[str, ...]] = {
    "complaint": (
        r"\bc/o\b",
        r"\bcomplain",
        r"\bpresents? with\b",
        r"\bpresented with\b",
        r"\bbrought (in )?(by|with)\b",
        r"\bcame (in )?with\b",
        r"\bpain\b",
        r"\bfever\b",
        r"\bcough",
        r"\bvomit",
        r"\bdiarrh",
        r"\bheadache",
    ),
    "history": (
        r"\bh/o\b",
        r"\bhx\b",
        r"\bhistory\b",
        r"\bknown\b",
        r"\bprevious(ly)?\b",
        r"\bpmh\b",
        r"\ballerg",
        r"\bnkda\b",
        r"\bon (treatment|meds|medication)\b",
        r"\bdiabetic\b",
        r"\bhypertensive\b",
        r"\bsmok",
        r"\balcohol\b",
        r"\bdenies\b",
        r"\bno (similar|prior)\b",
        r"\bago\b",
        r"\bsince\b",
        r"\bstarted\b",
        r"\bsurgery\b",
        r"\bimmunis|\bimmuniz",
    ),
    "examination": (
        r"\bo/e\b",
        r"\bon exam",
        r"\bbp\b",
        r"\bpr\b",
        r"\bpulse\b",
        r"\bhr\b",
        r"\brr\b",
        r"\bspo2\b",
        r"\bsats?\b",
        r"\btemp\b",
        r"\bt\s?\d",
        r"\d\s?°?c\b",
        r"\bmmhg\b",
        r"\bbpm\b",
        r"\bgcs\b",
        r"\bchest\b",
        r"\babdomen\b",
        r"\bsoft\b",
        r"\btender",
        r"\bclear\b",
        r"\bpallor\b",
        r"\bjaundice\b",
        r"\bcyanos",
        r"\boedema\b",
        r"\bedema\b",
        r"\bdehydrat",
        r"\bafebrile\b",
        r"\bfebrile\b",
        r"\balert\b",
        r"\bauscult",
        r"\bpalpat",
        r"\bcrepitations?\b",
        r"\bcreps\b",
        r"\bwheez",
        r"\bheart sounds\b",
        r"\bhs\b",
        r"\bweight\b",
        r"\bwt\b",
        r"\brbs\s*[:=]?\s*\d",  # a sugar reading is a finding; "RBS" alone is an order
        r"\bfh\b",
        r"\bfhr\b",
        r"\brecession\b",
        r"\bwound\b",
    ),
    "plan": (
        r"\bplan\b",
        r"\bstart\b",
        r"\bcontinue\b",
        r"\bstop\b",
        r"\bgive\b",
        r"\bprescribe",
        r"\brx\b",
        r"\breview\b",
        r"\bf/u\b",
        r"\bfollow[- ]?up\b",
        r"\badmit\b",
        r"\brefer",
        r"\bdischarge\b",
        r"\border\b",
        r"\brequest\b",
        r"\bsend\b",
        r"\bcheck\b",
        r"\brepeat\b",
        r"\badvi[cs]e",
        r"\bmg\b",
        r"\bod\b",
        r"\bbd\b",
        r"\btds\b",
        r"\bqid\b",
        r"\bprn\b",
        r"\bstat\b",
        r"\biv\b",
        r"\bpo\b",
        r"\bfbc\b",
        r"\bcbc\b",
        r"\bu/?e\b",
        r"\buecs?\b",
        r"\bbs for mps\b",
        r"\bmrdt\b",
        r"\bx-?ray\b",
        r"\bcxr\b",
        r"\bhba1c\b",
        r"\bultrasound\b",
        r"\bscan\b",
    ),
}

_HEADING_RE = re.compile(
    r"^\s*(?P<label>"
    + "|".join(sorted((re.escape(h) for hs in _HEADINGS.values() for h in hs), key=len, reverse=True))
    + r")(\s*:\s*|\s+[-–]\s+)",  # "O/E:" or "Plan - ..."; never "Co-amoxiclav"
    re.IGNORECASE,
)
_HEADING_LOOKUP = {h: section for section, hs in _HEADINGS.items() for h in hs}

# Within a line, split on ". " / "; " when another piece follows.
# Decimals (38.5) and ratios (120/80) are never split because they have no space after the mark.
_SPLIT_RE = re.compile(r"(?<=[.;])\s+(?=\S)")


@dataclass(frozen=True)
class SortedNote:
    sections: dict[str, str]  # stored in ClinicalNote.sections
    missing: list[str] = field(default_factory=list)  # section names with no content


def _pieces(line: str) -> list[str]:
    return [p.strip() for p in _SPLIT_RE.split(line) if p and p.strip()]


def _strip_heading(piece: str) -> tuple[str | None, str]:
    """Return (section, text without the heading) if the piece opens with a heading."""
    match = _HEADING_RE.match(piece)
    if not match:
        return None, piece
    return _HEADING_LOOKUP[match.group("label").lower()], piece[match.end() :].strip()


def _signal_scores(piece: str) -> dict[str, int]:
    low = piece.lower()
    return {s: sum(1 for pattern in _SIGNALS[s] if re.search(pattern, low)) for s in SECTIONS}


def classify(piece: str, current: str | None, filled: set[str]) -> str:
    """Pick a section for one heading-less piece. Pure; exposed for tests."""
    scores = _signal_scores(piece)
    best = max(scores.values())
    if best == 0:
        return current or "complaint"
    tied = [s for s in SECTIONS if scores[s] == best]
    if current in tied:
        return current
    # A symptom word in the first thing typed is the complaint, even if it also reads like history.
    if "complaint" in tied and "complaint" not in filled:
        return "complaint"
    return tied[0]


def sort_into_sections(raw_text: str) -> SortedNote:
    """Sort short notes into complaint / history / examination / plan. Nothing is added or reworded."""
    buckets: dict[str, list[str]] = {s: [] for s in SECTIONS}
    current: str | None = None
    # A heading the clinician typed wins over keywords: "Plan: HbA1c. Diabetic education." is all plan.
    # It holds to the end of its line; a heading alone on a line ("Plan:") holds until a blank line.
    held_from_bare_heading: str | None = None
    for line in (raw_text or "").splitlines():
        if not line.strip():
            held_from_bare_heading = None
            continue
        held = held_from_bare_heading
        pieces = _pieces(line)
        for index, piece in enumerate(pieces):
            heading, text = _strip_heading(piece)
            if heading is not None:
                current = held = heading
                bare_line = index == 0 and not text and len(pieces) == 1
                held_from_bare_heading = heading if bare_line else None
                if text:
                    buckets[heading].append(text)
                continue
            current = held or classify(piece, current, {s for s in SECTIONS if buckets[s]})
            buckets[current].append(piece)
    sections = {s: "\n".join(buckets[s]) for s in SECTIONS}
    return SortedNote(sections=sections, missing=[s for s in SECTIONS if not sections[s]])


def missing_sections(sections: dict[str, str]) -> list[str]:
    """Section names that are empty after the clinician's edits."""
    return [s for s in SECTIONS if not (sections.get(s) or "").strip()]
