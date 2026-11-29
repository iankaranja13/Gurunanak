"""Outreach services — discharge follow-up call logging and escalation rules."""

from dataclasses import dataclass
from datetime import date

from django.db import transaction
from django.utils import timezone

from core import settings_store
from core.audit import log
from identity.models import Patient
from identity.resolver import PersonFields, search_live_matches
from identity.services import create_patient
from outreach.models import CampReferral, ContactAttempt, FollowUp, FollowUpStatus, Outcome, ReferralStatus


@dataclass(frozen=True)
class FollowUpSummary:
    total: int
    escalated: int
    due: int
    overdue: int
    done: int
    avg_rating: float | None
    rated_count: int
    max_attempts: int


def escalation_reason(follow_up: FollowUp, attempts: list[ContactAttempt], max_attempts: int) -> str:
    """Plain-language escalation reason (used with partials/please_verify.html)."""
    outcomes = [a.outcome for a in attempts]
    if Outcome.WORSE in outcomes:
        return "Patient reported feeling worse"
    if Outcome.RETURNED in outcomes:
        return "Patient returned to hospital"
    no_answers = sum(1 for o in outcomes if o == Outcome.NO_ANSWER)
    if no_answers >= max_attempts:
        return f"No answer after {no_answers} call attempts"
    return "Follow-up escalated"


def summarize_follow_ups(follow_ups: list[FollowUp], today: date | None = None) -> FollowUpSummary:
    today = today or timezone.localdate()
    max_attempts = int(settings_store.get("followup.max_attempts"))
    escalated = due = overdue = done = 0
    ratings: list[int] = []
    for fu in follow_ups:
        if fu.status == FollowUpStatus.ESCALATED:
            escalated += 1
        elif fu.status == FollowUpStatus.DONE:
            done += 1
        else:
            due += 1
            if fu.due_date < today:
                overdue += 1
        for attempt in fu.attempts.all():
            if attempt.service_rating is not None:
                ratings.append(attempt.service_rating)
    avg_rating = round(sum(ratings) / len(ratings), 1) if ratings else None
    return FollowUpSummary(
        total=len(follow_ups),
        escalated=escalated,
        due=due,
        overdue=overdue,
        done=done,
        avg_rating=avg_rating,
        rated_count=len(ratings),
        max_attempts=max_attempts,
    )


@transaction.atomic
def record_follow_up_attempt(
    follow_up: FollowUp,
    *,
    staff,
    outcome: str,
    service_rating: int | None = None,
    note: str = "",
) -> tuple[ContactAttempt, FollowUp]:
    """Log a call attempt, update FollowUp status per hospital rules, and write an audit entry."""
    if outcome not in Outcome.values:
        raise ValueError(f"Unknown outcome {outcome!r}")
    if outcome == Outcome.NO_ANSWER:
        service_rating = None

    attempt = ContactAttempt.objects.create(
        follow_up=follow_up,
        outcome=outcome,
        service_rating=service_rating,
        note=note.strip(),
        staff=staff,
    )

    max_attempts = int(settings_store.get("followup.max_attempts"))
    if outcome in (Outcome.WORSE, Outcome.RETURNED):
        new_status = FollowUpStatus.ESCALATED
    elif outcome in (Outcome.IMPROVED, Outcome.SAME):
        new_status = FollowUpStatus.DONE
    else:
        no_answer_count = follow_up.attempts.filter(outcome=Outcome.NO_ANSWER).count()
        new_status = FollowUpStatus.ESCALATED if no_answer_count >= max_attempts else FollowUpStatus.DUE

    if follow_up.status != new_status:
        follow_up.status = new_status
        follow_up.save(update_fields=["status"])

    log(
        staff,
        "outreach.followup.attempt",
        obj=follow_up,
        attempt_id=attempt.pk,
        patient_gnh_id=follow_up.patient.gnh_id,
        outcome=outcome,
        service_rating=service_rating,
        status=follow_up.status,
    )
    return attempt, follow_up


@transaction.atomic
def resolve_escalation(follow_up: FollowUp, *, staff, note: str = "") -> FollowUp:
    """Close an escalated follow-up after verification and record it in the audit log."""
    follow_up.status = FollowUpStatus.DONE
    follow_up.save(update_fields=["status"])
    log(
        staff,
        "outreach.followup.resolved",
        obj=follow_up,
        patient_gnh_id=follow_up.patient.gnh_id,
        note=note.strip(),
    )
    return follow_up


def referral_candidates(referral: CampReferral, limit: int = 3):
    """Find possible existing Patients matching a camp referral via identity.resolver."""
    if referral.linked_patient_id:
        return []
    parts = referral.participant_name.split()
    first = parts[0] if parts else ""
    last = parts[-1] if len(parts) > 1 else ""
    middle = " ".join(parts[1:-1]) if len(parts) > 2 else ""
    query = PersonFields(
        first_name=first,
        middle_name=middle,
        last_name=last,
        date_of_birth=referral.participant_dob,
        phone=referral.participant_phone,
    )
    return search_live_matches(query, limit=limit)


@transaction.atomic
def link_referral_to_patient(referral: CampReferral, patient: Patient, *, staff) -> CampReferral:
    referral.linked_patient = patient
    referral.save(update_fields=["linked_patient"])
    log(
        staff,
        "outreach.camp_referral.linked",
        obj=referral,
        camp=referral.camp.name,
        patient_gnh_id=patient.gnh_id,
    )
    return referral


@transaction.atomic
def register_referral_patient(referral: CampReferral, *, staff) -> Patient:
    parts = referral.participant_name.split()
    first = parts[0] if parts else referral.participant_name
    last = parts[-1] if len(parts) > 1 else "Unknown"
    middle = " ".join(parts[1:-1]) if len(parts) > 2 else ""
    patient = create_patient(
        created_by=staff,
        first_name=first[:80],
        middle_name=middle[:80],
        last_name=last[:80],
        date_of_birth=referral.participant_dob,
        phone=referral.participant_phone,
    )
    referral.linked_patient = patient
    referral.save(update_fields=["linked_patient"])
    log(
        staff,
        "outreach.camp_referral.registered",
        obj=referral,
        camp=referral.camp.name,
        patient_gnh_id=patient.gnh_id,
    )
    return patient


@transaction.atomic
def set_referral_status(referral: CampReferral, status: str, *, staff) -> CampReferral:
    if status not in ReferralStatus.values:
        raise ValueError(f"Unknown referral status {status!r}")
    referral.status = status
    referral.save(update_fields=["status"])
    log(
        staff,
        "outreach.camp_referral.status",
        obj=referral,
        camp=referral.camp.name,
        status=status,
        patient_gnh_id=referral.linked_patient.gnh_id if referral.linked_patient_id else "",
    )
    return referral
