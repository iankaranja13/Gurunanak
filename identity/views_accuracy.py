"""Accuracy page — owner: Rich. Shows identity.accuracy.evaluate() (Ian), which is the single source of truth.

The same function feeds `manage.py resolver_accuracy`, the README and the review queue's comparison rules,
so the numbers here always match theirs. This module only adds patient names for display.
"""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from core.permissions import role_required
from core.roles import Role
from identity.accuracy import GROUND_TRUTH_FILE, evaluate, ground_truth_pairs
from identity.models import Patient

ANSWER_FILE = GROUND_TRUTH_FILE  # module-level so tests can point it at a temporary file


def _with_names(rows: list[dict], names: dict[str, str]) -> list[dict]:
    return [r | {"a_name": names.get(r["a"], ""), "b_name": names.get(r["b"], "")} for r in rows]


def build_report() -> dict:
    truth = ground_truth_pairs(ANSWER_FILE)
    if truth is None:  # evaluate(None) would fall back to its own default file, so answer here
        return {
            "available": False,
            "message": f"No ground truth yet: {ANSWER_FILE.name} is written by the seed (Delton).",
        }
    report = evaluate(truth)
    if not report.get("available"):
        return report
    ids = {
        gid
        for view in ("strict", "lenient")
        for kind in ("false_positives", "false_negatives")
        for row in report[view][kind]
        for gid in (row["a"], row["b"])
    }
    names = {p.gnh_id: p.full_name for p in Patient.objects.filter(gnh_id__in=ids)}
    for view in ("strict", "lenient"):
        for kind in ("false_positives", "false_negatives"):
            report[view][kind] = _with_names(report[view][kind], names)
    report["patients"] = Patient.objects.count()
    return report


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.DOCTOR, Role.LAB, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN)
def accuracy(request: HttpRequest) -> HttpResponse:
    return render(request, "identity/accuracy.html", {"r": build_report()})
