"""pharmacy views — owner: Arthur. Thin: rules in checks.py (fix list) and services.py (writes)."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.permissions import role_required
from core.roles import Role
from pharmacy import services
from pharmacy.checks import REQUIRED, fix_list
from pharmacy.forms import MedicineRequestForm, ReturnForm
from pharmacy.models import MedicineRequest, RequestStatus

PAGE_ROLES = (Role.DOCTOR, Role.NURSE, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN)
REQUESTERS = tuple(services.REQUESTER_ROLES)
REVIEWERS = tuple(services.REVIEWER_ROLES)

TABS = {"submitted": "Waiting for pharmacy", "returned": "Returned", "approved": "Approved", "all": "All"}


def _is_htmx(request: HttpRequest) -> bool:
    return bool(request.headers.get("HX-Request"))


def _form_context(form: MedicineRequestForm, req: MedicineRequest | None) -> dict:
    """The fix list for whatever is in the form right now (saved values + typed values + new file)."""
    candidate = form.instance if form.is_bound and form.is_valid() else (req or MedicineRequest())
    return {
        "form": form,
        "req": req,
        "fixes": fix_list(candidate),
        "required_labels": [label for label, _ in REQUIRED.values()],
    }


def _save_from_form(request: HttpRequest, req: MedicineRequest | None) -> HttpResponse | None:
    form = MedicineRequestForm(request.POST, request.FILES, instance=req)
    if not form.is_valid():
        return None
    submit = request.POST.get("action") == "submit"
    try:
        fixes = services.save(request.user, form.instance, submit=submit)
    except services.ServiceError as exc:
        messages.error(request, str(exc))
        return None
    if submit and fixes:
        messages.error(request, "Saved as a draft. Fix the items listed before it can go to the pharmacy.")
        return redirect("pharmacy:edit", pk=form.instance.pk)
    messages.success(
        request,
        f"{form.instance.medicine}: sent to the pharmacy." if submit else f"{form.instance.medicine}: draft saved.",
    )
    return redirect("pharmacy:medicine_requests")


@role_required(*PAGE_ROLES)
def medicine_requests(request: HttpRequest) -> HttpResponse:
    user = request.user
    requester = user.role in services.REQUESTER_ROLES
    reviewer = services.can_review(user)
    ctx: dict = {"requester": requester, "reviewer": reviewer}

    if request.method == "POST":
        if not requester:
            raise PermissionDenied
        response = _save_from_form(request, None)
        if response:
            return response
        ctx.update(_form_context(MedicineRequestForm(request.POST, request.FILES), None))
    elif requester:
        ctx.update(_form_context(MedicineRequestForm(), None))

    if requester:
        ctx["mine"] = MedicineRequest.objects.filter(requested_by=user).select_related("reviewed_by")
    if reviewer:
        tab = request.GET.get("tab", "submitted")
        tab = tab if tab in TABS else "submitted"
        queue = MedicineRequest.objects.exclude(status=RequestStatus.DRAFT).select_related(
            "requested_by", "reviewed_by"
        )
        if tab != "all":
            queue = queue.filter(status=tab)
        ctx.update(
            tab=tab,
            tabs=TABS,
            queue=queue.order_by("created_at") if tab == "submitted" else queue,
            waiting=MedicineRequest.objects.filter(status=RequestStatus.SUBMITTED).count(),
        )
    return render(request, "pharmacy/medicine_requests.html", ctx)


@role_required(*REQUESTERS)
def edit(request: HttpRequest, pk: int) -> HttpResponse:
    req = get_object_or_404(MedicineRequest, pk=pk, requested_by=request.user)
    if not services.can_edit(request.user, req):
        messages.error(request, "This request can no longer be changed.")
        return redirect("pharmacy:medicine_requests")
    if request.method == "POST":
        response = _save_from_form(request, req)
        if response:
            return response
        req.refresh_from_db()
        ctx = _form_context(MedicineRequestForm(request.POST, request.FILES, instance=req), req)
    else:
        ctx = _form_context(MedicineRequestForm(instance=req), req)
    return render(request, "pharmacy/edit.html", {**ctx, "requester": True})


@require_POST
@role_required(*REQUESTERS)
def check(request: HttpRequest) -> HttpResponse:
    """Live fix list (HTMX). Never saves anything."""
    req = None
    if request.POST.get("pk", "").isdigit():
        req = MedicineRequest.objects.filter(pk=int(request.POST["pk"]), requested_by=request.user).first()
    form = MedicineRequestForm(request.POST, request.FILES, instance=req)
    return render(request, "pharmacy/_fix_list.html", _form_context(form, req))


@require_POST
@role_required(*REVIEWERS)
def decide(request: HttpRequest, pk: int) -> HttpResponse:
    req = get_object_or_404(MedicineRequest, pk=pk)
    decision = request.POST.get("decision")
    try:
        if decision == "approve":
            services.approve(request.user, req)
            messages.success(request, f"{req.medicine}: approved.")
        elif decision == "return":
            form = ReturnForm(request.POST)
            services.return_request(request.user, req, form.data.get("reason", ""))
            messages.success(request, f"{req.medicine}: returned to {req.requested_by} with your reason.")
        else:
            messages.error(request, "Choose approve or return.")
    except services.ServiceError as exc:
        messages.error(request, str(exc))
    if _is_htmx(request):
        req.refresh_from_db()
        return render(request, "pharmacy/_queue_row.html", {"r": req, "reviewer": True})
    return redirect("pharmacy:medicine_requests")
