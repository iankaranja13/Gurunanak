"""frontdesk views — owner: Nelson. Problem 4, booking requests that slip."""

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.permissions import role_required
from core.roles import Role
from core.timers import hours_since
from frontdesk import services
from frontdesk.forms import BookingRequestForm
from frontdesk.keywords import match_clinic
from frontdesk.models import BookingRequest, BookingStatus, Clinic

FRONT_DESK = (Role.RECEPTIONIST, Role.SUPERVISOR, Role.ADMIN)
OVERDUE_HOURS = 4  # assumption: unconfirmed for longer than this is highlighted


def _with_age(requests) -> list[tuple[BookingRequest, float]]:
    now = timezone.now()
    return [(r, hours_since(r.created_at, now)) for r in requests]


@role_required(*FRONT_DESK)
def bookings(request: HttpRequest) -> HttpResponse:
    form = BookingRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        fields = {k: form.cleaned_data[k] for k in ("channel", "caller_name", "caller_phone", "raw_text")}
        booking = services.create_request(user=request.user, patient=form.cleaned_data["patient_id"], **fields)
        messages.success(request, "Request saved. Pick a slot to confirm it.")
        return redirect("frontdesk:booking_detail", pk=booking.pk)

    open_requests = BookingRequest.objects.filter(status=BookingStatus.NEW).select_related("matched_clinic", "patient")
    confirmed_today = (
        BookingRequest.objects.filter(status=BookingStatus.CONFIRMED, slot__start__date=timezone.localdate())
        .select_related("slot", "matched_clinic", "patient")
        .order_by("slot__start")
    )
    return render(
        request,
        "frontdesk/bookings.html",
        {
            "form": form,
            "open_requests": _with_age(open_requests),
            "confirmed_today": confirmed_today,
            "overdue_hours": OVERDUE_HOURS,
        },
    )


@role_required(*FRONT_DESK)
def booking_suggest(request: HttpRequest) -> HttpResponse:
    """HTMX: suggested clinic while staff type the request."""
    return render(request, "frontdesk/_suggest.html", {"match": match_clinic(request.GET.get("raw_text", ""))})


@role_required(*FRONT_DESK)
def booking_detail(request: HttpRequest, pk: int) -> HttpResponse:
    booking = get_object_or_404(BookingRequest.objects.select_related("matched_clinic", "patient", "slot"), pk=pk)
    slots = services.free_slots(booking.matched_clinic) if booking.matched_clinic else []
    return render(
        request,
        "frontdesk/booking_detail.html",
        {
            "booking": booking,
            "age_hours": hours_since(booking.created_at),
            "slots": slots,
            "clinics": Clinic.objects.order_by("name"),
            "is_open": booking.status == BookingStatus.NEW,
        },
    )


@require_POST
@role_required(*FRONT_DESK)
def booking_set_clinic(request: HttpRequest, pk: int) -> HttpResponse:
    booking = get_object_or_404(BookingRequest, pk=pk, status=BookingStatus.NEW)
    clinic = get_object_or_404(Clinic, pk=request.POST.get("clinic"))
    services.set_clinic(booking, clinic, user=request.user)
    return redirect("frontdesk:booking_detail", pk=pk)


@require_POST
@role_required(*FRONT_DESK)
def booking_confirm(request: HttpRequest, pk: int) -> HttpResponse:
    booking = get_object_or_404(BookingRequest, pk=pk, status=BookingStatus.NEW)
    try:
        services.confirm(booking, int(request.POST.get("slot", 0)), user=request.user)
    except (services.SlotTaken, ValueError, services.AppointmentSlot.DoesNotExist):
        messages.error(request, "That slot was just taken. Pick another.")
        return redirect("frontdesk:booking_detail", pk=pk)
    messages.success(request, f"Confirmed for {booking.slot.start:%a %d %b, %H:%M} with {booking.slot.doctor}.")
    return redirect("frontdesk:bookings")


@require_POST
@role_required(*FRONT_DESK)
def booking_cancel(request: HttpRequest, pk: int) -> HttpResponse:
    booking = get_object_or_404(BookingRequest, pk=pk, status=BookingStatus.NEW)
    services.cancel(booking, user=request.user, reason=request.POST.get("reason", "")[:200])
    messages.success(request, "Request cancelled.")
    return redirect("frontdesk:bookings")
