"""Booking keyword matcher — owner: Nelson.

"kliniki ya watoto" → Paediatrics. Keywords live on Clinic.keywords_en / keywords_sw.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ClinicMatch:
    clinic_id: int
    clinic_name: str
    matched_keyword: str
    language: str  # "en" | "sw"


def match_clinic(text: str) -> ClinicMatch | None:
    raise NotImplementedError("Nelson: implement keyword match")
