"""clinical views — owner: Mike. Patient chart across linked records (problems 1 and 3)."""

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from clinical.chart import SOURCE_KINDS, build_chart, search_patients
from clinical.models import Admission, ClinicalNote, LabOrder, Visit
from clinical.terms import term_for_order
from core.audit import log
from core.permissions import role_required
from core.roles import Role
from identity.models import Patient

CHART_ROLES = (Role.NURSE, Role.DOCTOR, Role.LAB)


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
    return render(request, "clinical/chart_detail.html", {"chart": chart, "now": timezone.now()})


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
