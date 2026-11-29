"""clinical views — owner: Mike. Ward board with same-name alert, admit, and discharge."""

from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from clinical.models import Admission, Bed, LabOrder, LabStep, Ward
from clinical.ward import build_board
from core.audit import log
from core.permissions import can_see_clinical, role_required
from core.roles import Role
from frontdesk.models import Clinic
from identity.models import Patient
from outreach.models import FollowUp

WARD_ACTION_ROLES = (Role.DOCTOR, Role.NURSE, Role.ADMIN)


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
    pending_labs_by_gnh: dict[str, int] = {}
    if board:
        gnh_ids = [c.patient.gnh_id for c in board.cards if c.occupied]
        if gnh_ids:
            orders = (
                LabOrder.objects.filter(patient__gnh_id__in=gnh_ids)
                .select_related("patient")
                .prefetch_related("events")
            )
            for order in orders:
                events = list(order.events.all())
                latest_step = events[-1].step if events else LabStep.ORDERED
                if latest_step != LabStep.REVIEWED:
                    gid = order.patient.gnh_id
                    pending_labs_by_gnh[gid] = pending_labs_by_gnh.get(gid, 0) + 1

    template = "clinical/_ward_board.html" if request.headers.get("HX-Request") else "clinical/ward_board.html"
    return render(
        request,
        template,
        {
            "board": board,
            "pending_labs_by_gnh": pending_labs_by_gnh,
            "can_manage_beds": request.user.role in WARD_ACTION_ROLES,
            "clinics": Clinic.objects.order_by("name") if request.user.role in WARD_ACTION_ROLES else [],
        },
    )


@require_POST
@role_required(*WARD_ACTION_ROLES)
def ward_admit(request: HttpRequest) -> HttpResponse:
    """Admit a registered patient into an empty bed."""
    ward = get_object_or_404(Ward, pk=request.POST.get("ward_id"))
    bed = get_object_or_404(Bed, ward=ward, label=request.POST.get("bed_label", "").strip())
    gnh_id = request.POST.get("gnh_id", "").strip().upper()
    diagnosis = request.POST.get("diagnosis", "").strip()[:200] if can_see_clinical(request.user) else ""

    patient = Patient.objects.filter(gnh_id=gnh_id).first()
    if patient is None:
        messages.error(request, f"No patient found with ID '{gnh_id}'. Register the patient first.")
        return redirect(f"{reverse('clinical:ward_board')}?ward={ward.pk}")

    with transaction.atomic():
        if Admission.objects.filter(bed=bed, discharged_at__isnull=True).exists():
            messages.error(request, f"Bed {bed.label} is already occupied.")
            return redirect(f"{reverse('clinical:ward_board')}?ward={ward.pk}")
        if Admission.objects.filter(patient=patient, discharged_at__isnull=True).exists():
            messages.error(request, f"{patient.full_name} ({patient.gnh_id}) is already admitted to a bed.")
            return redirect(f"{reverse('clinical:ward_board')}?ward={ward.pk}")
        admission = Admission.objects.create(
            patient=patient,
            bed=bed,
            doctor=request.user,
            diagnosis=diagnosis,
            admitted_at=timezone.now(),
        )
        log(
            request.user,
            "clinical.ward_admitted",
            obj=admission,
            gnh_id=patient.gnh_id,
            ward=ward.name,
            bed=bed.label,
        )

    messages.success(request, f"Admitted {patient.full_name} ({patient.gnh_id}) to {ward.name} · Bed {bed.label}.")
    return redirect(f"{reverse('clinical:ward_board')}?ward={ward.pk}")


@require_POST
@role_required(*WARD_ACTION_ROLES)
def ward_discharge(request: HttpRequest, admission_id: int) -> HttpResponse:
    """Discharge an inpatient and automatically create a post-discharge FollowUp task."""
    admission = get_object_or_404(
        Admission.objects.select_related("patient", "bed__ward", "doctor"),
        pk=admission_id,
        discharged_at__isnull=True,
    )
    ward_pk = admission.bed.ward_id
    clinic_id = request.POST.get("next_clinic", "").strip()
    next_clinic = Clinic.objects.filter(pk=clinic_id).first() if clinic_id.isdigit() else None
    try:
        days = max(1, min(30, int(request.POST.get("follow_up_days", "3"))))
    except ValueError:
        days = 3

    with transaction.atomic():
        admission.discharged_at = timezone.now()
        admission.save(update_fields=["discharged_at"])
        follow_up = FollowUp.objects.create(
            admission=admission,
            patient=admission.patient,
            due_date=timezone.localdate() + timedelta(days=days),
            next_clinic=next_clinic,
            doctor=admission.doctor,
        )
        log(
            request.user,
            "clinical.ward_discharged",
            obj=admission,
            gnh_id=admission.patient.gnh_id,
            ward=admission.bed.ward.name,
            bed=admission.bed.label,
            follow_up_id=follow_up.pk,
            follow_up_due=str(follow_up.due_date),
        )

    messages.success(
        request,
        f"Discharged {admission.patient.full_name} ({admission.patient.gnh_id}) from Bed {admission.bed.label}. "
        f"Follow-up task scheduled for {follow_up.due_date:%d %b %Y}.",
    )
    return redirect(f"{reverse('clinical:ward_board')}?ward={ward_pk}")
