"""identity registration views — owner: Ian.

Problem 1: registration with live duplicate check.
- Reception NEVER sees diagnoses, results, or clinical notes here.
- Flag, never merge: if reception creates a new record despite a possible match,
  we create a MatchCandidate so supervisors/clinicians can review it later.
- Every registration choice (create new or use existing) writes an audit log entry.
"""

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from core.audit import log
from core.permissions import role_required
from core.roles import Role
from identity.forms import PatientRegistrationForm, has_query_input, person_fields_from_query, recent_registrations
from identity.models import Band, MatchCandidate, Patient
from identity.resolver import MatchResult, PersonFields, search_live_matches
from identity.services import create_patient


def _format_matches(raw_matches: list[tuple[Patient, MatchResult]]) -> list[dict]:
    """Shape match rows for templates (strictly non-clinical demographic fields only)."""
    rows: list[dict] = []
    for patient, result in raw_matches:
        reason_items = [
            {"field": field_name.replace("_", " ").title(), "points": fs.points, "note": fs.note}
            for field_name, fs in result.reasons.items()
            if fs.points != 0
        ]
        if result.band == Band.LIKELY:
            band_label = Band.LIKELY.label
        elif result.band == Band.REVIEW:
            band_label = Band.REVIEW.label
        else:
            band_label = "Partial match"
        rows.append(
            {
                "patient": patient,
                "score": result.score,
                "band": result.band,
                "band_label": band_label,
                "reasons": reason_items,
            }
        )
    return rows


def _flag_candidates_for_review(new_patient: Patient, matches: list[tuple[Patient, MatchResult]]) -> list[str]:
    """Record LIKELY/REVIEW matches as MatchCandidate pairs so the review queue can verify them."""
    flagged_ids: list[str] = []
    for existing, result in matches:
        if result.band == Band.DIFFERENT or existing.pk == new_patient.pk:
            continue
        patient_a, patient_b = (existing, new_patient) if existing.pk < new_patient.pk else (new_patient, existing)
        MatchCandidate.objects.get_or_create(
            patient_a=patient_a,
            patient_b=patient_b,
            defaults={
                "score": result.score,
                "band": result.band,
                "reasons": result.reasons_json(),
            },
        )
        flagged_ids.append(existing.gnh_id)
    return flagged_ids


@role_required(Role.RECEPTIONIST, Role.ADMIN)
def register(request: HttpRequest) -> HttpResponse:
    """Register a patient with live duplicate detection and explicit confirmation on matches."""
    needs_confirmation = False
    matches: list[dict] = []
    query_active = False

    if request.method == "POST":
        form = PatientRegistrationForm(request.POST)
        if form.is_valid():
            query_fields: PersonFields = form.to_person_fields()
            raw_matches = search_live_matches(query_fields, limit=6)
            strong_matches = [(p, r) for p, r in raw_matches if r.band in (Band.LIKELY, Band.REVIEW)]
            confirmed_new = request.POST.get("confirm_new") == "1"

            if strong_matches and not confirmed_new:
                needs_confirmation = True
                matches = _format_matches(raw_matches)
                query_active = True
            else:
                patient = create_patient(created_by=request.user, **form.to_patient_kwargs())
                flagged_ids = _flag_candidates_for_review(patient, strong_matches)
                log(
                    request.user,
                    "identity.register.created",
                    obj=patient,
                    gnh_id=patient.gnh_id,
                    overrode_matches=bool(strong_matches),
                    flagged_for_review=flagged_ids,
                )
                msg = f"Registered {patient.full_name} — Patient ID {patient.gnh_id}."
                if flagged_ids:
                    msg += " Possible match flagged for the review queue, please verify."
                request.session["last_registered_gnh_id"] = patient.gnh_id
                messages.success(request, msg)
                return redirect("identity:register")
        else:
            query_fields = person_fields_from_query(request.POST)
            query_active = has_query_input(query_fields)
            if query_active:
                matches = _format_matches(search_live_matches(query_fields, limit=6))
    else:
        form = PatientRegistrationForm()

    last_gnh_id = request.session.pop("last_registered_gnh_id", None) if request.method == "GET" else None
    last_patient = Patient.objects.filter(gnh_id=last_gnh_id).first() if last_gnh_id else None

    return render(
        request,
        "identity/register.html",
        {
            "form": form,
            "matches": matches,
            "query_active": query_active,
            "needs_confirmation": needs_confirmation,
            "recent_patients": recent_registrations(limit=5),
            "last_patient": last_patient,
        },
    )


@require_GET
@role_required(Role.RECEPTIONIST, Role.ADMIN)
def register_matches(request: HttpRequest) -> HttpResponse:
    """HTMX fragment: live duplicate check as reception types."""
    query_fields = person_fields_from_query(request.GET)
    query_active = has_query_input(query_fields)
    matches = _format_matches(search_live_matches(query_fields, limit=6)) if query_active else []
    return render(
        request,
        "identity/_register_matches.html",
        {
            "matches": matches,
            "query_active": query_active,
            "needs_confirmation": False,
        },
    )


@require_POST
@role_required(Role.RECEPTIONIST, Role.ADMIN)
def register_use_existing(request: HttpRequest, pk: int) -> HttpResponse:
    """Reception chose an existing patient record instead of creating a duplicate."""
    patient = get_object_or_404(Patient, pk=pk)
    score = request.POST.get("score", "")
    band = request.POST.get("band", "")
    log(
        request.user,
        "identity.register.used_existing",
        obj=patient,
        gnh_id=patient.gnh_id,
        score=int(score) if score.isdigit() else None,
        band=band,
    )
    request.session["last_registered_gnh_id"] = patient.gnh_id
    messages.success(
        request,
        f"Using existing record: {patient.full_name} ({patient.gnh_id}). No duplicate created.",
    )
    return redirect("identity:register")
