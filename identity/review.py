"""Review-queue decisions — owner: Delton.

Flag, never merge: a decision never edits or deletes a Patient. "Link" only gives the two records
the same PersonLink.person_key. Every decision is logged and can be reversed.

Person keys are always rebuilt from the active Link decisions (connected groups), so reversing one
link in a chain A–B–C splits exactly that link and nothing else.
"""

import uuid
from collections import defaultdict

from django.db import transaction
from django.utils import timezone

from core.audit import log
from identity.models import Decision, MatchCandidate, MatchDecision, PersonLink


def active_decision(candidate: MatchCandidate) -> MatchDecision | None:
    """The decision currently in force for a pair (at most one is unreversed)."""
    return candidate.decisions.filter(reversed_at__isnull=True).select_related("reviewer").first()


def _details(candidate: MatchCandidate) -> dict:
    return {
        "patient_a": candidate.patient_a.gnh_id,
        "patient_b": candidate.patient_b.gnh_id,
        "score": candidate.score,
        "band": candidate.band,
    }


@transaction.atomic
def decide(candidate: MatchCandidate, decision: str, reviewer, note: str = "") -> MatchDecision:
    """Record Link / Keep separate / Not sure. A previous decision on the same pair is reversed first."""
    if decision not in Decision.values:
        raise ValueError(f"Unknown decision {decision!r}")
    previous = active_decision(candidate)
    if previous is not None:
        _reverse(previous, reviewer, reason="replaced by a new decision")
    made = MatchDecision.objects.create(candidate=candidate, decision=decision, reviewer=reviewer, note=note.strip())
    rebuild_person_keys()
    log(
        reviewer,
        f"identity.review.{decision}",
        obj=candidate,
        decision_id=made.pk,
        note=made.note,
        **_details(candidate),
    )
    return made


@transaction.atomic
def reverse(decision: MatchDecision, user, reason: str = "") -> MatchDecision:
    """Undo a decision. The row stays (reversed_at is set); links are rebuilt without it."""
    if decision.reversed_at is not None:
        return decision
    _reverse(decision, user, reason=reason.strip())
    rebuild_person_keys()
    return decision


def _reverse(decision: MatchDecision, user, reason: str) -> None:
    decision.reversed_at = timezone.now()
    decision.save(update_fields=["reversed_at"])
    log(
        user,
        "identity.review.reversed",
        obj=decision.candidate,
        decision_id=decision.pk,
        reversed_decision=decision.decision,
        reason=reason,
        **_details(decision.candidate),
    )


def _find(parent: dict[int, int], x: int) -> int:
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


def rebuild_person_keys() -> None:
    """Recompute person keys from active Link decisions. Only rows that need a new key are touched.

    Records that were never part of any Link decision are left exactly as they are.
    """
    all_links = MatchDecision.objects.filter(decision=Decision.LINK).select_related("candidate")
    touched: set[int] = set()
    for d in all_links:
        touched.update((d.candidate.patient_a_id, d.candidate.patient_b_id))
    if not touched:
        return

    parent = {pid: pid for pid in touched}
    latest_link: dict[int, MatchDecision] = {}
    for d in all_links.filter(reversed_at__isnull=True).order_by("decided_at", "pk"):
        a, b = d.candidate.patient_a_id, d.candidate.patient_b_id
        ra, rb = _find(parent, a), _find(parent, b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
        latest_link[a] = latest_link[b] = d

    groups: dict[int, list[int]] = defaultdict(list)
    for pid in touched:
        groups[_find(parent, pid)].append(pid)

    links = {pl.patient_id: pl for pl in PersonLink.objects.filter(patient_id__in=touched)}
    for pid in touched - links.keys():  # defensive: every patient should have one
        links[pid] = PersonLink.objects.create(patient_id=pid)

    used: set[uuid.UUID] = set()
    for root in sorted(groups):
        members = sorted(groups[root])
        member_set = set(members)
        target = None
        for pid in members:  # keep an existing key if nobody outside the group shares it
            key = links[pid].person_key
            if key in used:
                continue
            outsiders = PersonLink.objects.filter(person_key=key).exclude(patient_id__in=member_set).exists()
            if not outsiders:
                target = key
                break
        target = target or uuid.uuid4()
        used.add(target)
        for pid in members:
            pl = links[pid]
            decision = latest_link.get(pid) if len(members) > 1 else None
            if pl.person_key != target or pl.decision_id != (decision.pk if decision else None):
                pl.person_key = target
                pl.decision = decision
                pl.save(update_fields=["person_key", "decision", "updated_at"])


def are_linked(candidate: MatchCandidate) -> bool:
    a = PersonLink.objects.filter(patient=candidate.patient_a).values_list("person_key", flat=True).first()
    b = PersonLink.objects.filter(patient=candidate.patient_b).values_list("person_key", flat=True).first()
    return a is not None and a == b
