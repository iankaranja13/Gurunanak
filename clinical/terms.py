"""Term matcher — owner: Mike.

CBC, FBC and Full Haemogram all show as 'Full Blood Count', with the original name in small text.
Aliases live in the ServiceAlias table (seeded by Delton), not in code.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class StandardTerm:
    standard_name: str  # "Full Blood Count"
    original: str  # "FBC" — shown in small text
    code: str | None  # ServiceCatalogue.code, None if unmatched


def standard_name(original: str, language: str = "en") -> StandardTerm:
    """Map a test name as typed to its standard form. Unmatched names come back unchanged."""
    raise NotImplementedError("Mike: implement alias lookup")
