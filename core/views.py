from dataclasses import dataclass

from django.contrib.auth import views as auth_views
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from clinical.lab_status import status_for
from clinical.models import Admission, Bed, ClinicalNote, LabOrder, LabStep, NoteStatus
from core.models import AuditLog
from core.permissions import role_required
from core.roles import Role
from frontdesk.models import BookingRequest, BookingStatus
from identity.models import MatchCandidate, Patient
from outreach.models import CampReferral, FollowUp, FollowUpStatus, ReferralStatus
from pharmacy.models import MedicineRequest, RequestStatus
from staffing.models import LeaveRequest, LeaveStatus, Shift, ShiftStatus


@dataclass(frozen=True)
class DashboardStat:
    label: str
    value: int
    hint: str
    url: str
    icon: str
    tone: str = "brand"  # "brand" | "amber" | "red" | "emerald" | "slate"


SCREEN_DESCRIPTIONS: dict[str, str] = {
    "identity:register": "Register arriving patients with live duplicate detection and GNH IDs.",
    "frontdesk:bookings": "Log phone/walk-in requests, confirm slots, and check patients in for visits.",
    "clinical:ward_board": "View ward beds, same-name safety alerts, admit patients, and process discharges.",
    "clinical:chart_search": "Open unified patient charts across linked records with lab orders and visits.",
    "clinical:visit_notes": "Draft, structure, and sign structured consultation notes.",
    "clinical:lab_status": "Track sample stages, flag overdue turnaround, and record lab results.",
    "outreach:follow_ups": "Call discharged patients, log ratings, and verify escalations.",
    "outreach:camps": "Manage community health camp referrals and link participants to patient records.",
    "staffing:roster": "Monitor shift coverage, report sick calls, and send ranked cover offers.",
    "staffing:leave": "Submit and approve staff leave requests with automatic shift updates.",
    "pharmacy:medicine_requests": "Submit and review requests to add medicines to the hospital formulary.",
    "identity:review_queue": "Review flagged potential duplicate pairs and link or separate records.",
    "identity:accuracy": "Evaluate resolver precision and recall against synthetic planted duplicates.",
    "core:audit_log": "Inspect the append-only audit trail of all state changes.",
}


def _build_role_stats(user) -> list[DashboardStat]:
    role = user.role
    stats: list[DashboardStat] = []

    if role in (Role.RECEPTIONIST, Role.SUPERVISOR, Role.ADMIN):
        open_bookings = BookingRequest.objects.filter(status=BookingStatus.NEW).count()
        confirmed_today = BookingRequest.objects.filter(
            status=BookingStatus.CONFIRMED, slot__start__date=timezone.localdate()
        ).count()
        stats.append(
            DashboardStat(
                label="Open booking requests",
                value=open_bookings,
                hint=f"{confirmed_today} confirmed for today",
                url=reverse("frontdesk:bookings"),
                icon="calendar-plus",
                tone="amber" if open_bookings else "emerald",
            )
        )

    if role in (Role.RECEPTIONIST, Role.NURSE, Role.SUPERVISOR, Role.ADMIN):
        escalated = FollowUp.objects.filter(status=FollowUpStatus.ESCALATED).count()
        due = FollowUp.objects.filter(status=FollowUpStatus.DUE).count()
        stats.append(
            DashboardStat(
                label="Follow-up escalations",
                value=escalated,
                hint=f"{due} due for call · please verify" if escalated else f"{due} due for call",
                url=f"{reverse('outreach:follow_ups')}?tab=escalated" if escalated else reverse("outreach:follow_ups"),
                icon="phone-call",
                tone="amber" if escalated else "brand",
            )
        )

    if role in (Role.NURSE, Role.DOCTOR):
        occupied = Admission.objects.filter(discharged_at__isnull=True).count()
        total_beds = Bed.objects.count()
        stats.append(
            DashboardStat(
                label="Ward occupancy",
                value=occupied,
                hint=f"of {total_beds} total beds",
                url=reverse("clinical:ward_board"),
                icon="bed-double",
                tone="brand",
            )
        )
        draft_notes = ClinicalNote.objects.filter(status=NoteStatus.DRAFT).count()
        stats.append(
            DashboardStat(
                label="Unsigned visit notes",
                value=draft_notes,
                hint="Drafts waiting for clinician sign-off",
                url=reverse("clinical:visit_notes"),
                icon="notebook-pen",
                tone="amber" if draft_notes else "emerald",
            )
        )

    if role in (Role.LAB, Role.DOCTOR, Role.NURSE, Role.RECEPTIONIST):
        orders = list(LabOrder.objects.select_related("service").prefetch_related("events")[:100])
        statuses = [status_for(o) for o in orders]
        if role == Role.LAB:
            pending_lab = sum(1 for s in statuses if s.step in (LabStep.ORDERED, LabStep.COLLECTED, LabStep.PROCESSING))
            stale = sum(1 for s in statuses if s.is_stale)
            stats.append(
                DashboardStat(
                    label="Lab orders in progress",
                    value=pending_lab,
                    hint=f"{stale} past turnaround, please verify" if stale else "All within turnaround",
                    url=reverse("clinical:lab_status"),
                    icon="flask-conical",
                    tone="amber" if stale else "brand",
                )
            )
        else:
            stale = sum(1 for s in statuses if s.is_stale)
            stats.append(
                DashboardStat(
                    label="Overdue lab orders",
                    value=stale,
                    hint="Past expected turnaround, please verify" if stale else "All lab orders on track",
                    url=f"{reverse('clinical:lab_status')}?stale=1" if stale else reverse("clinical:lab_status"),
                    icon="flask-conical",
                    tone="red" if stale else "emerald",
                )
            )

    if role in (Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN):
        waiting_rx = MedicineRequest.objects.filter(status=RequestStatus.SUBMITTED).count()
        stats.append(
            DashboardStat(
                label="Medicine requests",
                value=waiting_rx,
                hint="Submitted and awaiting pharmacy review",
                url=reverse("pharmacy:medicine_requests"),
                icon="pill",
                tone="amber" if waiting_rx else "emerald",
            )
        )

    if role in (Role.SUPERVISOR, Role.ADMIN):
        uncovered = Shift.objects.filter(status=ShiftStatus.UNCOVERED).count()
        pending_leave = LeaveRequest.objects.filter(status=LeaveStatus.PENDING).count()
        stats.append(
            DashboardStat(
                label="Uncovered shifts",
                value=uncovered,
                hint=f"{pending_leave} leave request(s) pending",
                url=reverse("staffing:roster"),
                icon="calendar-clock",
                tone="red" if uncovered else "emerald",
            )
        )

    if role in (Role.SUPERVISOR, Role.DOCTOR, Role.NURSE, Role.ADMIN):
        unreviewed = MatchCandidate.objects.filter(decisions__reversed_at__isnull=True).distinct().count()
        total_candidates = MatchCandidate.objects.count()
        pending_reviews = max(0, total_candidates - unreviewed)
        stats.append(
            DashboardStat(
                label="Duplicate pairs to review",
                value=pending_reviews,
                hint="Flagged pairs waiting for human decision",
                url=reverse("identity:review_queue"),
                icon="git-compare",
                tone="amber" if pending_reviews else "emerald",
            )
        )

    if role == Role.RECEPTIONIST:
        waiting_camp = CampReferral.objects.filter(status=ReferralStatus.WAITING).count()
        stats.append(
            DashboardStat(
                label="Camp referrals waiting",
                value=waiting_camp,
                hint=f"{Patient.objects.count()} registered patients in index",
                url=reverse("outreach:camps"),
                icon="tent",
                tone="brand",
            )
        )

    return stats[:4]


class LoginView(auth_views.LoginView):
    template_name = "core/login.html"
    redirect_authenticated_user = True


def home(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "core/home.html",
        {
            "stats": _build_role_stats(request.user),
            "descriptions": SCREEN_DESCRIPTIONS,
            "today": timezone.localdate(),
        },
    )


@role_required(Role.ADMIN, Role.SUPERVISOR)
def audit_log(request: HttpRequest) -> HttpResponse:
    entries = AuditLog.objects.select_related("who")[:200]
    return render(request, "core/audit_log.html", {"entries": entries})
