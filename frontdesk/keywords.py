"""Booking keyword matcher — owner: Nelson.

"kliniki ya watoto" → Paediatrics. Keywords live on Clinic.keywords_en / keywords_sw.
Plain word matching, no LLM. The longest matching keyword wins, so "kliniki ya watoto"
beats a bare "kliniki". Staff can always change the suggestion.
"""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class ClinicMatch:
    clinic_id: int
    clinic_name: str
    matched_keyword: str
    language: str  # "en" | "sw"


def normalise(text: str) -> str:
    """Lower-case, strip accents and punctuation, collapse spaces."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9 ]+", " ", text.lower())
    return " ".join(text.split())


def _contains(haystack: str, keyword: str) -> bool:
    return bool(keyword) and re.search(rf"\b{re.escape(keyword)}\b", haystack) is not None


def match_clinic(text: str, clinics=None) -> ClinicMatch | None:
    """Best clinic for free text. `clinics` defaults to every Clinic in the database."""
    if clinics is None:
        from frontdesk.models import Clinic

        clinics = Clinic.objects.all()

    haystack = normalise(text)
    best: ClinicMatch | None = None
    for clinic in clinics:
        for language, keywords in (("sw", clinic.keywords_sw), ("en", clinic.keywords_en)):
            for raw in keywords or []:
                keyword = normalise(raw)
                if _contains(haystack, keyword) and (best is None or len(keyword) > len(best.matched_keyword)):
                    best = ClinicMatch(clinic.pk, clinic.name, keyword, language)
    return best
