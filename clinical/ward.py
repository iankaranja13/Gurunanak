"""Ward board data — owner: Mike.

Read-only. Gathers beds, admissions, look-alike names, identity flags and the shift on duty, then
hands frozen dataclasses to the template. Diagnoses are only loaded into the result when the
viewer may see clinical data (rule 4), so a template mistake cannot leak them.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from clinical.models import Admission, Bed, Ward
from clinical.safety import LookAlike, NameParts, SafetyFactor, SafetyScore, look_alike, safety_score, setting
from identity.models import Band, Decision, MatchCandidate, MatchDecision, Patient, PersonLink


@dataclass(frozen=True)
class PatientSummary:
    pk: int
    gnh_id: str
    name: str
    age: str  # "47 y", "about 60 y", "Age unknown"
    sex: str


@dataclass(frozen=True)
class LookAlikeAlert:
    """The OTHER patient, as shown on this patient's banner."""

    other: PatientSummary
    bed: str
    ward: str
    doctor: str
    same_ward: bool
    match: LookAlike


@dataclass(frozen=True)
class BedCard:
    bed: str
    admission_id: int | None
    patient: PatientSummary | None
    doctor: str
    admitted_at: datetime | None
    diagnosis: str | None  # None for non-clinical viewers, always
    alerts: tuple[LookAlikeAlert, ...]
    score: SafetyScore | None
    linked_records: int  # other records linked to the same person

    @property
    def occupied(self) -> bool:
        return self.patient is not None

    @property
    def has_same_ward_alert(self) -> bool:
        return any(a.same_ward for a in self.alerts)


@dataclass(frozen=True)
class AlertPair:
    """One same-ward look-alike pair, listed once in the board-level banner."""

    a: BedCard
    b: BedCard
    match: LookAlike


@dataclass(frozen=True)
class OnShift:
    name: str
    role: str
    start: datetime
    end: datetime
    uncovered: bool


@dataclass(frozen=True)
class WardTab:
    pk: int
    name: str
    occupied: int
    beds: int
    alerts: int  # same-ward look-alike pairs


@dataclass(frozen=True)
class WardBoard:
    ward: Ward
    tabs: tuple[WardTab, ...]
    cards: tuple[BedCard, ...]
    pairs: tuple[AlertPair, ...]
    on_shift: tuple[OnShift, ...]
    counts: dict
    shows_clinical: bool
    generated_at: datetime


def age_text(dob: date | None, estimated: bool, today: date) -> str:
    if dob is None:
        return "Age unknown"
    years = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if years < 1:
        months = (today.year - dob.year) * 12 + today.month - dob.month - (today.day < dob.day)
        text = f"{max(months, 0)} mo"
    else:
        text = f"{years} y"
    return f"about {text}" if estimated else text


def _summary(patient: Patient, today: date) -> PatientSummary:
    return PatientSummary(
        pk=patient.pk,
        gnh_id=patient.gnh_id,
        name=patient.full_name,
        age=age_text(patient.date_of_birth, patient.dob_is_estimated, today),
        sex=patient.get_sex_display(),
    )


def _names(patient: Patient) -> NameParts:
    return NameParts(patient.first_name, patient.middle_name, patient.last_name)


def identity_flags(patient_ids: set[int]) -> tuple[dict[int, int], dict[int, int]]:
    """(pending reviews per patient, 'not sure' decisions per patient) for open MatchCandidates.

    Pending = a likely/needs-review pair with no active (unreversed) decision.
    Not sure = the latest active decision on the pair is 'Not sure'.
    """
    pending: dict[int, int] = defaultdict(int)
    unsure: dict[int, int] = defaultdict(int)
    if not patient_ids:
        return pending, unsure
    active = MatchDecision.objects.filter(candidate=OuterRef("pk"), reversed_at__isnull=True)
    candidates = (
        MatchCandidate.objects.filter(Q(patient_a_id__in=patient_ids) | Q(patient_b_id__in=patient_ids))
        .exclude(band=Band.DIFFERENT)
        .annotate(has_decision=Exists(active))
        .prefetch_related("decisions")
    )
    for candidate in candidates:
        if not candidate.has_decision:
            target = pending
        else:
            latest = next((d for d in candidate.decisions.all() if d.reversed_at is None), None)
            if latest is None or latest.decision != Decision.NOT_SURE:
                continue
            target = unsure
        for pid in (candidate.patient_a_id, candidate.patient_b_id):
            if pid in patient_ids:
                target[pid] += 1
    return pending, unsure


def linked_counts(patient_ids: set[int]) -> dict[int, int]:
    """How many OTHER records share each patient's person key."""
    links = PersonLink.objects.filter(patient_id__in=patient_ids).values_list("patient_id", "person_key")
    keys = dict(links)
    if not keys:
        return {}
    sizes: dict = defaultdict(int)
    for key in PersonLink.objects.filter(person_key__in=set(keys.values())).values_list("person_key", flat=True):
        sizes[key] += 1
    return {pid: sizes[key] - 1 for pid, key in keys.items()}


def build_board(ward: Ward | None, *, shows_clinical: bool, now: datetime | None = None) -> WardBoard | None:
    """Everything the ward board shows for one ward. None when there are no wards at all."""
    now = now or timezone.now()
    today = timezone.localdate(now)
    wards = list(Ward.objects.order_by("name"))
    if not wards:
        return None
    ward = ward or wards[0]

    active = list(
        Admission.objects.filter(discharged_at__isnull=True, admitted_at__lte=now)
        .select_related("patient", "bed__ward", "doctor")
        .order_by("bed__ward__name", "bed__label")
    )
    by_ward: dict[int, list[Admission]] = defaultdict(list)
    for admission in active:
        by_ward[admission.bed.ward_id].append(admission)

    # Look-alike pairs across the whole hospital (the board needs other-ward matches too).
    threshold = setting("ward.similar_name_threshold")
    matches: dict[int, list[tuple[Admission, LookAlike]]] = defaultdict(list)
    pair_counts: dict[int, int] = defaultdict(int)
    for i, first in enumerate(active):
        for second in active[i + 1 :]:
            if first.patient_id == second.patient_id:
                continue
            match = look_alike(_names(first.patient), _names(second.patient), threshold)
            if match is None:
                continue
            matches[first.pk].append((second, match))
            matches[second.pk].append((first, match))
            if first.bed.ward_id == second.bed.ward_id:
                pair_counts[first.bed.ward_id] += 1

    here = by_ward.get(ward.pk, [])
    ids = {a.patient_id for a in here}
    pending, unsure = identity_flags(ids)
    linked = linked_counts(ids)

    points = {
        "same": setting("ward.points_same_ward_lookalike"),
        "other": setting("ward.points_other_ward_lookalike"),
        "pending": setting("ward.points_pending_review"),
        "unsure": setting("ward.points_unsure_decision"),
        "dob": setting("ward.points_estimated_dob"),
    }

    cards_by_admission: dict[int, BedCard] = {}
    for admission in here:
        alerts = []
        factors: list[SafetyFactor] = []
        for other, match in matches.get(admission.pk, []):
            same_ward = other.bed.ward_id == ward.pk
            alerts.append(
                LookAlikeAlert(
                    other=_summary(other.patient, today),
                    bed=other.bed.label,
                    ward=other.bed.ward.name,
                    doctor=str(other.doctor),
                    same_ward=same_ward,
                    match=match,
                )
            )
            factors.append(
                SafetyFactor(
                    key="same_ward_lookalike" if same_ward else "other_ward_lookalike",
                    label="Similar name on this ward" if same_ward else f"Similar name on {other.bed.ward.name}",
                    detail=f"{other.patient.full_name} ({other.patient.gnh_id}), bed {other.bed.label}: {match.reason.lower()}",
                    points=points["same"] if same_ward else points["other"],
                )
            )
        if pending.get(admission.patient_id):
            count = pending[admission.patient_id]
            factors.append(
                SafetyFactor(
                    "pending_review",
                    "Possible duplicate record awaiting review",
                    f"{count} match{'es' if count > 1 else ''} in the review queue with no decision recorded",
                    points["pending"],
                )
            )
        if unsure.get(admission.patient_id):
            factors.append(
                SafetyFactor(
                    "unsure_decision",
                    "Identity marked 'Not sure'",
                    "A reviewer could not confirm whether two records are the same person",
                    points["unsure"],
                )
            )
        if admission.patient.dob_is_estimated:
            factors.append(
                SafetyFactor(
                    "estimated_dob",
                    "Estimated date of birth",
                    "Age cannot be used on its own to tell this patient apart",
                    points["dob"],
                )
            )
        alerts.sort(key=lambda a: (not a.same_ward, a.bed))
        cards_by_admission[admission.pk] = BedCard(
            bed=admission.bed.label,
            admission_id=admission.pk,
            patient=_summary(admission.patient, today),
            doctor=str(admission.doctor),
            admitted_at=admission.admitted_at,
            diagnosis=(admission.diagnosis or "Not recorded") if shows_clinical else None,
            alerts=tuple(alerts),
            score=safety_score(factors),
            linked_records=linked.get(admission.patient_id, 0),
        )

    # Every bed is shown; empty beds stay visible so staff can match card to bed.
    occupied_by_bed: dict[int, BedCard] = {}
    for admission in here:
        occupied_by_bed.setdefault(admission.bed_id, cards_by_admission[admission.pk])
    cards = []
    for bed in Bed.objects.filter(ward=ward).order_by("label"):
        cards.append(occupied_by_bed.get(bed.pk) or BedCard(bed.label, None, None, "", None, None, (), None, 0))

    pairs = []
    seen: set[frozenset[int]] = set()
    for admission in here:
        for other, match in matches.get(admission.pk, []):
            key = frozenset({admission.pk, other.pk})
            if other.bed.ward_id != ward.pk or key in seen:
                continue
            seen.add(key)
            pairs.append(AlertPair(cards_by_admission[admission.pk], cards_by_admission[other.pk], match))

    bed_totals = defaultdict(int)
    for bed_ward in Bed.objects.values_list("ward_id", flat=True):
        bed_totals[bed_ward] += 1
    tabs = tuple(
        WardTab(w.pk, w.name, len({a.bed_id for a in by_ward.get(w.pk, [])}), bed_totals[w.pk], pair_counts[w.pk])
        for w in wards
    )

    occupied_cards = [c for c in cards if c.occupied]
    counts = {
        "beds": len(cards),
        "occupied": len(occupied_cards),
        "free": len(cards) - len(occupied_cards),
        "pairs": len(pairs),
        "red": sum(1 for c in occupied_cards if c.score and c.score.level == "red"),
        "amber": sum(1 for c in occupied_cards if c.score and c.score.level == "amber"),
        "green": sum(1 for c in occupied_cards if c.score and c.score.level == "green"),
        "amber_at": setting("ward.score_amber"),
        "red_at": setting("ward.score_red"),
    }

    return WardBoard(
        ward=ward,
        tabs=tabs,
        cards=tuple(cards),
        pairs=tuple(pairs),
        on_shift=tuple(on_shift(ward, now)),
        counts=counts,
        shows_clinical=shows_clinical,
        generated_at=now,
    )


def on_shift(ward: Ward, now: datetime) -> list[OnShift]:
    """Shifts running on this ward right now. An uncovered shift is shown, never hidden."""
    from staffing.models import Shift, ShiftStatus

    shifts = Shift.objects.filter(ward=ward, start__lte=now, end__gt=now).select_related("staff")
    people = []
    for shift in shifts:
        staff = shift.staff
        uncovered = shift.status == ShiftStatus.UNCOVERED or staff is None
        people.append(
            OnShift(
                name=staff.name if staff and not uncovered else "Uncovered shift",
                role=staff.get_role_display() if staff else "",
                start=shift.start,
                end=shift.end,
                uncovered=uncovered,
            )
        )
    people.sort(key=lambda p: (p.uncovered, p.role, p.name))
    return people
