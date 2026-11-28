"""Registration with live duplicate check — owner: Ian.

Flag, never merge: we only ever create a new record or point reception at an existing one.
The server re-runs the duplicate check on every POST; the HTMX partial is advisory only.
"""

from django.contrib import messages
from django.db import IntegrityError, OperationalError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET

from core.audit import log
from core.permissions import role_required
from core.roles import Role
from identity.forms import RegistrationForm
from identity.models import Band, Patient
from identity.resolver import PersonFields, find_candidates, generate_candidates
from identity.services import create_patient

REGISTER_ROLES = (Role.RECEPTIONIST, Role.ADMIN)  # PRD §3.2: reception registers; admin scoped
CREATE_ATTEMPTS = 3


def _query_from(data) -> PersonFields | None:
    """Build a resolver query from raw (possibly half-typed) input. None if there's too little to search on."""
    q = PersonFields.from_dict(
        {
            k: (data.get(k) or "").strip()
            for k in ("first_name", "middle_name", "last_name", "date_of_birth", "phone", "national_id", "sex")
        }
        | {"dob_is_estimated": bool(data.get("dob_is_estimated"))}
    )
    name_chars = len((q.first_name + q.last_name).replace(" ", ""))
    if name_chars < 3 and not q.phone and not q.national_id:
        return None
    return q


def _rows(candidates) -> list[dict]:
    """Reception-safe view of each match: ID, name, birth year, sex, masked phone, score, band, reasons. No clinical data."""
    rows = []
    for patient, result in candidates:
        rows.append(
            {
                "pk": patient.pk,
                "gnh_id": patient.gnh_id,
                "name": patient.full_name,
                "birth_year": patient.date_of_birth.year if patient.date_of_birth else None,
                "dob_estimated": patient.dob_is_estimated,
                "sex": patient.get_sex_display(),
                "phone_tail": f"…{patient.phone[-3:]}" if patient.phone else "",
                "score": result.score,
                "band": str(result.band),
                "band_label": result.band_label,
                "summary": result.summary,
                "caps": result.caps,
            }
        )
    return rows


def _audit_candidates(candidates) -> list[dict]:
    return [{"gnh_id": p.gnh_id, "score": r.score, "band": str(r.band)} for p, r in candidates]


@role_required(*REGISTER_ROLES)
def register(request: HttpRequest) -> HttpResponse:
    if request.method != "POST":
        return render(request, "identity/register.html", {"form": RegistrationForm(), "rows": []})

    if request.POST.get("open_existing"):  # the button's value is the existing patient's pk
        pk = request.POST["open_existing"]
        if not pk.isdigit():
            raise Http404("No such patient")
        patient = get_object_or_404(Patient, pk=pk)
        query = _query_from(request.POST)
        candidates = find_candidates(query, limit=5) if query else []
        match = next((r for p, r in candidates if p.pk == patient.pk), None)
        log(
            request.user,
            "registration.opened_existing",
            obj=patient,
            gnh_id=patient.gnh_id,
            score=match.score if match else None,
            band=str(match.band) if match else None,
            candidates=_audit_candidates(candidates),
        )
        messages.success(
            request,
            f"Using existing record {patient.gnh_id} ({patient.full_name}). Please verify details with the patient.",
        )
        return redirect("identity:register")

    form = RegistrationForm(request.POST)
    if not form.is_valid():
        return render(request, "identity/register.html", {"form": form, "rows": []}, status=400)

    # Never trust the client: re-run the check on what is actually being saved.
    candidates = find_candidates(form.patient_fields(), limit=5)
    likely = [(p, r) for p, r in candidates if r.band == Band.LIKELY]
    if likely and not (form.cleaned_data["confirm_new"] and form.cleaned_data["confirm_reason"].strip()):
        form.add_error(
            "confirm_reason",
            "This person may already exist. Open the existing record, or tick the box and give a short reason.",
        )
        return render(
            request,
            "identity/register.html",
            {"form": form, "rows": _rows(candidates), "needs_confirm": True},
            status=409,
        )

    patient = None
    for attempt in range(CREATE_ATTEMPTS):
        try:
            patient = create_patient(created_by=request.user, **form.patient_fields())
            break
        except (
            IntegrityError,
            OperationalError,
        ):  # ID collision or SQLite lock: the transaction rolled back, try again
            if attempt == CREATE_ATTEMPTS - 1:
                raise

    details = {"gnh_id": patient.gnh_id, "candidates": _audit_candidates(candidates)}
    if likely:
        log(
            request.user,
            "registration.created_new_despite_match",
            obj=patient,
            reason=form.cleaned_data["confirm_reason"].strip(),
            **details,
        )
    else:
        log(request.user, "registration.created_new", obj=patient, **details)
    generate_candidates(patient)  # possible pairs go to the review queue
    messages.success(request, f"Registered {patient.full_name} as {patient.gnh_id}.")
    return redirect("identity:register")


@require_GET
@role_required(*REGISTER_ROLES)
def register_check(request: HttpRequest) -> HttpResponse:
    """HTMX partial: possible matches for what has been typed so far. Creates nothing."""
    query = _query_from(request.GET)
    candidates = find_candidates(query, limit=5) if query else []
    return render(
        request,
        "identity/_register_matches.html",
        {
            "rows": _rows(candidates),
            "searched": query is not None,
            "has_likely": any(r.band == Band.LIKELY for _, r in candidates),
        },
    )
