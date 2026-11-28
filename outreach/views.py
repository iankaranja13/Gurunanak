"""outreach views. Keep views thin: logic goes in services.py."""

from django.contrib import messages
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import settings_store
from core.permissions import role_required
from core.roles import Role
from outreach.forms import FollowUpAttemptForm
from outreach.models import FollowUp, FollowUpStatus, Outcome
from outreach.services import escalation_reason, record_follow_up_attempt, resolve_escalation, summarize_follow_ups

STATUS_ORDER = {
    FollowUpStatus.ESCALATED: 0,
    FollowUpStatus.DUE: 1,
    FollowUpStatus.DONE: 2,
}


def _follow_ups_context(request: HttpRequest) -> dict:
    tab = (request.GET.get("tab") or request.POST.get("tab") or "all").strip()
    query = (request.GET.get("q") or request.POST.get("q") or "").strip()
    today = timezone.localdate()
    max_attempts = int(settings_store.get("followup.max_attempts"))

    base_qs = (
        FollowUp.objects.select_related("patient", "admission__bed__ward", "next_clinic", "doctor")
        .prefetch_related("attempts__staff")
    )
    all_follow_ups = list(base_qs)
    summary = summarize_follow_ups(all_follow_ups, today=today)

    filtered_qs = base_qs
    if tab in FollowUpStatus.values:
        filtered_qs = filtered_qs.filter(status=tab)
    if query:
        filtered_qs = filtered_qs.filter(
            Q(patient__first_name__icontains=query)
            | Q(patient__middle_name__icontains=query)
            | Q(patient__last_name__icontains=query)
            | Q(patient__gnh_id__icontains=query)
            | Q(patient__phone__icontains=query)
        )

    items = []
    for fu in filtered_qs:
        attempts = list(fu.attempts.all())
        no_answer_count = sum(1 for a in attempts if a.outcome == Outcome.NO_ANSWER)
        items.append(
            {
                "follow_up": fu,
                "attempts": attempts,
                "no_answer_count": no_answer_count,
                "is_overdue": fu.status == FollowUpStatus.DUE and fu.due_date < today,
                "escalation_reason": (
                    escalation_reason(fu, attempts, max_attempts) if fu.status == FollowUpStatus.ESCALATED else ""
                ),
            }
        )

    items.sort(key=lambda item: (STATUS_ORDER.get(item["follow_up"].status, 9), item["follow_up"].due_date))

    return {
        "summary": summary,
        "items": items,
        "tab": tab,
        "query": query,
        "today": today,
        "outcomes": Outcome.choices,
        "ratings": [1, 2, 3, 4, 5],
    }


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.SUPERVISOR, Role.ADMIN)
def camps(request: HttpRequest) -> HttpResponse:
    # Owner: Rich. Replace this placeholder with the real screen.
    from core.placeholder import placeholder

    return placeholder(
        request,
        title="Health camps",
        owner="Rich",
        problem="Problem 5 — lost after the health camp",
        todo=[
            "Camps, participants, referrals",
            "Link referral to patient via identity.resolver",
            "Status booked / waiting / unreachable and a call list",
        ],
    )


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.SUPERVISOR, Role.ADMIN)
def follow_ups(request: HttpRequest) -> HttpResponse:
    """Discharge follow-up call queue, escalation list, and call logging."""
    context = _follow_ups_context(request)
    if request.headers.get("HX-Request"):
        return render(request, "outreach/_follow_up_list.html", context)
    return render(request, "outreach/follow_ups.html", context)


@require_POST
@role_required(Role.RECEPTIONIST, Role.NURSE, Role.SUPERVISOR, Role.ADMIN)
def follow_up_attempt(request: HttpRequest, pk: int) -> HttpResponse:
    """Log a follow-up call attempt with outcome and optional 1-5 service rating."""
    follow_up = get_object_or_404(FollowUp.objects.select_related("patient"), pk=pk)
    form = FollowUpAttemptForm(request.POST)
    if form.is_valid():
        attempt, updated = record_follow_up_attempt(
            follow_up,
            staff=request.user,
            outcome=form.cleaned_data["outcome"],
            service_rating=form.cleaned_data.get("service_rating"),
            note=form.cleaned_data.get("note", ""),
        )
        if updated.status == FollowUpStatus.ESCALATED:
            messages.warning(
                request,
                f"{follow_up.patient.full_name} ({follow_up.patient.gnh_id}) escalated — please verify.",
            )
        else:
            messages.success(
                request,
                f"Logged {attempt.get_outcome_display().lower()} call for {follow_up.patient.full_name}.",
            )
    else:
        messages.error(request, "Could not log call attempt — please select a valid outcome.")

    if request.headers.get("HX-Request"):
        return render(request, "outreach/_follow_up_list.html", _follow_ups_context(request))
    return redirect("outreach:follow_ups")


@require_POST
@role_required(Role.RECEPTIONIST, Role.NURSE, Role.SUPERVISOR, Role.ADMIN)
def follow_up_resolve(request: HttpRequest, pk: int) -> HttpResponse:
    """Mark an escalated follow-up as verified and completed."""
    follow_up = get_object_or_404(FollowUp.objects.select_related("patient"), pk=pk)
    resolve_escalation(follow_up, staff=request.user, note=request.POST.get("note", ""))
    messages.success(
        request,
        f"Marked follow-up for {follow_up.patient.full_name} ({follow_up.patient.gnh_id}) as verified and done.",
    )
    if request.headers.get("HX-Request"):
        return render(request, "outreach/_follow_up_list.html", _follow_ups_context(request))
    return redirect("outreach:follow_ups")
