"""clinical views are split by owner to avoid merge conflicts. Add your views to your own module."""

from clinical.views_chart import chart_detail, chart_search, chart_source  # Mike
from clinical.views_lab import lab_advance, lab_order_detail, lab_status  # Nelson
from clinical.views_notes import note_edit, note_preview, note_start, visit_notes  # Delton
from clinical.views_ward import ward_board  # Mike

__all__ = [
    "ward_board",
    "chart_search",
    "chart_detail",
    "chart_source",
    "lab_status",
    "lab_order_detail",
    "lab_advance",
    "visit_notes",
    "note_start",
    "note_preview",
    "note_edit",
]
