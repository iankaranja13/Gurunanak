"""outreach views: health camps (problem 5) and discharge follow-up (problem 2). Logic is in services.py."""

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from core.permissions import can_see_clinical, role_required
from core.roles import Role
from identity.models import Patient
from outreach import services
from outreach.forms import CampForm, FollowUpCallForm, NoteForm, ReferralForm
from outreach.models import Camp, CampReferral, FollowUpStatus, ReferralStatus

OUTREACH_ROLES = (Role.RECEPTIONIST, Role.NURSE, Role.SUPERVISOR, Role.ADMIN)
FOLLOW_UP_ROLES = (*OUTREACH_ROLES, Role.DOCTOR)  # doctors verify escalations


def _back(request: HttpRequest, pk: int) -> HttpResponse:
    """Return to ?next= (same site only, e.g. the call list) or the referral page."""
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    return redirect("outreach:referral_detail", pk=pk)


# ---------------------------------------------------------------- health camps


@role_required(*OUTREACH_ROLES)
def camps(request: HttpRequest) -> HttpResponse:
    form = CampForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        camp = services.create_camp(user=request.user, **form.cleaned_data)
        messages.success(request, f"Camp “{camp.name}” created. Add its referrals below.")
        return redirect("outreach:camp_detail", pk=camp.pk)
    camp_rows = [(camp, services.camp_summary(camp)) for camp in Camp.objects.all()]
    return render(
        request,
        "outreach/camps.html",
        {
            "form": form,
            "camp_rows": camp_rows,
            "call_list": services.call_list(),
            "max_attempts": services.max_attempts(),
        },
    )


@role_required(*OUTREACH_ROLES)
def camp_detail(request: HttpRequest, pk: int) -> HttpResponse:
    camp = get_object_or_404(Camp, pk=pk)
    form = ReferralForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        referral = services.add_referral(camp, user=request.user, **form.cleaned_data)
        messages.success(request, f"Referral added for {referral.participant_name}. Check for an existing record.")
        return redirect("outreach:referral_detail", pk=referral.pk)
    status = request.GET.get("status", "")
    referrals = services.referrals_with_counts(camp).order_by("status", "participant_name")
    if status in ReferralStatus.values:
        referrals = referrals.filter(status=status)
    return render(
        request,
        "outreach/camp_detail.html",
        {
            "camp": camp,
            "form": form,
            "referrals": referrals,
            "summary": services.camp_summary(camp),
            "status_filter": status,
            "statuses": ReferralStatus.choices,
        },
    )


@role_required(*OUTREACH_ROLES)
def referral_detail(request: HttpRequest, pk: int) -> HttpResponse:
    referral = get_object_or_404(CampReferral.objects.select_related("camp", "referred_to", "linked_patient"), pk=pk)
    candidates = None if referral.linked_patient_id else services.candidates_for(referral)
    return render(
        request,
        "outreach/referral_detail.html",
        {
            "referral": referral,
            "candidates": candidates,
            "resolver_ready": candidates is not None or referral.linked_patient_id is not None,
            "attempts": referral.attempts.select_related("staff"),
            "appointment": services.upcoming_appointment(referral),
            "note_form": NoteForm(),
            "max_attempts": services.max_attempts(),
            "show_reason": can_see_clinical(request.user),
            "statuses": ReferralStatus,
        },
    )


@require_POST
@role_required(*OUTREACH_ROLES)
def referral_link(request: HttpRequest, pk: int) -> HttpResponse:
    referral = get_object_or_404(CampReferral, pk=pk)
    gnh_id = request.POST.get("gnh_id", "").strip().upper()
    patient = Patient.objects.filter(gnh_id=gnh_id).first()
    if patient is None:
        messages.error(request, f"No patient with ID “{gnh_id}”.")
        return redirect("outreach:referral_detail", pk=pk)
    score = request.POST.get("score")
    services.link_referral(
        referral,
        patient,
        user=request.user,
        score=int(score) if score and score.isdigit() else None,
        band=request.POST.get("band", ""),
    )
    messages.success(request, f"Linked to {patient.full_name} ({patient.gnh_id}). Logged in the audit trail.")
    return redirect("outreach:referral_detail", pk=pk)


@require_POST
@role_required(*OUTREACH_ROLES)
def referral_unlink(request: HttpRequest, pk: int) -> HttpResponse:
    referral = get_object_or_404(CampReferral, pk=pk)
    services.unlink_referral(referral, user=request.user)
    messages.success(request, "Link removed. Nothing was deleted; the change is logged.")
    return redirect("outreach:referral_detail", pk=pk)


@require_POST
@role_required(*OUTREACH_ROLES)
def referral_status(request: HttpRequest, pk: int) -> HttpResponse:
    referral = get_object_or_404(CampReferral, pk=pk)
    status = request.POST.get("status", "")
    if status not in ReferralStatus.values:
        messages.error(request, "Unknown status.")
    else:
        services.set_referral_status(referral, status, user=request.user, reason=request.POST.get("note", ""))
        messages.success(request, f"{referral.participant_name}: {ReferralStatus(status).label.lower()}.")
    return _back(request, pk)


@require_POST
@role_required(*OUTREACH_ROLES)
def referral_no_answer(request: HttpRequest, pk: int) -> HttpResponse:
    referral = get_object_or_404(CampReferral, pk=pk)
    form = NoteForm(request.POST)
    note = form.cleaned_data["note"] if form.is_valid() else ""
    change = services.log_referral_no_answer(referral, user=request.user, note=note)
    messages.info(request, f"{referral.participant_name}: {change.reason}.")
    return _back(request, pk)


# ---------------------------------------------------------------- discharge follow-up


@role_required(*FOLLOW_UP_ROLES)
def follow_ups(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":  # backstop: create a missing follow-up for a discharged admission
        admission = get_object_or_404(services.discharged_without_follow_up(), pk=request.POST.get("admission"))
        services.create_follow_up_for_admission(admission, user=request.user)
        messages.success(request, f"Follow-up created for {admission.patient.full_name}.")
        return redirect("outreach:follow_ups")

    tab = request.GET.get("tab", "due")
    rows = services.follow_ups_with_counts()
    today = timezone.localdate()
    counts = {s: rows.filter(status=s).count() for s in FollowUpStatus.values}
    rows = rows.filter(status=tab if tab in FollowUpStatus.values else FollowUpStatus.DUE)
    if tab == FollowUpStatus.DONE:
        rows = rows.order_by("-due_date")
    escalations = [(f, services.escalation_reason(f)) for f in rows] if tab == FollowUpStatus.ESCALATED else []
    return render(
        request,
        "outreach/follow_ups.html",
        {
            "tab": tab,
            "rows": rows,
            "escalations": escalations,
            "counts": counts,
            "today": today,
            "missing": services.discharged_without_follow_up(),
            "max_attempts": services.max_attempts(),
        },
    )


@role_required(*FOLLOW_UP_ROLES)
def follow_up_detail(request: HttpRequest, pk: int) -> HttpResponse:
    follow_up = get_object_or_404(services.follow_ups_with_counts(), pk=pk)
    form = FollowUpCallForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        change = services.log_follow_up_call(follow_up, user=request.user, **form.cleaned_data)
        if change.status == FollowUpStatus.ESCALATED:
            messages.warning(request, f"{change.reason}. Moved to the escalation list, please verify.")
        else:
            messages.success(request, f"Call logged. {change.reason}.")
        return redirect("outreach:follow_up_detail", pk=pk)
    return render(
        request,
        "outreach/follow_up_detail.html",
        {
            "f": follow_up,
            "form": form,
            "attempts": follow_up.attempts.select_related("staff"),
            "today": timezone.localdate(),
            "max_attempts": services.max_attempts(),
            "escalation_reason": services.escalation_reason(follow_up)
            if follow_up.status == FollowUpStatus.ESCALATED
            else "",
        },
    )
