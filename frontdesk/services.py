"""Booking-request workflow — owner: Nelson (problem 4)."""

from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from core.audit import log
from frontdesk.keywords import match_clinic
from frontdesk.models import AppointmentSlot, BookingRequest, BookingStatus, Clinic

SLOT_LOOKAHEAD_DAYS = 7
MAX_SLOTS_SHOWN = 12


class SlotTaken(Exception):
    """Someone confirmed this slot first."""


def free_slots(clinic: Clinic, now: datetime | None = None) -> list[AppointmentSlot]:
    now = now or timezone.now()
    return list(
        AppointmentSlot.objects.filter(
            clinic=clinic,
            start__gte=now,
            start__lt=now + timedelta(days=SLOT_LOOKAHEAD_DAYS),
            booked_patient__isnull=True,
            bookingrequest__isnull=True,
        )
        .select_related("doctor")
        .order_by("start")[:MAX_SLOTS_SHOWN]
    )


@transaction.atomic
def create_request(*, user, **fields) -> BookingRequest:
    """Save a request typed by staff, with the suggested clinic and detected language."""
    match = match_clinic(fields.get("raw_text", ""))
    request = BookingRequest.objects.create(
        matched_clinic_id=match.clinic_id if match else None,
        language=match.language if match else "en",
        **fields,
    )
    log(
        user,
        "frontdesk.booking_requested",
        obj=request,
        channel=request.channel,
        matched_clinic=match.clinic_name if match else None,
        keyword=match.matched_keyword if match else None,
    )
    return request


@transaction.atomic
def set_clinic(request: BookingRequest, clinic: Clinic, *, user) -> BookingRequest:
    previous = request.matched_clinic.name if request.matched_clinic else None
    request.matched_clinic = clinic
    request.save(update_fields=["matched_clinic"])
    log(user, "frontdesk.booking_clinic_changed", obj=request, previous=previous, clinic=clinic.name)
    return request


@transaction.atomic
def confirm(request: BookingRequest, slot_id: int, *, user) -> BookingRequest:
    """One-click confirm. Locks the slot so two receptionists can't take it at once."""
    slot = AppointmentSlot.objects.select_for_update().get(pk=slot_id)
    if slot.booked_patient_id or BookingRequest.objects.filter(slot=slot).exists():
        raise SlotTaken
    if request.patient_id:
        slot.booked_patient_id = request.patient_id
        slot.save(update_fields=["booked_patient"])
    request.slot = slot
    request.matched_clinic_id = slot.clinic_id
    request.status = BookingStatus.CONFIRMED
    request.save(update_fields=["slot", "matched_clinic", "status"])
    log(
        user,
        "frontdesk.booking_confirmed",
        obj=request,
        slot_start=slot.start.isoformat(),
        clinic=slot.clinic.name,
        doctor=str(slot.doctor),
    )
    return request


@transaction.atomic
def cancel(request: BookingRequest, *, user, reason: str = "") -> BookingRequest:
    request.status = BookingStatus.CANCELLED
    request.save(update_fields=["status"])
    log(user, "frontdesk.booking_cancelled", obj=request, reason=reason)
    return request
