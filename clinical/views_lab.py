"""clinical views — owner: Nelson. Problem 6, "Where's my result?"."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from clinical.lab_status import can_record, status_for
from clinical.models import LabOrder, LabStatusEvent, LabStep
from core import settings_store
from core.audit import log
from core.permissions import can_see_clinical, role_required
from core.roles import Role

ALL_STAFF = (Role.RECEPTIONIST, Role.NURSE, Role.DOCTOR, Role.LAB, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN)
MAX_ROWS = 100


def _orders():
    return LabOrder.objects.select_related("patient", "service").prefetch_related("events")


@role_required(*ALL_STAFF)
def lab_status(request: HttpRequest) -> HttpResponse:
    query = request.GET.get("q", "").strip()
    only_stale = request.GET.get("stale") == "1"
    orders = _orders()
    if query:
        orders = orders.filter(
            Q(patient__gnh_id__icontains=query)
            | Q(patient__first_name__icontains=query)
            | Q(patient__last_name__icontains=query)
            | Q(patient__phone__icontains=query)
        )
    statuses = [status_for(order) for order in orders[:MAX_ROWS]]
    if only_stale:
        statuses = [s for s in statuses if s.is_stale]
    statuses.sort(key=lambda s: (not s.is_stale, -s.hours_waiting))

    context = {
        "statuses": statuses,
        "query": query,
        "only_stale": only_stale,
        "stale_hours": settings_store.get("lab.default_stale_hours"),
    }
    template = "clinical/lab/_rows.html" if request.headers.get("HX-Request") else "clinical/lab/status.html"
    return render(request, template, context)


@role_required(*ALL_STAFF)
def lab_order_detail(request: HttpRequest, pk: int) -> HttpResponse:
    status = status_for(get_object_or_404(_orders(), pk=pk))
    show_result = can_see_clinical(request.user) and status.step in (LabStep.READY, LabStep.REVIEWED)
    return render(
        request,
        "clinical/lab/detail.html",
        {
            "status": status,
            "show_result": show_result,
            "can_advance": can_record(request.user.role, status.next_step),
            "next_label": LabStep(status.next_step).label if status.next_step else "",
        },
    )


@require_POST
@role_required(Role.LAB, Role.NURSE, Role.DOCTOR)
def lab_advance(request: HttpRequest, pk: int) -> HttpResponse:
    with transaction.atomic():
        order = get_object_or_404(_orders().select_for_update(), pk=pk)
        status = status_for(order)
        if not can_record(request.user.role, status.next_step):
            raise PermissionDenied
        desk = request.POST.get("desk", "").strip()[:60]
        result_text = request.POST.get("result", "").strip()
        if status.next_step == LabStep.READY and result_text:
            order.result = result_text
            order.save(update_fields=["result"])
        event = LabStatusEvent.objects.create(order=order, step=status.next_step, time=timezone.now(), desk=desk)
        log(
            request.user,
            "clinical.lab_step",
            obj=order,
            step=event.step,
            desk=desk,
            gnh_id=order.patient.gnh_id,
            recorded_result=bool(result_text),
        )
    messages.success(request, f"Marked {LabStep(event.step).label.lower()}.")
    return redirect("clinical:lab_order_detail", pk=pk)
