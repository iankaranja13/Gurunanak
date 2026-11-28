"""outreach create/update logic. Every state change writes an audit entry."""

from datetime import timedelta
from typing import Any

from django.db import transaction
from django.db.models import Count, Q, QuerySet
from django.utils import timezone

from core.audit import log
from core.settings_store import get
from frontdesk.models import AppointmentSlot, Clinic
from identity.models import Patient
from identity.resolver import MatchResult, PersonFields, find_candidates, normalise_phone
from outreach.models import (
    Camp,
    CampReferral,
    ContactAttempt,
    FollowUp,
    Outcome,
    ReferralStatus,
)
from outreach.rules import StatusChange, follow_up_after_call, referral_after_no_answer, split_name

DEFAULT_FOLLOW_UP_DAYS = 7  # TODO(Nelson): add "followup.due_days" to core.settings_store.DEFAULTS


def _setting(key: str, fallback: Any) -> Any:
    """Read a tunable rule; fall back until Nelson adds the key to DEFAULTS."""
    try:
        return get(key)
    except KeyError:
        return fallback


def max_attempts() -> int:
    return int(get("followup.max_attempts"))


# ---------------------------------------------------------------- discharge follow-up (problem 2)


def clinic_for_admission(admission) -> Clinic | None:
    """Next clinic = first clinic in the discharging ward's department."""
    return Clinic.objects.filter(department_id=admission.bed.ward.department_id).order_by("name").first()


def default_follow_up_days() -> int:
    return int(_setting("followup.due_days", DEFAULT_FOLLOW_UP_DAYS))


@transaction.atomic
def create_follow_up_for_admission(
    admission, *, user=None, due_in_days: int | None = None, next_clinic: Clinic | None = None
) -> FollowUp:
    """Create the follow-up task for a discharged admission. Idempotent: returns the existing one."""
    existing = admission.follow_ups.first()
    if existing is not None:
        return existing
    days = due_in_days if due_in_days is not None else default_follow_up_days()
    discharged = admission.discharged_at or timezone.now()
    follow_up = FollowUp.objects.create(
        admission=admission,
        patient=admission.patient,
        due_date=timezone.localdate(discharged) + timedelta(days=days),
        next_clinic=next_clinic or clinic_for_admission(admission),
        doctor=admission.doctor,
    )
    log(user, "outreach.follow_up_created", obj=follow_up, admission=admission.pk, due=str(follow_up.due_date))
    return follow_up


class AlreadyDischarged(Exception):
    pass


@transaction.atomic
def discharge_admission(
    admission, *, user, due_in_days: int | None = None, next_clinic: Clinic | None = None
) -> FollowUp:
    """Discharge a patient and create their follow-up call in one step.

    The follow-up is created first (with the staff member's choices and name in the audit log);
    the discharge signal then finds it already there and does nothing.
    """
    from clinical.models import Admission

    admission = Admission.objects.select_for_update().select_related("bed__ward", "patient").get(pk=admission.pk)
    if admission.discharged_at is not None:
        raise AlreadyDischarged(f"Already discharged on {timezone.localtime(admission.discharged_at):%d %b %H:%M}")
    admission.discharged_at = timezone.now()
    follow_up = create_follow_up_for_admission(admission, user=user, due_in_days=due_in_days, next_clinic=next_clinic)
    admission.save(update_fields=["discharged_at"])
    log(
        user,
        "outreach.discharged",
        obj=admission,
        patient=admission.patient.gnh_id,
        bed=admission.bed.label,
        follow_up=follow_up.pk,
    )
    return follow_up


def current_admissions() -> QuerySet:
    """Patients still on a ward (no diagnosis needed or shown)."""
    from clinical.models import Admission

    return (
        Admission.objects.filter(discharged_at__isnull=True)
        .select_related("patient", "bed__ward", "doctor")
        .order_by("bed__ward__name", "bed__label")
    )


def discharged_without_follow_up() -> QuerySet:
    """Backstop: discharged admissions that somehow have no follow-up task yet."""
    from clinical.models import Admission

    return (
        Admission.objects.filter(discharged_at__isnull=False, follow_ups__isnull=True)
        .select_related("patient", "bed__ward", "doctor")
        .order_by("-discharged_at")
    )


def follow_ups_with_counts() -> QuerySet:
    return FollowUp.objects.select_related("patient", "next_clinic", "doctor", "admission__bed__ward").annotate(
        attempt_count=Count("attempts"),
        no_answer_count=Count("attempts", filter=Q(attempts__outcome=Outcome.NO_ANSWER)),
    )


@transaction.atomic
def log_follow_up_call(
    follow_up: FollowUp, *, user, outcome: str, service_rating: int | None = None, note: str = ""
) -> StatusChange:
    attempt = ContactAttempt.objects.create(
        follow_up=follow_up, outcome=outcome, service_rating=service_rating, note=note, staff=user
    )
    no_answers = follow_up.attempts.filter(outcome=Outcome.NO_ANSWER).count()
    change = follow_up_after_call(outcome, no_answers, max_attempts())
    old = follow_up.status
    follow_up.status = change.status
    follow_up.save(update_fields=["status"])
    log(
        user,
        "outreach.follow_up_call",
        obj=follow_up,
        attempt=attempt.pk,
        outcome=outcome,
        rating=service_rating,
        status_from=old,
        status_to=change.status,
        reason=change.reason,
    )
    return change


def escalation_reason(follow_up: FollowUp) -> str:
    """Why a follow-up is on the escalation list (shown with 'please verify')."""
    latest = follow_up.attempts.first()
    if latest is None:
        return "Escalated"
    if latest.outcome == Outcome.WORSE:
        return "Patient reports feeling worse"
    return f"No answer after {follow_up.attempts.filter(outcome=Outcome.NO_ANSWER).count()} tries"


# ---------------------------------------------------------------- health camps (problem 5)


def create_camp(*, user, name: str, date, place: str) -> Camp:
    camp = Camp.objects.create(name=name, date=date, place=place)
    log(user, "outreach.camp_created", obj=camp, name=name)
    return camp


def add_referral(
    camp: Camp,
    *,
    user,
    participant_name: str,
    participant_phone: str = "",
    participant_dob=None,
    reason: str,
    referred_to: Clinic | None = None,
) -> CampReferral:
    referral = CampReferral.objects.create(
        camp=camp,
        participant_name=participant_name.strip(),
        participant_phone=normalise_phone(participant_phone),
        participant_dob=participant_dob,
        reason=reason,
        referred_to=referred_to,
    )
    log(user, "outreach.referral_added", obj=referral, camp=camp.pk)
    return referral


def referral_fields(referral: CampReferral) -> PersonFields:
    first, middle, last = split_name(referral.participant_name)
    return PersonFields(
        first_name=first,
        middle_name=middle,
        last_name=last,
        date_of_birth=referral.participant_dob,
        phone=referral.participant_phone,
    )


def candidates_for(referral: CampReferral, limit: int = 5) -> list[tuple[Patient, MatchResult]] | None:
    """Resolver suggestions for a referral. None means the resolver isn't available yet."""
    try:
        return find_candidates(referral_fields(referral), limit=limit)
    except NotImplementedError:
        return None


@transaction.atomic
def link_referral(referral: CampReferral, patient: Patient, *, user, score: int | None = None, band: str = "") -> None:
    """Staff confirmed this participant is this patient. Nothing is merged; only the FK is set."""
    previous = referral.linked_patient_id
    referral.linked_patient = patient
    referral.save(update_fields=["linked_patient"])
    log(
        user,
        "outreach.referral_linked",
        obj=referral,
        patient=patient.gnh_id,
        previous_patient=previous,
        score=score,
        band=band,
    )


@transaction.atomic
def unlink_referral(referral: CampReferral, *, user) -> None:
    previous = referral.linked_patient.gnh_id if referral.linked_patient else None
    referral.linked_patient = None
    referral.save(update_fields=["linked_patient"])
    log(user, "outreach.referral_unlinked", obj=referral, previous_patient=previous)


@transaction.atomic
def set_referral_status(referral: CampReferral, status: str, *, user, reason: str = "") -> None:
    old = referral.status
    referral.status = status
    referral.save(update_fields=["status"])
    log(user, "outreach.referral_status", obj=referral, status_from=old, status_to=status, reason=reason)


@transaction.atomic
def log_referral_no_answer(referral: CampReferral, *, user, note: str = "") -> StatusChange:
    ContactAttempt.objects.create(referral=referral, outcome=Outcome.NO_ANSWER, note=note, staff=user)
    no_answers = referral.attempts.filter(outcome=Outcome.NO_ANSWER).count()
    change = referral_after_no_answer(no_answers, max_attempts())
    if change.status != referral.status:
        set_referral_status(referral, change.status, user=user, reason=change.reason)
    else:
        log(user, "outreach.referral_call", obj=referral, outcome=Outcome.NO_ANSWER, reason=change.reason)
    return change


def referrals_with_counts(camp: Camp | None = None) -> QuerySet:
    qs = CampReferral.objects.select_related("camp", "referred_to", "linked_patient").annotate(
        no_answer_count=Count("attempts", filter=Q(attempts__outcome=Outcome.NO_ANSWER)),
    )
    return qs.filter(camp=camp) if camp is not None else qs


def call_list() -> QuerySet:
    """Everyone still waiting, oldest camp first, fewest tries first."""
    return referrals_with_counts().filter(status=ReferralStatus.WAITING).order_by("camp__date", "no_answer_count", "pk")


def upcoming_appointment(referral: CampReferral) -> AppointmentSlot | None:
    """If the linked patient already has a future slot in the referred clinic, show it (evidence of 'booked')."""
    if referral.linked_patient_id is None:
        return None
    qs = AppointmentSlot.objects.filter(booked_patient_id=referral.linked_patient_id, start__gte=timezone.now())
    if referral.referred_to_id:
        qs = qs.filter(clinic_id=referral.referred_to_id)
    return qs.select_related("clinic").order_by("start").first()


def camp_summary(camp: Camp) -> dict[str, int]:
    counts = dict(camp.referrals.values_list("status").annotate(n=Count("pk")))
    return {s: counts.get(s, 0) for s in ReferralStatus.values} | {"total": sum(counts.values())}
