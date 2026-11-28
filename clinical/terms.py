"""Term matcher — owner: Mike.

CBC, FBC and Full Haemogram all show as 'Full Blood Count', with the original name in small text.
Aliases live in the ServiceAlias table (seeded by Delton, editable in /office/), not in code:
adding a new alias is a data change only.

Lookup order for a typed name (after normalising case, spaces and punctuation):
  1. ServiceAlias in the requested language
  2. ServiceAlias in English (fallback for other languages)
  3. ServiceCatalogue.code            ("FBC" typed as a code)
  4. ServiceCatalogue.standard_name   ("full blood count" typed in full)
Unmatched names come back unchanged with code=None. Nothing is guessed.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field

from clinical.models import ServiceAlias, ServiceCatalogue


@dataclass(frozen=True)
class StandardTerm:
    standard_name: str  # "Full Blood Count"
    original: str  # "FBC" — shown in small text
    code: str | None  # ServiceCatalogue.code, None if unmatched

    @property
    def is_matched(self) -> bool:
        return self.code is not None

    @property
    def show_original(self) -> bool:
        """Show the original underneath only when it adds information."""
        return bool(self.original) and normalise_term(self.original) != normalise_term(self.standard_name)


def normalise_term(raw: str) -> str:
    """'  F.B.C ' → 'fbc', 'Full  Haemogram' → 'full haemogram'. Accents and punctuation dropped."""
    text = unicodedata.normalize("NFKD", raw or "").encode("ascii", "ignore").decode("ascii")
    text = text.casefold()
    # Dots inside abbreviations join the letters (F.B.C → fbc); other punctuation becomes a space.
    text = re.sub(r"(?<=\w)\.(?=\w)", "", text)
    text = re.sub(r"[^\w]+", " ", text)
    return " ".join(text.split())


@dataclass
class TermIndex:
    """In-memory view of the alias tables. Build once per request with TermIndex.load()."""

    by_alias: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)  # (key, lang) → (code, name)
    by_code: dict[str, tuple[str, str]] = field(default_factory=dict)
    by_name: dict[str, tuple[str, str]] = field(default_factory=dict)

    @classmethod
    def load(cls) -> "TermIndex":
        index = cls()
        for service in ServiceCatalogue.objects.all():
            entry = (service.code, service.standard_name)
            index.by_code[normalise_term(service.code)] = entry
            index.by_name[normalise_term(service.standard_name)] = entry
        for alias in ServiceAlias.objects.select_related("service"):
            key = (normalise_term(alias.alias), (alias.language or "en").lower())
            index.by_alias[key] = (alias.service.code, alias.service.standard_name)
        return index

    def lookup(self, original: str, language: str = "en") -> StandardTerm:
        key = normalise_term(original)
        language = (language or "en").lower()
        hit = (
            self.by_alias.get((key, language))
            or self.by_alias.get((key, "en"))
            or self.by_code.get(key)
            or self.by_name.get(key)
        )
        if hit is None:
            return StandardTerm(standard_name=original, original=original, code=None)
        code, name = hit
        return StandardTerm(standard_name=name, original=original, code=code)


def standard_name(original: str, language: str = "en", index: TermIndex | None = None) -> StandardTerm:
    """Map a test name as typed to its standard form. Unmatched names come back unchanged.

    Pass a prebuilt `index` when mapping many names (one query instead of one per name).
    """
    return (index or TermIndex.load()).lookup(original, language)


def term_for_order(order) -> StandardTerm:
    """Display term for a LabOrder.

    The order's own service FK is the source of truth; original_name is what the clinician typed.
    The source record is never rewritten.
    """
    return StandardTerm(
        standard_name=order.service.standard_name, original=order.original_name, code=order.service.code
    )


@dataclass(frozen=True)
class TermGroup:
    """All orders of one standard test, e.g. Full Blood Count ordered as CBC and FBC."""

    code: str | None
    standard_name: str
    originals: tuple[str, ...]  # distinct names as typed, in first-seen order
    count: int


def group_terms(terms: Iterable[StandardTerm]) -> list[TermGroup]:
    """Group display terms so CBC and FBC show as one test. Unmatched names group by their own text."""
    groups: dict[str, dict] = {}
    for term in terms:
        key = term.code or f"unmatched:{normalise_term(term.original)}"
        group = groups.setdefault(key, {"code": term.code, "name": term.standard_name, "originals": [], "count": 0})
        group["count"] += 1
        if term.original and term.original not in group["originals"]:
            group["originals"].append(term.original)
    return sorted(
        (TermGroup(g["code"], g["name"], tuple(g["originals"]), g["count"]) for g in groups.values()),
        key=lambda g: (-g.count, g.standard_name.casefold()),
    )
