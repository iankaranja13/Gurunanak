"""clinical views — owner: Mike. Patient chart across linked records (problems 1 and 3)."""

from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from clinical.chart import SOURCE_KINDS, build_chart, search_patients
from clinical.models import Admission, ClinicalNote, LabOrder, LabStatusEvent, LabStep, ServiceCatalogue, Visit
from clinical.terms import standard_name, term_for_order
from core.audit import log
from core.permissions import role_required
from core.roles import Role
from frontdesk.models import Clinic
from identity.models import Patient

CHART_ROLES = (Role.NURSE, Role.DOCTOR, Role.LAB)
CLINICIAN_ROLES = (Role.NURSE, Role.DOCTOR)


@role_required(*CHART_ROLES)
def chart_search(request: HttpRequest) -> HttpResponse:
    query = request.GET.get("q", "").strip()
    results = search_patients(query)
    if request.headers.get("HX-Request"):
        return render(request, "clinical/_chart_results.html", {"results": results, "query": query})
    recent = (
        Admission.objects.filter(discharged_at__isnull=True)
        .select_related("patient", "bed__ward")
        .order_by("bed__ward__name", "bed__label")[:12]
    )
    return render(request, "clinical/chart_search.html", {"results": results, "query": query, "recent": recent})


@role_required(*CHART_ROLES)
def chart_detail(request: HttpRequest, gnh_id: str) -> HttpResponse:
    patient = get_object_or_404(Patient, gnh_id=gnh_id)
    chart = build_chart(patient)
    # Health data is sensitive personal data (DPA 2019): record who opened which chart.
    log(request.user, "clinical.chart_viewed", obj=patient, records=[r.gnh_id for r in chart.records])
    can_order = request.user.role in CLINICIAN_ROLES
    return render(
        request,
        "clinical/chart_detail.html",
        {
            "chart": chart,
            "now": timezone.now(),
            "can_order": can_order,
            "services": ServiceCatalogue.objects.order_by("standard_name") if can_order else [],
            "clinics": Clinic.objects.order_by("name") if can_order else [],
        },
    )


@require_POST
@role_required(*CLINICIAN_ROLES)
def chart_order_lab(request: HttpRequest, gnh_id: str) -> HttpResponse:
    """Place a new LabOrder from a patient's chart, normalising test aliases cleanly."""
    patient = get_object_or_404(Patient, gnh_id=gnh_id)
    typed_name = request.POST.get("test_name", "").strip()[:120]
    service_id = request.POST.get("service_id", "").strip()

    service = ServiceCatalogue.objects.filter(pk=service_id).first() if service_id.isdigit() else None
    if service is None and typed_name:
        matched = standard_name(typed_name)
        if matched.code:
            service = ServiceCatalogue.objects.filter(code=matched.code).first()

    if service is None:
        messages.error(request, "Choose a test from the catalogue or enter a recognised alias (e.g. CBC, FBC).")
        return redirect("clinical:chart_detail", gnh_id=patient.gnh_id)

    original = typed_name or service.standard_name
    now = timezone.now()
    order = LabOrder.objects.create(
        patient=patient,
        service=service,
        original_name=original,
        ordered_by=request.user,
        ordered_at=now,
    )
    LabStatusEvent.objects.create(order=order, step=LabStep.ORDERED, time=now, desk="Ordering clinician's desk")
    log(
        request.user,
        "clinical.lab_ordered",
        obj=order,
        gnh_id=patient.gnh_id,
        service=service.code,
        original_name=original,
    )
    messages.success(request, f"Ordered {service.standard_name} ({original}) for {patient.full_name}.")
    return redirect("clinical:chart_detail", gnh_id=patient.gnh_id)


@require_POST
@role_required(*CLINICIAN_ROLES)
def chart_start_visit(request: HttpRequest, gnh_id: str) -> HttpResponse:
    """Start a new clinical visit directly from a patient's chart and open the note composer."""
    patient = get_object_or_404(Patient, gnh_id=gnh_id)
    clinic = get_object_or_404(Clinic, pk=request.POST.get("clinic_id"))
    visit = Visit.objects.create(patient=patient, clinic=clinic, clinician=request.user, time=timezone.now())
    log(request.user, "clinical.visit_started", obj=visit, gnh_id=patient.gnh_id, clinic=clinic.name)
    return redirect("clinical:note_start", visit_id=visit.pk)


@role_required(*CHART_ROLES)
def chart_source(request: HttpRequest, kind: str, pk: int) -> HttpResponse:
    """The original source record behind a chart line, shown read-only and unchanged."""
    if kind not in SOURCE_KINDS:
        raise Http404
    context: dict = {"kind": kind, "kind_label": SOURCE_KINDS[kind], "pk": pk}
    if kind == "admission":
        record = get_object_or_404(Admission.objects.select_related("patient", "bed__ward", "doctor"), pk=pk)
        patient = record.patient
    elif kind == "visit":
        record = get_object_or_404(Visit.objects.select_related("patient", "clinic", "clinician"), pk=pk)
        patient = record.patient
        context["notes"] = record.notes.order_by("-created_at")
    elif kind == "note":
        record = get_object_or_404(ClinicalNote.objects.select_related("visit__patient", "visit__clinic"), pk=pk)
        patient = record.visit.patient
    else:
        record = get_object_or_404(LabOrder.objects.select_related("patient", "service", "ordered_by"), pk=pk)
        patient = record.patient
        context["term"] = term_for_order(record)
        context["events"] = record.events.order_by("time", "pk")
    context.update(record=record, patient=patient)
    log(request.user, "clinical.source_viewed", obj=record, kind=kind, patient=patient.gnh_id)
    return render(request, "clinical/chart_source.html", context)
