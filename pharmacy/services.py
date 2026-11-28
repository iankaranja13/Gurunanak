"""pharmacy services — every write to MedicineRequest, each one audited."""

from __future__ import annotations

from core.audit import log
from core.roles import Role
from pharmacy.checks import fix_list
from pharmacy.models import MedicineRequest, RequestStatus

REQUESTER_ROLES = frozenset({Role.DOCTOR, Role.NURSE, Role.SUPERVISOR})
REVIEWER_ROLES = frozenset({Role.PHARMACIST, Role.ADMIN})
EDITABLE = frozenset({RequestStatus.DRAFT, RequestStatus.RETURNED})


class ServiceError(ValueError):
    """A business rule stopped the action. The message is shown to the user."""


def can_review(user) -> bool:
    return getattr(user, "is_authenticated", False) and user.role in REVIEWER_ROLES


def can_edit(user, req: MedicineRequest) -> bool:
    return req.requested_by_id == user.pk and req.status in EDITABLE


def save(user, req: MedicineRequest, *, submit: bool) -> list[str]:
    """Save a draft, or submit it. Returns the fix list; a request with fixes outstanding stays a draft
    (or stays returned) — the server re-checks, whatever the browser showed."""
    if req.pk and not can_edit(user, req):
        raise ServiceError("This request can no longer be changed.")
    if not (req.medicine or "").strip():
        raise ServiceError("Add the medicine name before saving.")
    if not req.pk:
        req.requested_by = user
    fixes = fix_list(req)
    req.missing_fields = fixes
    was_returned = req.status == RequestStatus.RETURNED
    if submit and not fixes:
        req.status = RequestStatus.SUBMITTED
    elif not req.pk:
        req.status = RequestStatus.DRAFT
    req.save()
    if req.status == RequestStatus.SUBMITTED:
        log(user, "pharmacy.request_submitted", obj=req, medicine=req.medicine, resubmitted=was_returned)
    else:
        log(user, "pharmacy.draft_saved", obj=req, medicine=req.medicine, missing=fixes)
    return fixes


def approve(user, req: MedicineRequest) -> MedicineRequest:
    if not can_review(user):
        raise ServiceError("Only the pharmacy can approve requests.")
    if req.status != RequestStatus.SUBMITTED:
        raise ServiceError("Only submitted requests can be approved.")
    req.status, req.reviewed_by = RequestStatus.APPROVED, user
    req.save(update_fields=["status", "reviewed_by"])
    log(user, "pharmacy.request_approved", obj=req, medicine=req.medicine)
    return req


def return_request(user, req: MedicineRequest, reason: str) -> MedicineRequest:
    if not can_review(user):
        raise ServiceError("Only the pharmacy can return requests.")
    if req.status != RequestStatus.SUBMITTED:
        raise ServiceError("Only submitted requests can be returned.")
    reason = (reason or "").strip()
    if not reason:
        raise ServiceError("Add a reason so the requester knows what to fix.")
    req.status, req.reviewed_by, req.return_reason = RequestStatus.RETURNED, user, reason
    req.save(update_fields=["status", "reviewed_by", "return_reason"])
    log(user, "pharmacy.request_returned", obj=req, medicine=req.medicine, reason=reason)
    return req
