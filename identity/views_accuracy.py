"""Accuracy page — owner: Rich. Precision and recall of the resolver on planted duplicates.

Known answers come from identity/data/planted_duplicates.csv (written by Delton's seed):
    gnh_a,gnh_b
    GNH-2026-0007,GNH-2026-0093
Predictions: every pair of patients is scored with identity.resolver.score_pair().
"""

import csv
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from core.permissions import role_required
from core.roles import Role
from identity.accuracy import AccuracyReport, precision_recall
from identity.models import Band, Patient
from identity.resolver import MatchResult, PersonFields, score_pair

PLANTED_FILE = Path(__file__).resolve().parent / "data" / "planted_duplicates.csv"
Pair = frozenset[str]


@dataclass(frozen=True)
class PairRow:
    a: Patient
    b: Patient
    result: MatchResult | None  # None = never scored above "different"


@dataclass
class Evaluation:
    status: str  # "ok" | "no_truth" | "resolver_not_ready"
    patients: int = 0
    pairs_scored: int = 0
    true_pairs: int = 0
    likely: AccuracyReport | None = None  # LIKELY band only (what the contract calls "predicted")
    flagged: AccuracyReport | None = None  # LIKELY + REVIEW: shown to a human either way
    false_alarms: list[PairRow] = field(default_factory=list)
    missed: list[PairRow] = field(default_factory=list)
    in_review: list[PairRow] = field(default_factory=list)  # true pairs that land in "needs review"


def load_true_pairs(path: Path = PLANTED_FILE) -> set[Pair] | None:
    if not path.exists():
        return None
    with path.open(newline="") as fh:
        rows = csv.DictReader(line for line in fh if not line.startswith("#"))
        return {frozenset((r["gnh_a"].strip(), r["gnh_b"].strip())) for r in rows if r.get("gnh_a") and r.get("gnh_b")}


def evaluate(path: Path = PLANTED_FILE) -> Evaluation:
    truth = load_true_pairs(path)
    if truth is None:
        return Evaluation(status="no_truth")
    patients = {p.gnh_id: p for p in Patient.objects.all()}
    fields = {gid: PersonFields.from_patient(p) for gid, p in patients.items()}
    results: dict[Pair, MatchResult] = {}
    try:
        for a, b in combinations(sorted(fields), 2):
            result = score_pair(fields[a], fields[b])
            if result.band != Band.DIFFERENT:
                results[frozenset((a, b))] = result
    except NotImplementedError:
        return Evaluation(status="resolver_not_ready", patients=len(patients), true_pairs=len(truth))

    likely = {pair for pair, r in results.items() if r.band == Band.LIKELY}
    flagged = set(results)

    def rows(pairs: set[Pair]) -> list[PairRow]:
        out = []
        for pair in pairs:
            a, b = sorted(pair)
            if a in patients and b in patients:
                out.append(PairRow(patients[a], patients[b], results.get(pair)))
        return sorted(out, key=lambda r: -(r.result.score if r.result else 0))

    n = len(patients)
    return Evaluation(
        status="ok",
        patients=n,
        pairs_scored=n * (n - 1) // 2,
        true_pairs=len(truth),
        likely=precision_recall(likely, truth),
        flagged=precision_recall(flagged, truth),
        false_alarms=rows(likely - truth),
        missed=rows(truth - flagged),
        in_review=rows((flagged - likely) & truth),
    )


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.DOCTOR, Role.LAB, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN)
def accuracy(request: HttpRequest) -> HttpResponse:
    return render(request, "identity/accuracy.html", {"ev": evaluate()})
