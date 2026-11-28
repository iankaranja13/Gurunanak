"""staffing services — every DB write for leave, sick calls and cover offers. Each one is audited.

Views call these and show ServiceError messages to the user as-is (plain language, no blame).
"""

from __future__ import annotations

from datetime import date

from django.db import transaction
from django.utils import timezone

from core.audit import log
from core.roles import Role
from staffing.cover import evaluate_shift
from staffing.models import (
    CoverOffer,
    LeaveRequest,
    LeaveStatus,
    LeaveType,
    OfferStatus,
    Shift,
    ShiftStatus,
    Staff,
)

MANAGER_ROLES = frozenset({Role.SUPERVISOR, Role.ADMIN})


class ServiceError(ValueError):
    """A business rule stopped the action. The message is shown to the user."""


# ------------------------------------------------------------------ who is who


def staff_for(user) -> Staff | None:
    if not getattr(user, "is_authenticated", False):
        return None
    return Staff.objects.filter(user=user).first()


def is_manager(user) -> bool:
    return getattr(user, "is_authenticated", False) and user.role in MANAGER_ROLES


# ------------------------------------------------------------------ leave


def submit_leave(user, staff: Staff, start: date, end: date, kind: str, note: str = "") -> LeaveRequest:
    """Staff submit their own leave; supervisors/admins may submit on someone's behalf."""
    if not is_manager(user) and staff_for(user) != staff:
        raise ServiceError("You can only request leave for yourself.")
    if end < start:
        raise ServiceError("The end date is before the start date.")
    if kind not in LeaveType.values:
        raise ServiceError("Choose a leave type.")
    leave = LeaveRequest.objects.create(staff=staff, start_date=start, end_date=end, type=kind)
    # LeaveRequest has no note field (frozen model) — the note is kept in the audit entry.
    log(
        user,
        "staffing.leave_requested",
        obj=leave,
        staff=staff.name,
        start=str(start),
        end=str(end),
        type=kind,
        note=note,
    )
    return leave


def decide_leave(user, leave: LeaveRequest, approve: bool) -> LeaveRequest:
    if not is_manager(user):
        raise ServiceError("Only a supervisor can approve or reject leave.")
    if leave.status != LeaveStatus.PENDING:
        raise ServiceError("This request has already been decided.")
    if staff_for(user) == leave.staff:
        raise ServiceError("You cannot decide your own leave request. Another supervisor needs to.")
    leave.status = LeaveStatus.APPROVED if approve else LeaveStatus.REJECTED
    leave.approved_by = user
    leave.save(update_fields=["status", "approved_by"])
    log(
        user,
        "staffing.leave_approved" if approve else "staffing.leave_rejected",
        obj=leave,
        staff=leave.staff.name,
        start=str(leave.start_date),
        end=str(leave.end_date),
    )
    return leave


def shifts_during_leave(leave: LeaveRequest):
    """Shifts the person is still rostered on during their leave — shown so a supervisor can verify."""
    return Shift.objects.filter(
        staff=leave.staff, start__date__lte=leave.end_date, end__date__gte=leave.start_date
    ).select_related("ward")


# ------------------------------------------------------------------ sick call


@transaction.atomic
def sick_call(user, shift: Shift) -> Shift:
    """Mark the shift uncovered. The absent person gets a one-day approved sick leave so the cover
    list leaves them out (the frozen Shift model has no 'originally rostered' field)."""
    shift = Shift.objects.select_for_update().select_related("ward", "staff").get(pk=shift.pk)
    if shift.status == ShiftStatus.UNCOVERED or shift.staff is None:
        raise ServiceError("This shift is already uncovered.")
    if not is_manager(user) and staff_for(user) != shift.staff:
        raise ServiceError("You can only report a sick call for your own shift.")
    if shift.end <= timezone.now():
        raise ServiceError("This shift has already ended.")
    absent = shift.staff
    day = timezone.localtime(shift.start).date()
    sick = LeaveRequest.objects.create(
        staff=absent,
        start_date=day,
        end_date=day,
        type=LeaveType.SICK,
        status=LeaveStatus.APPROVED,
        approved_by=user,
    )
    shift.staff, shift.status, shift.is_extra = None, ShiftStatus.UNCOVERED, False
    shift.save(update_fields=["staff", "status", "is_extra"])
    log(user, "staffing.sick_call", obj=shift, staff=absent.name, ward=shift.ward.name, sick_leave_id=sick.pk)
    log(
        user,
        "staffing.shift_uncovered",
        obj=shift,
        ward=shift.ward.name,
        start=timezone.localtime(shift.start).isoformat(),
    )
    return shift


# ------------------------------------------------------------------ offers with cascade


def pending_offer(shift: Shift) -> CoverOffer | None:
    return shift.offers.filter(status=OfferStatus.PENDING).select_related("staff").first()


def offer_next(user, shift: Shift) -> CoverOffer | None:
    """Offer the shift to the best-ranked person who has not already been asked. None = nobody left."""
    shift = Shift.objects.select_related("ward").get(pk=shift.pk)  # never trust a stale copy
    if shift.status != ShiftStatus.UNCOVERED:
        raise ServiceError("This shift is already covered.")
    if pending_offer(shift):
        raise ServiceError("An offer is already waiting for a reply.")
    asked = set(shift.offers.values_list("staff_id", flat=True))
    result = evaluate_shift(shift)
    candidate = next((c for c in result.ranked if c.staff_id not in asked), None)
    if candidate is None:
        log(user, "staffing.cover_list_exhausted", obj=shift, ward=shift.ward.name, asked=len(asked))
        return None
    offer = CoverOffer.objects.create(
        shift=shift, staff_id=candidate.staff_id, rank=candidate.rank, reasons=list(candidate.reasons)
    )
    log(
        user,
        "staffing.cover_offered",
        obj=offer,
        shift_id=shift.pk,
        staff=candidate.staff_name,
        rank=candidate.rank,
        score=candidate.score,
    )
    return offer


def can_respond(user, offer: CoverOffer) -> bool:
    """The person offered the shift, or a supervisor recording their answer (e.g. by phone)."""
    return is_manager(user) or (offer.staff.user_id is not None and offer.staff.user_id == user.pk)


@transaction.atomic
def accept_offer(user, offer: CoverOffer) -> Shift:
    offer = CoverOffer.objects.select_for_update().select_related("staff", "shift__ward").get(pk=offer.pk)
    if not can_respond(user, offer):
        raise ServiceError("Only the person offered this shift, or a supervisor, can answer.")
    if offer.status != OfferStatus.PENDING:
        raise ServiceError("This offer is no longer open.")
    shift = Shift.objects.select_for_update().get(pk=offer.shift_id)
    if shift.status != ShiftStatus.UNCOVERED:
        raise ServiceError("This shift has already been filled.")
    # Re-check: things may have changed since the offer was made (leave approved, another shift taken).
    still_ok = any(c.staff_id == offer.staff_id for c in evaluate_shift(shift).ranked)
    if not still_ok:
        raise ServiceError(
            f"{offer.staff.name} can no longer take this shift (rest, leave or hours changed). Please decline and offer the next person."
        )
    offer.status = OfferStatus.ACCEPTED
    offer.save(update_fields=["status"])
    shift.staff, shift.status, shift.is_extra = offer.staff, ShiftStatus.COVERED, True
    shift.save(update_fields=["staff", "status", "is_extra"])
    closed = shift.offers.filter(status=OfferStatus.PENDING).exclude(pk=offer.pk).update(status=OfferStatus.EXPIRED)
    log(user, "staffing.cover_accepted", obj=offer, shift_id=shift.pk, staff=offer.staff.name)
    log(
        user,
        "staffing.shift_filled",
        obj=shift,
        staff=offer.staff.name,
        ward=offer.shift.ward.name,
        other_offers_closed=closed,
    )
    return shift


@transaction.atomic
def decline_offer(user, offer: CoverOffer) -> CoverOffer | None:
    """Decline, then cascade: offer the next ranked person automatically. Returns the new offer, if any."""
    offer = CoverOffer.objects.select_for_update().select_related("staff", "shift__ward").get(pk=offer.pk)
    if not can_respond(user, offer):
        raise ServiceError("Only the person offered this shift, or a supervisor, can answer.")
    if offer.status != OfferStatus.PENDING:
        raise ServiceError("This offer is no longer open.")
    offer.status = OfferStatus.DECLINED
    offer.save(update_fields=["status"])
    log(user, "staffing.cover_declined", obj=offer, shift_id=offer.shift_id, staff=offer.staff.name)
    return offer_next(user, offer.shift)
