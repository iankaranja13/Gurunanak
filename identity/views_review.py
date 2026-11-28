"""Review queue — owner: Delton.

Problem 1: side-by-side records, "why we matched" with points per field, and Link / Keep separate /
Not sure. Nothing is merged or deleted; every decision is logged and can be reversed.
No clinical data is shown here (supervisors and admins use this screen too).
"""

from django.contrib import messages
from django.db.models import Exists, OuterRef
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.models import AuditLog
from core.permissions import role_required
from core.roles import Role
from identity import review
from identity.models import Band, Decision, MatchCandidate, MatchDecision

REVIEWERS = (Role.SUPERVISOR, Role.DOCTOR, Role.NURSE, Role.ADMIN)

# Rows of the side-by-side table: (label, attribute on Patient, key in MatchCandidate.reasons or None).
COMPARE_ROWS = [
    ("Name", "full_name", "name"),
    ("Date of birth", "date_of_birth", "dob"),
    ("Sex", "get_sex_display", "sex"),
    ("Phone", "phone", "phone"),
    ("National ID", "national_id", "national_id"),
    ("Next of kin", "next_of_kin_name", None),
    ("Next of kin phone", "next_of_kin_phone", None),
    ("Registered", "created_at", None),
]
REASON_KEYS = ("name", "dob", "phone", "national_id", "sex")

TABS = {
    "open": "Open",
    "decided": "Decided",
    "all": "All",
}

DECISION_STYLE = {
    Decision.LINK: "bg-emerald-50 text-emerald-800 border-emerald-200",
    Decision.KEEP_SEPARATE: "bg-slate-100 text-slate-700 border-slate-300",
    Decision.NOT_SURE: "bg-amber-50 text-amber-800 border-amber-200",
}


def format_phone(value: str) -> str:
    """2547xxxxxxxx → +254 7xx xxx xxx, for reading aloud on the phone."""
    if len(value or "") == 12 and value.startswith("254"):
        return f"+254 {value[3:6]} {value[6:9]} {value[9:]}"
    return value or ""


def _field_value(patient, attr: str):
    value = getattr(patient, attr)
    value = value() if callable(value) else value
    if attr in ("phone", "next_of_kin_phone"):
        return format_phone(value)
    if attr == "date_of_birth" and value and patient.dob_is_estimated:
        return f"{value:%d %b %Y} (estimated)"
    if attr == "date_of_birth" and value:
        return f"{value:%d %b %Y}"
    if attr == "created_at" and value:
        return f"{value:%d %b %Y}"
    return value


def _queue(tab: str, band: str):
    active = MatchDecision.objects.filter(candidate=OuterRef("pk"), reversed_at__isnull=True)
    settled = active.exclude(decision=Decision.NOT_SURE)
    qs = (
        MatchCandidate.objects.exclude(band=Band.DIFFERENT)
        .select_related("patient_a", "patient_b")
        .annotate(is_settled=Exists(settled))
    )
    if tab == "open":
        qs = qs.filter(is_settled=False)
    elif tab == "decided":
        qs = qs.filter(Exists(active))
    if band in (Band.LIKELY, Band.REVIEW):
        qs = qs.filter(band=band)
    return qs.order_by("-score", "pk")


@role_required(*REVIEWERS)
def review_queue(request: HttpRequest) -> HttpResponse:
    tab = request.GET.get("tab", "open")
    tab = tab if tab in TABS else "open"
    band = request.GET.get("band", "")
    candidates = list(_queue(tab, band)[:200])

    current = {
        d.candidate_id: d
        for d in MatchDecision.objects.filter(
            candidate__in=[c.pk for c in candidates], reversed_at__isnull=True
        ).select_related("reviewer")
    }
    rows = [
        {
            "candidate": c,
            "decision": current.get(c.pk),
            "top_reasons": _top_reasons(c.reasons),
        }
        for c in candidates
    ]
    counts = {
        "open": _queue("open", "").count(),
        "decided": _queue("decided", "").count(),
        "all": _queue("all", "").count(),
    }
    recent = AuditLog.objects.filter(action__startswith="identity.review.").select_related("who")[:8]
    context = {
        "rows": rows,
        "tab": tab,
        "tabs": TABS,
        "band": band,
        "counts": counts,
        "recent": recent,
        "decision_style": DECISION_STYLE,
    }
    return render(request, "identity/review_queue.html", context)


def _top_reasons(reasons: dict) -> list[str]:
    """Up to three human reasons with the most points, e.g. ["same phone", "same date of birth"]."""
    items = [(v.get("points", 0), v.get("note", "")) for v in (reasons or {}).values() if isinstance(v, dict)]
    return [note for points, note in sorted(items, reverse=True) if points > 0 and note][:3]


def _reason_rows(reasons: dict) -> list[dict]:
    rows = []
    for key in REASON_KEYS:
        value = (reasons or {}).get(key)
        if isinstance(value, dict):
            rows.append({"key": key, "points": value.get("points", 0), "note": value.get("note", "")})
    for key, value in (reasons or {}).items():  # anything extra the resolver explains
        if key not in REASON_KEYS and isinstance(value, dict):
            rows.append({"key": key, "points": value.get("points", 0), "note": value.get("note", "")})
    return rows


@role_required(*REVIEWERS)
def review_detail(request: HttpRequest, pk: int) -> HttpResponse:
    candidate = get_object_or_404(MatchCandidate.objects.select_related("patient_a", "patient_b"), pk=pk)
    a, b = candidate.patient_a, candidate.patient_b
    reasons = candidate.reasons or {}

    compare = []
    for label, attr, reason_key in COMPARE_ROWS:
        va, vb = _field_value(a, attr), _field_value(b, attr)
        reason = reasons.get(reason_key) if reason_key else None
        compare.append(
            {
                "label": label,
                "a": va,
                "b": vb,
                "same": bool(va) and va == vb,
                "points": reason.get("points") if isinstance(reason, dict) else None,
                "note": reason.get("note", "") if isinstance(reason, dict) else "",
            }
        )

    history = candidate.decisions.select_related("reviewer").order_by("-decided_at", "-pk")
    audit = AuditLog.objects.filter(object_type=MatchCandidate._meta.label, object_id=str(candidate.pk)).select_related(
        "who"
    )
    next_open = _queue("open", "").exclude(pk=candidate.pk).first()
    context = {
        "candidate": candidate,
        "a": a,
        "b": b,
        "compare": compare,
        "reason_rows": _reason_rows(reasons),
        "current": review.active_decision(candidate),
        "linked": review.are_linked(candidate),
        "history": history,
        "audit": audit,
        "decisions": Decision.choices,
        "decision_style": DECISION_STYLE,
        "next_open": next_open,
    }
    return render(request, "identity/review_detail.html", context)


@require_POST
@role_required(*REVIEWERS)
def review_decide(request: HttpRequest, pk: int) -> HttpResponse:
    candidate = get_object_or_404(MatchCandidate, pk=pk)
    choice = request.POST.get("decision", "")
    if choice not in Decision.values:
        messages.error(request, "Choose Link, Keep separate or Not sure.")
        return redirect("identity:review_detail", pk=pk)
    made = review.decide(candidate, choice, request.user, note=request.POST.get("note", ""))
    messages.success(request, f"Saved: {made.get_decision_display()}. You can undo this below.")
    if request.POST.get("then") == "next":
        nxt = _queue("open", "").first()
        if nxt is not None:
            return redirect("identity:review_detail", pk=nxt.pk)
        return redirect("identity:review_queue")
    return redirect("identity:review_detail", pk=pk)


@require_POST
@role_required(*REVIEWERS)
def review_reverse(request: HttpRequest, pk: int) -> HttpResponse:
    decision = get_object_or_404(MatchDecision, pk=pk)
    if decision.reversed_at is None:
        review.reverse(decision, request.user, reason=request.POST.get("reason", ""))
        messages.success(request, f"Reversed: {decision.get_decision_display()}. The pair is open again.")
    return redirect("identity:review_detail", pk=decision.candidate_id)
