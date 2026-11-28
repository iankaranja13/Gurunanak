"""staffing views — owner: Arthur. Thin: rules live in cover.py (ranking) and services.py (writes)."""

from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from clinical.models import Ward
from core.permissions import role_required
from core.roles import Role
from staffing import services
from staffing.cover import current_rules, evaluate_shift
from staffing.forms import LeaveForm
from staffing.models import CoverOffer, LeaveRequest, LeaveStatus, OfferStatus, Shift, ShiftStatus
from staffing.roster import build_week, parse_week

ROSTER_ROLES = (Role.SUPERVISOR, Role.NURSE, Role.DOCTOR, Role.ADMIN)


def _is_htmx(request: HttpRequest) -> bool:
    return bool(request.headers.get("HX-Request"))


def _assumptions() -> list[tuple[str, str]]:
    rules = current_rules()
    return [
        ("Minimum rest between shifts", f"{rules.rest_hours:g} h"),
        ("Weekly hours cap (unless set per person)", f"{rules.weekly_cap_hours:g} h"),
        ("Fairness window for extra shifts", f"{rules.fairness_days} days"),
        ("Who can cover ward shifts", "Nurses with the ward's skills"),
    ]


# ------------------------------------------------------------------ roster


@role_required(*ROSTER_ROLES)
def roster(request: HttpRequest) -> HttpResponse:
    manager = services.is_manager(request.user)
    me = services.staff_for(request.user)
    monday = parse_week(request.GET.get("week"))
    ward_param = request.GET.get("ward")
    if ward_param is None and not manager and me and me.ward_id:
        ward_param = str(me.ward_id)  # staff land on their own ward; they can switch to all wards
    ward_id = int(ward_param) if ward_param and ward_param.isdigit() else None
    leave_only = request.GET.get("leave_only") == "1"
    filter_qs = urlencode({"ward": ward_id or "", "leave_only": "1" if leave_only else ""})

    ctx = {
        "filter_qs": filter_qs,
        "grid_url": f"{reverse('staffing:roster')}?week={monday.isoformat()}&{filter_qs}",
        **build_week(monday, ward_id=ward_id, leave_only=leave_only, show_pending_leave=manager),
        "monday": monday,
        "prev_week": monday - timedelta(days=7),
        "next_week": monday + timedelta(days=7),
        "this_week": parse_week(None),
        "wards": Ward.objects.order_by("name"),
        "ward_id": ward_id,
        "leave_only": leave_only,
        "manager": manager,
        "me": me,
    }
    if _is_htmx(request) and request.headers.get("HX-Target") == "roster-grid":
        return render(request, "staffing/_roster_grid.html", ctx)

    ctx["assumptions"] = _assumptions()
    ctx["my_offers"] = (
        CoverOffer.objects.filter(staff=me, status=OfferStatus.PENDING).select_related("shift__ward") if me else []
    )
    open_shift = request.GET.get("shift")
    if open_shift and open_shift.isdigit():
        shift = Shift.objects.filter(pk=int(open_shift)).select_related("ward", "staff").first()
        if shift:
            ctx.update(_panel_context(request, shift))
    return render(request, "staffing/roster.html", ctx)


def _panel_context(request: HttpRequest, shift: Shift) -> dict:
    user = request.user
    manager = services.is_manager(user)
    me = services.staff_for(user)
    now = timezone.now()
    ctx = {
        "shift": shift,
        "manager": manager,
        "offers": list(shift.offers.select_related("staff").order_by("created_at")),
        "pending": services.pending_offer(shift),
        "can_sick_call": shift.status == ShiftStatus.COVERED
        and shift.staff_id is not None
        and shift.end > now
        and (manager or (me is not None and shift.staff_id == me.pk)),
    }
    pending = ctx["pending"]
    ctx["can_respond"] = bool(pending and services.can_respond(user, pending))
    if manager and shift.status == ShiftStatus.UNCOVERED:
        result = evaluate_shift(shift)
        asked = {o.staff_id for o in ctx["offers"]}
        ctx["ranked"] = result.ranked
        ctx["asked"] = asked
        ctx["next_candidate"] = next((c for c in result.ranked if c.staff_id not in asked), None)
        ctx["excluded"] = [e for e in result.excluded if not e.other_role]
        ctx["other_role_count"] = sum(1 for e in result.excluded if e.other_role)
    return ctx


def _panel_response(request: HttpRequest, shift: Shift, *, changed: bool = False) -> HttpResponse:
    if not _is_htmx(request):
        return redirect(f"{reverse('staffing:roster')}?week={timezone.localtime(shift.start).date()}&shift={shift.pk}")
    shift = Shift.objects.select_related("ward", "staff").get(pk=shift.pk)
    response = render(request, "staffing/_shift_panel.html", _panel_context(request, shift))
    if changed:
        response["HX-Trigger"] = "rosterChanged"
    return response


@role_required(*ROSTER_ROLES)
def shift_panel(request: HttpRequest, pk: int) -> HttpResponse:
    shift = get_object_or_404(Shift.objects.select_related("ward", "staff"), pk=pk)
    return _panel_response(request, shift)


def _run(request: HttpRequest, action, *args) -> bool:
    try:
        action(request.user, *args)
        return True
    except services.ServiceError as exc:
        messages.error(request, str(exc))
        return False


@require_POST
@role_required(*ROSTER_ROLES)
def sick_call(request: HttpRequest, pk: int) -> HttpResponse:
    shift = get_object_or_404(Shift, pk=pk)
    me = services.staff_for(request.user)
    if not services.is_manager(request.user) and (me is None or shift.staff_id != me.pk):
        raise PermissionDenied
    if _run(request, services.sick_call, shift):
        messages.success(request, "Sick call recorded. The shift is now uncovered.")
    return _panel_response(request, shift, changed=True)


@require_POST
@role_required(Role.SUPERVISOR, Role.ADMIN)
def offer_next(request: HttpRequest, pk: int) -> HttpResponse:
    shift = get_object_or_404(Shift, pk=pk)
    try:
        offer = services.offer_next(request.user, shift)
        if offer is None:
            messages.error(request, "No eligible staff left to ask for this shift, please verify cover another way.")
        else:
            messages.success(request, f"Offer sent to {offer.staff.name} (#{offer.rank}).")
    except services.ServiceError as exc:
        messages.error(request, str(exc))
    return _panel_response(request, shift, changed=True)


@require_POST
@role_required(*ROSTER_ROLES)
def respond_offer(request: HttpRequest, pk: int) -> HttpResponse:
    offer = get_object_or_404(CoverOffer.objects.select_related("staff", "shift"), pk=pk)
    if not services.can_respond(request.user, offer):
        raise PermissionDenied
    answer = request.POST.get("answer")
    try:
        if answer == "accept":
            services.accept_offer(request.user, offer)
            messages.success(request, f"{offer.staff.name} accepted. The shift is filled.")
        elif answer == "decline":
            nxt = services.decline_offer(request.user, offer)
            if nxt:
                messages.success(request, f"{offer.staff.name} declined. Offer sent to {nxt.staff.name} (#{nxt.rank}).")
            else:
                messages.error(
                    request, f"{offer.staff.name} declined. No eligible staff left, please verify cover another way."
                )
        else:
            messages.error(request, "Choose accept or decline.")
    except services.ServiceError as exc:
        messages.error(request, str(exc))
    if request.POST.get("from") == "my_offers" and not _is_htmx(request):
        return redirect("staffing:roster")
    return _panel_response(request, offer.shift, changed=True)


# ------------------------------------------------------------------ leave


@role_required(*ROSTER_ROLES)
def leave(request: HttpRequest) -> HttpResponse:
    manager = services.is_manager(request.user)
    me = services.staff_for(request.user)
    form = LeaveForm(request.POST or None, manager=manager)

    if request.method == "POST":
        if not manager and me is None:
            messages.error(request, "Your login is not linked to a staff record, please verify with a supervisor.")
        elif form.is_valid():
            staff = form.cleaned_data["staff"] if manager else me
            try:
                services.submit_leave(
                    request.user,
                    staff,
                    form.cleaned_data["start_date"],
                    form.cleaned_data["end_date"],
                    form.cleaned_data["type"],
                    form.cleaned_data["note"],
                )
                messages.success(request, f"Leave request for {staff.name} submitted. Status: pending.")
                return redirect("staffing:leave")
            except services.ServiceError as exc:
                messages.error(request, str(exc))

    qs = LeaveRequest.objects.select_related("staff", "approved_by").order_by("status", "-start_date")
    if not manager:
        qs = qs.filter(staff=me) if me else qs.none()
    status = request.GET.get("status", "pending" if manager else "")
    if status in LeaveStatus.values:
        qs = qs.filter(status=status)
    rows = [{"leave": lv, "clashes": list(services.shifts_during_leave(lv))} for lv in qs]
    return render(
        request,
        "staffing/leave.html",
        {
            "form": form,
            "rows": rows,
            "manager": manager,
            "me": me,
            "status": status,
            "statuses": LeaveStatus.choices,
        },
    )


@require_POST
@role_required(Role.SUPERVISOR, Role.ADMIN)
def leave_decide(request: HttpRequest, pk: int) -> HttpResponse:
    lv = get_object_or_404(LeaveRequest.objects.select_related("staff"), pk=pk)
    approve = request.POST.get("decision") == "approve"
    try:
        services.decide_leave(request.user, lv, approve)
        messages.success(request, f"Leave for {lv.staff.name} {'approved' if approve else 'rejected'}.")
    except services.ServiceError as exc:
        messages.error(request, str(exc))
    if _is_htmx(request):
        lv.refresh_from_db()
        return render(
            request,
            "staffing/_leave_row.html",
            {"row": {"leave": lv, "clashes": list(services.shifts_during_leave(lv))}, "manager": True},
        )
    return redirect("staffing:leave")
