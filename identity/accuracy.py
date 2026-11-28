"""Precision and recall of the resolver on planted duplicates — owner: Ian, page: Rich."""

import csv
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from core import settings_store
from identity.models import Band, Patient
from identity.resolver import PersonFields, _score_pair_with_thresholds

PLANTED_CSV = Path(__file__).resolve().parent / "data" / "planted_duplicates.csv"

KIND_LABELS: dict[str, str] = {
    "spelling": "Spelling variant",
    "order_swap": "Name order swap",
    "typo": "Typo",
    "married_name": "Married name",
    "initial": "Middle/first initial",
    "dropped_middle": "Dropped middle name",
    "new_phone": "Changed phone number",
    "no_id_estimated_dob": "No ID & estimated DOB",
}


@dataclass(frozen=True)
class AccuracyReport:
    true_positives: int
    false_positives: int
    false_negatives: int

    @property
    def precision(self) -> float:
        found = self.true_positives + self.false_positives
        return self.true_positives / found if found else 0.0

    @property
    def recall(self) -> float:
        actual = self.true_positives + self.false_negatives
        return self.true_positives / actual if actual else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return (2 * p * r / (p + r)) if (p + r) else 0.0

    @property
    def precision_pct(self) -> float:
        return round(self.precision * 100, 1)

    @property
    def recall_pct(self) -> float:
        return round(self.recall * 100, 1)

    @property
    def f1_pct(self) -> float:
        return round(self.f1 * 100, 1)


@dataclass(frozen=True)
class KindBreakdown:
    kind: str
    label: str
    total: int
    likely: int
    review: int
    missed: int

    @property
    def caught(self) -> int:
        return self.likely + self.review

    @property
    def caught_pct(self) -> int:
        return round(100 * self.caught / self.total) if self.total else 0


@dataclass(frozen=True)
class EvaluatedPair:
    gnh_id_a: str
    name_a: str
    gnh_id_b: str
    name_b: str
    kind: str
    kind_label: str
    score: int
    band: str
    band_label: str
    is_planted: bool
    reasons: tuple[tuple[int, str], ...]


@dataclass(frozen=True)
class AccuracyEvaluation:
    total_patients: int
    total_pairs_checked: int
    planted_count: int
    likely_threshold: int
    review_threshold: int
    likely_report: AccuracyReport
    combined_report: AccuracyReport
    true_negatives_likely: int
    true_negatives_combined: int
    by_kind: tuple[KindBreakdown, ...]
    planted_pairs: tuple[EvaluatedPair, ...]
    false_positive_pairs: tuple[EvaluatedPair, ...]
    csv_missing: bool = False


def precision_recall(predicted_pairs: set[frozenset[str]], true_pairs: set[frozenset[str]]) -> AccuracyReport:
    """Pairs are frozensets of two GNH IDs. predicted = pairs the resolver put in the LIKELY band."""
    return AccuracyReport(
        true_positives=len(predicted_pairs & true_pairs),
        false_positives=len(predicted_pairs - true_pairs),
        false_negatives=len(true_pairs - predicted_pairs),
    )


def load_planted_duplicates(csv_path: Path = PLANTED_CSV) -> tuple[dict[frozenset[str], str], bool]:
    """Return ({frozenset({gnh_a, gnh_b}): kind}, csv_missing)."""
    if not csv_path.exists():
        return {}, True
    pairs: dict[frozenset[str], str] = {}
    with csv_path.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            a = (row.get("gnh_id_a") or "").strip()
            b = (row.get("gnh_id_b") or "").strip()
            kind = (row.get("kind") or "other").strip()
            if a and b:
                pairs[frozenset((a, b))] = kind
    return pairs, False


def evaluate_resolver(
    *,
    likely_threshold: int | None = None,
    review_threshold: int | None = None,
    csv_path: Path = PLANTED_CSV,
) -> AccuracyEvaluation:
    """Run the live resolver against all Patients and score against planted_duplicates.csv."""
    likely_th = settings_store.get("resolver.band_likely") if likely_threshold is None else likely_threshold
    review_th = settings_store.get("resolver.band_review") if review_threshold is None else review_threshold

    planted_map, csv_missing = load_planted_duplicates(csv_path)
    patients = list(Patient.objects.all())
    by_gnh = {p.gnh_id: p for p in patients}
    # Only evaluate planted pairs whose both records exist in the current database.
    active_planted = {pair: kind for pair, kind in planted_map.items() if all(gid in by_gnh for gid in pair)}
    true_pairs = set(active_planted.keys())

    fields = [PersonFields.from_patient(p) for p in patients]
    n = len(patients)
    total_pairs = n * (n - 1) // 2

    predicted_likely: set[frozenset[str]] = set()
    predicted_combined: set[frozenset[str]] = set()
    evaluated_planted: list[EvaluatedPair] = []
    false_positives: list[EvaluatedPair] = []
    kind_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "likely": 0, "review": 0, "missed": 0})

    for i in range(n):
        pa = patients[i]
        fa = fields[i]
        for j in range(i + 1, n):
            pb = patients[j]
            key = frozenset((pa.gnh_id, pb.gnh_id))
            is_planted = key in active_planted
            result = _score_pair_with_thresholds(fa, fields[j], likely_th, review_th)

            if result.band == Band.LIKELY:
                predicted_likely.add(key)
                predicted_combined.add(key)
            elif result.band == Band.REVIEW:
                predicted_combined.add(key)

            if is_planted:
                kind = active_planted[key]
                bucket = kind_counts[kind]
                bucket["total"] += 1
                if result.band == Band.LIKELY:
                    bucket["likely"] += 1
                elif result.band == Band.REVIEW:
                    bucket["review"] += 1
                else:
                    bucket["missed"] += 1
                evaluated_planted.append(
                    EvaluatedPair(
                        gnh_id_a=pa.gnh_id,
                        name_a=pa.full_name,
                        gnh_id_b=pb.gnh_id,
                        name_b=pb.full_name,
                        kind=kind,
                        kind_label=KIND_LABELS.get(kind, kind.replace("_", " ").title()),
                        score=result.score,
                        band=result.band,
                        band_label=result.band.label,
                        is_planted=True,
                        reasons=tuple((fs.points, fs.note) for fs in result.reasons.values() if fs.points != 0),
                    )
                )
            elif result.band in (Band.LIKELY, Band.REVIEW):
                false_positives.append(
                    EvaluatedPair(
                        gnh_id_a=pa.gnh_id,
                        name_a=pa.full_name,
                        gnh_id_b=pb.gnh_id,
                        name_b=pb.full_name,
                        kind="non_duplicate",
                        kind_label="Different people (false alarm)",
                        score=result.score,
                        band=result.band,
                        band_label=result.band.label,
                        is_planted=False,
                        reasons=tuple((fs.points, fs.note) for fs in result.reasons.values() if fs.points != 0),
                    )
                )

    likely_report = precision_recall(predicted_likely, true_pairs)
    combined_report = precision_recall(predicted_combined, true_pairs)

    non_duplicate_total = max(0, total_pairs - len(true_pairs))
    tn_likely = max(0, non_duplicate_total - likely_report.false_positives)
    tn_combined = max(0, non_duplicate_total - combined_report.false_positives)

    by_kind = tuple(
        sorted(
            (
                KindBreakdown(
                    kind=k,
                    label=KIND_LABELS.get(k, k.replace("_", " ").title()),
                    total=c["total"],
                    likely=c["likely"],
                    review=c["review"],
                    missed=c["missed"],
                )
                for k, c in kind_counts.items()
            ),
            key=lambda item: (-item.total, item.label),
        )
    )

    evaluated_planted.sort(key=lambda item: (item.score, item.gnh_id_a))
    false_positives.sort(key=lambda item: (-item.score, item.gnh_id_a))

    return AccuracyEvaluation(
        total_patients=n,
        total_pairs_checked=total_pairs,
        planted_count=len(true_pairs),
        likely_threshold=likely_th,
        review_threshold=review_th,
        likely_report=likely_report,
        combined_report=combined_report,
        true_negatives_likely=tn_likely,
        true_negatives_combined=tn_combined,
        by_kind=by_kind,
        planted_pairs=tuple(evaluated_planted),
        false_positive_pairs=tuple(false_positives),
        csv_missing=csv_missing,
    )
