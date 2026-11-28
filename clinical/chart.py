"""Patient chart data — owner: Mike.

One page per person across every linked record (identity.services.linked_records). Read-only.

Rules this module keeps:
- Every timeline entry carries its source ("Lab order #104") and a link to that source record.
- Test names are shown in standard form with the original as typed (clinical.terms).
- Open items are listed, never resolved here, and worded "…, please verify". Nothing is inferred:
  a lab result counts as reviewed only when a 'reviewed' status event exists, and a note counts as
  signed only when its status is 'signed'.
"""

from dataclasses import dataclass, field
from datetime import datetime

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from clinical.models import Admission, ClinicalNote, LabOrder, LabStep, NoteStatus, Visit
from clinical.terms import StandardTerm, TermGroup, group_terms, term_for_order
from clinical.ward import age_text, identity_flags
from identity.models import Patient
from identity.services import linked_records

# Kinds of source record. The slug is used in the source URL: /clinical/chart/source/<kind>/<pk>/
SOURCE_KINDS = {
    "admission": "Admission",
    "visit": "Visit",
    "note": "Clinical note",
    "lab-order": "Lab order",
}


@dataclass(frozen=True)
class Source:
    kind: str  # key of SOURCE_KINDS
    pk: int
    record_gnh_id: str  # which linked patient record the source belongs to

    @property
    def label(self) -> str:
        return f"{SOURCE_KINDS[self.kind]} #{self.pk}"

    @property
    def url(self) -> str:
        return reverse("clinical:chart_source", args=[self.kind, self.pk])


@dataclass(frozen=True)
class OpenItem:
    text: str  # rendered through partials/please_verify.html → "<text>, please verify"
    source: Source | None
    anchor: str  # id of the timeline entry it belongs to ("" for identity items)


@dataclass(frozen=True)
class TimelineEntry:
    anchor: str  # unique HTML id, e.g. "lab-order-104"
    when: datetime
    kind: str  # admission | discharge | visit | note | lab_order | lab_result
    icon: str  # lucide icon name
    title: str
    subtitle: str
    status: str  # badge text
    status_tone: str  # neutral | info | success | warning
    source: Source
    term: StandardTerm | None = None
    body: str = ""  # clinical text: diagnosis, note text, result
    sections: tuple[tuple[str, str], ...] = ()  # note sections in order
    open_items: tuple[OpenItem, ...] = ()
    extra_sources: tuple[Source, ...] = ()  # e.g. a note's parent visit


@dataclass(frozen=True)
class LinkedRecord:
    pk: int
    gnh_id: str
    name: str
    is_primary: bool
    created_at: datetime


@dataclass(frozen=True)
class Chart:
    patient: Patient
    age: str
    records: tuple[LinkedRecord, ...]
    timeline: tuple[TimelineEntry, ...]
    open_items: tuple[OpenItem, ...]
    tests: tuple[TermGroup, ...]
    current_admission: Admission | None
    counts: dict = field(default_factory=dict)


STEP_TONES = {
    LabStep.ORDERED: "neutral",
    LabStep.COLLECTED: "info",
    LabStep.PROCESSING: "info",
    LabStep.READY: "warning",
    LabStep.REVIEWED: "success",
}

SECTION_ORDER = ["complaint", "history", "examination", "plan"]


def _note_sections(sections: dict) -> tuple[tuple[str, str], ...]:
    if not isinstance(sections, dict):
        return ()
    keys = [k for k in SECTION_ORDER if k in sections] + [k for k in sections if k not in SECTION_ORDER]
    return tuple((k.replace("_", " ").capitalize(), str(sections[k])) for k in keys if str(sections[k]).strip())


def build_chart(patient: Patient, *, now: datetime | None = None) -> Chart:
    """Aggregate every linked record into one newest-first timeline with provenance on every line."""
    now = now or timezone.now()
    # Reload so a cached PersonLink can never point at an old person key.
    patient = Patient.objects.select_related("person_link").get(pk=patient.pk)
    records = linked_records(patient)
    if patient.pk not in {p.pk for p in records}:
        records.append(patient)
    records = sorted(records, key=lambda p: (p.pk != patient.pk, p.created_at, p.pk))
    gnh = {p.pk: p.gnh_id for p in records}
    ids = set(gnh)
    entries: list[TimelineEntry] = []
    open_items: list[OpenItem] = []

    admissions = list(Admission.objects.filter(patient_id__in=ids).select_related("bed__ward", "doctor"))
    for adm in admissions:
        source = Source("admission", adm.pk, gnh[adm.patient_id])
        where = f"{adm.bed.ward.name}, bed {adm.bed.label}"
        entries.append(
            TimelineEntry(
                anchor=f"admission-{adm.pk}",
                when=adm.admitted_at,
                kind="admission",
                icon="bed-double",
                title=f"Admitted to {where}",
                subtitle=f"Doctor: {adm.doctor}",
                status="Current admission" if adm.discharged_at is None else "Discharged",
                status_tone="info" if adm.discharged_at is None else "neutral",
                source=source,
                body=adm.diagnosis,
            )
        )
        if adm.discharged_at:
            entries.append(
                TimelineEntry(
                    anchor=f"discharge-{adm.pk}",
                    when=adm.discharged_at,
                    kind="discharge",
                    icon="door-open",
                    title=f"Discharged from {where}",
                    subtitle=f"Doctor: {adm.doctor}",
                    status="Discharged",
                    status_tone="neutral",
                    source=source,
                )
            )

    visits = list(Visit.objects.filter(patient_id__in=ids).select_related("clinic", "clinician"))
    for visit in visits:
        entries.append(
            TimelineEntry(
                anchor=f"visit-{visit.pk}",
                when=visit.time,
                kind="visit",
                icon="stethoscope",
                title=f"Visit: {visit.clinic.name}",
                subtitle=f"Clinician: {visit.clinician}",
                status="Visit",
                status_tone="neutral",
                source=Source("visit", visit.pk, gnh[visit.patient_id]),
            )
        )

    notes = ClinicalNote.objects.filter(visit__patient_id__in=ids).select_related("visit__clinic", "signed_by")
    for note in notes:
        source = Source("note", note.pk, gnh[note.visit.patient_id])
        signed = note.status == NoteStatus.SIGNED
        items = ()
        if not signed:
            items = (OpenItem("Note not signed", source, f"note-{note.pk}"),)
        entries.append(
            TimelineEntry(
                anchor=f"note-{note.pk}",
                when=note.created_at,
                kind="note",
                icon="notebook-pen",
                title=f"Clinical note: {note.visit.clinic.name}",
                subtitle=f"Signed by {note.signed_by}" if signed and note.signed_by else "Draft, not signed",
                status="Signed" if signed else "Draft",
                status_tone="success" if signed else "warning",
                source=source,
                body="" if note.sections else note.raw_text,
                sections=_note_sections(note.sections),
                open_items=items,
                extra_sources=(Source("visit", note.visit_id, gnh[note.visit.patient_id]),),
            )
        )
        open_items.extend(items)

    orders = list(
        LabOrder.objects.filter(patient_id__in=ids).select_related("service", "ordered_by").prefetch_related("events")
    )
    for order in orders:
        source = Source("lab-order", order.pk, gnh[order.patient_id])
        term = term_for_order(order)
        events = sorted(order.events.all(), key=lambda e: (e.time, e.pk))
        steps = {e.step for e in events}
        latest = events[-1] if events else None
        step = LabStep(latest.step) if latest else LabStep.ORDERED
        entries.append(
            TimelineEntry(
                anchor=f"lab-order-{order.pk}",
                when=order.ordered_at,
                kind="lab_order",
                icon="flask-conical",
                title=f"Lab order: {term.standard_name}",
                subtitle=f"Ordered by {order.ordered_by}",
                status=step.label,
                status_tone=STEP_TONES[step],
                source=source,
                term=term,
            )
        )
        ready = next((e for e in events if e.step == LabStep.READY), None)
        if ready or order.result:
            reviewed = LabStep.REVIEWED in steps
            items = ()
            if not reviewed:
                items = (OpenItem("Result ready, no review recorded", source, f"lab-result-{order.pk}"),)
            entries.append(
                TimelineEntry(
                    anchor=f"lab-result-{order.pk}",
                    when=ready.time if ready else order.ordered_at,
                    kind="lab_result",
                    icon="file-check-2" if reviewed else "file-clock",
                    title=f"Result: {term.standard_name}",
                    subtitle="Reviewed" if reviewed else "No review recorded",
                    status="Reviewed" if reviewed else "Awaiting review",
                    status_tone="success" if reviewed else "warning",
                    source=source,
                    term=term,
                    body=order.result or "Result marked ready; no result text recorded in this order.",
                    open_items=items,
                )
            )
            open_items.extend(items)

    # Identity: possible duplicates of this person still waiting for a decision.
    pending, unsure = identity_flags(ids)
    for pid in sorted(ids):
        if pending.get(pid):
            n = pending[pid]
            open_items.append(
                OpenItem(f"{gnh[pid]}: {n} possible duplicate{'s' if n > 1 else ''} not yet reviewed", None, "")
            )
        if unsure.get(pid):
            open_items.append(OpenItem(f"{gnh[pid]}: identity marked 'Not sure'", None, ""))

    kind_rank = {"discharge": 0, "lab_result": 1, "note": 2, "lab_order": 3, "visit": 4, "admission": 5}
    entries.sort(key=lambda e: (e.when, -kind_rank.get(e.kind, 9), e.source.pk), reverse=True)

    current = next(
        (a for a in sorted(admissions, key=lambda a: a.admitted_at, reverse=True) if a.discharged_at is None), None
    )
    record_rows = tuple(LinkedRecord(p.pk, p.gnh_id, p.full_name, p.pk == patient.pk, p.created_at) for p in records)
    return Chart(
        patient=patient,
        age=age_text(patient.date_of_birth, patient.dob_is_estimated, timezone.localdate(now)),
        records=record_rows,
        timeline=tuple(entries),
        open_items=tuple(open_items),
        tests=tuple(group_terms(term_for_order(o) for o in orders)),
        current_admission=current,
        counts={
            "admissions": len(admissions),
            "visits": len(visits),
            "lab_orders": len(orders),
            "open_items": len(open_items),
        },
    )


def search_patients(query: str, limit: int = 20) -> list[Patient]:
    """Chart search by GNH ID, name or phone. Clinical roles only (the view enforces it)."""
    from identity.resolver import normalise_phone

    query = (query or "").strip()
    if len(query) < 2:
        return []
    filters = Q(gnh_id__icontains=query)
    terms = query.split()
    name_q = Q()
    for term in terms:
        name_q &= Q(first_name__icontains=term) | Q(middle_name__icontains=term) | Q(last_name__icontains=term)
    filters |= name_q
    phone = normalise_phone(query)
    if phone:
        filters |= Q(phone=phone)
    return list(Patient.objects.filter(filters).order_by("last_name", "first_name")[:limit])
