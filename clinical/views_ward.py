"""clinical views — owner: Mike. Ward board with same-name alert (problem 1)."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render

from clinical.models import Ward
from clinical.ward import build_board
from core.permissions import can_see_clinical, role_required
from core.roles import Role


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.DOCTOR, Role.LAB, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN)
def ward_board(request: HttpRequest) -> HttpResponse:
    """Patients by bed, look-alike name banners on both cards, safety score, staff on shift.

    Non-clinical roles get the same board without diagnoses: build_board() never loads them.
    """
    ward = None
    ward_id = request.GET.get("ward", "")
    if ward_id.isdigit():
        ward = get_object_or_404(Ward, pk=int(ward_id))
    board = build_board(ward, shows_clinical=can_see_clinical(request.user))
    template = "clinical/_ward_board.html" if request.headers.get("HX-Request") else "clinical/ward_board.html"
    return render(request, template, {"board": board})
