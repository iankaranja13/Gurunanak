"""Visit-note sorter — owner: Delton.

Sorts the clinician's short notes into template sections and marks what's missing.
Nothing is invented: every sentence in the output appears in the input.
"""

from dataclasses import dataclass, field

SECTIONS = ("complaint", "history", "examination", "plan")


@dataclass(frozen=True)
class SortedNote:
    sections: dict[str, str]  # stored in ClinicalNote.sections
    missing: list[str] = field(default_factory=list)  # section names with no content


def sort_into_sections(raw_text: str) -> SortedNote:
    raise NotImplementedError("Delton: implement template sorter")
