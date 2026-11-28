"""Precision and recall of the resolver on planted duplicates — owner: Ian, page: Rich.

Ground truth comes from Delton's seed: identity/data/planted_duplicates.csv, one known duplicate per row with the two
GNH IDs in the first two columns (header row allowed; lines starting with # ignored). Answers are never hardcoded here.

Honesty rules: thresholds are NOT tuned on these answers. A fixed, deterministic hold-out (every pair whose sorted
IDs hash into bucket 0 of 5) is reported separately so we can show the numbers on pairs nobody looked at.
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

GROUND_TRUTH_FILE = Path(__file__).resolve().parent / "data" / "planted_duplicates.csv"
GNH_RE = re.compile(r"GNH-\d{4}-\d{4,}")
HOLDOUT_BUCKETS = 5  # 1 in 5 planted pairs is held out from any tuning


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
        return 2 * p * r / (p + r) if p + r else 0.0

    def as_dict(self) -> dict:
        return {
            "precision": round(self.precision, 3),
            "recall": round(self.recall, 3),
            "f1": round(self.f1, 3),
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
        }


def precision_recall(predicted_pairs: set[frozenset[str]], true_pairs: set[frozenset[str]]) -> AccuracyReport:
    """Pairs are frozensets of two GNH IDs. predicted = pairs the resolver flagged."""
    return AccuracyReport(
        true_positives=len(predicted_pairs & true_pairs),
        false_positives=len(predicted_pairs - true_pairs),
        false_negatives=len(true_pairs - predicted_pairs),
    )


def ground_truth_pairs(path: Path = GROUND_TRUTH_FILE) -> set[frozenset[str]] | None:
    """Planted duplicate pairs from Delton's file, or None if the seed hasn't written it yet."""
    if not path.exists():
        return None
    pairs: set[frozenset[str]] = set()
    with path.open(encoding="utf-8") as fh:
        for row in csv.reader(line for line in fh if line.strip() and not line.lstrip().startswith("#")):
            ids = [c.strip() for c in row if GNH_RE.fullmatch(c.strip())]
            if len(ids) >= 2:
                pairs.add(frozenset(ids[:2]))
    return pairs


def is_holdout(pair: frozenset[str]) -> bool:
    key = "|".join(sorted(pair)).encode()
    return int(hashlib.sha256(key).hexdigest(), 16) % HOLDOUT_BUCKETS == 0


def _pair_detail(pair: frozenset[str], scored: dict) -> dict:
    a, b = sorted(pair)
    result = scored.get(pair)
    if result is None:
        return {
            "a": a,
            "b": b,
            "score": None,
            "band": None,
            "reasons": "never compared (no shared phone, ID, name or birth date)",
        }
    return {"a": a, "b": b, "score": result.score, "band": str(result.band), "reasons": result.summary}


def evaluate(true_pairs: set[frozenset[str]] | None = None) -> dict:
    """Score the whole Patient table and compare with the planted answers. JSON-friendly. Read-only.

    Two views: strict = only 'likely same person' counts as flagged; lenient = 'needs review' or above.
    Each is reported on all planted pairs, the tuning set and the hold-out set.
    """
    from identity.models import Band
    from identity.resolver import ASSUMPTIONS, _thresholds, score_all_pairs

    if true_pairs is None:
        true_pairs = ground_truth_pairs()
    if true_pairs is None:
        return {
            "available": False,
            "message": "No ground truth yet: identity/data/planted_duplicates.csv is written by the seed (Delton).",
        }

    scored = {frozenset((a.gnh_id, b.gnh_id)): r for a, b, r in score_all_pairs()}
    per_band = {str(b): 0 for b in (Band.LIKELY, Band.REVIEW, Band.DIFFERENT)}
    for r in scored.values():
        per_band[str(r.band)] += 1

    holdout = {p for p in true_pairs if is_holdout(p)}
    views = {
        "strict": {p for p, r in scored.items() if r.band == Band.LIKELY},
        "lenient": {p for p, r in scored.items() if r.band in (Band.LIKELY, Band.REVIEW)},
    }
    out: dict = {
        "available": True,
        "planted_pairs": len(true_pairs),
        "holdout_pairs": len(holdout),
        "pairs_compared": len(scored),
        "per_band_counts": per_band,
        "thresholds": dict(zip(("likely", "review"), _thresholds(), strict=True)),
        "weights": ASSUMPTIONS["weights"],
        "note": "Thresholds are assumptions and were not tuned on these answers. Hold-out pairs are 1 in 5, fixed.",
    }
    for name, predicted in views.items():
        tuning_truth = true_pairs - holdout
        # A false positive involves no planted pair, so it counts in the overall and tuning views only.
        out[name] = {
            "all": precision_recall(predicted, true_pairs).as_dict(),
            "tuning": precision_recall(predicted - holdout, tuning_truth).as_dict(),
            # Hold-out: recall only (precision is meaningless on a set that contains only true pairs).
            "holdout": {
                "recall": round(precision_recall(predicted, holdout).recall, 3) if holdout else None,
                "found": len(predicted & holdout),
                "missed": len(holdout - predicted),
            },
            "false_positives": [_pair_detail(p, scored) for p in sorted(predicted - true_pairs, key=sorted)],
            "false_negatives": [_pair_detail(p, scored) for p in sorted(true_pairs - predicted, key=sorted)],
        }
    return out
