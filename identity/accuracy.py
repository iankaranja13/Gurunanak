"""Precision and recall of the resolver on planted duplicates — owner: Ian, page: Rich."""

from dataclasses import dataclass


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


def precision_recall(predicted_pairs: set[frozenset[str]], true_pairs: set[frozenset[str]]) -> AccuracyReport:
    """Pairs are frozensets of two GNH IDs. predicted = pairs the resolver put in the LIKELY band."""
    return AccuracyReport(
        true_positives=len(predicted_pairs & true_pairs),
        false_positives=len(predicted_pairs - true_pairs),
        false_negatives=len(true_pairs - predicted_pairs),
    )
