"""identity accuracy views — owner: Rich.

Evaluates identity.resolver against identity/data/planted_duplicates.csv using
identity.accuracy.precision_recall(). Strictly non-clinical: every role can view this screen.
"""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from core import settings_store
from core.permissions import role_required
from core.roles import Role
from identity.accuracy import evaluate_resolver
from identity.models import Band


def _parse_threshold(raw: str | None, default: int) -> int:
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(0, min(100, value))


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.DOCTOR, Role.LAB, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN)
def accuracy(request: HttpRequest) -> HttpResponse:
    default_likely = settings_store.get("resolver.band_likely")
    default_review = settings_store.get("resolver.band_review")

    likely_th = _parse_threshold(request.GET.get("likely"), default_likely)
    review_th = _parse_threshold(request.GET.get("review"), default_review)
    if review_th > likely_th:
        review_th = likely_th

    band_filter = (request.GET.get("filter") or "all").strip()
    kind_filter = (request.GET.get("kind") or "").strip()

    evaluation = evaluate_resolver(likely_threshold=likely_th, review_threshold=review_th)

    if band_filter == "fp":
        rows = list(evaluation.false_positive_pairs)
    else:
        rows = list(evaluation.planted_pairs)
        if band_filter == "likely":
            rows = [r for r in rows if r.band == Band.LIKELY]
        elif band_filter == "review":
            rows = [r for r in rows if r.band == Band.REVIEW]
        elif band_filter == "missed":
            rows = [r for r in rows if r.band == Band.DIFFERENT]

    if kind_filter:
        rows = [r for r in rows if r.kind == kind_filter]

    context = {
        "eval": evaluation,
        "rows": rows,
        "review_only_count": evaluation.combined_report.true_positives - evaluation.likely_report.true_positives,
        "band_filter": band_filter,
        "kind_filter": kind_filter,
        "default_likely": default_likely,
        "default_review": default_review,
        "is_simulated": (likely_th != default_likely or review_th != default_review),
    }

    if request.headers.get("HX-Request"):
        return render(request, "identity/_accuracy_results.html", context)
    return render(request, "identity/accuracy.html", context)
