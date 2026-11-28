"""Builds the weekly roster grid (staff × days). Read-only; no writes here."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.db.models import Q
from django.utils import timezone

from staffing.models import LeaveRequest, LeaveStatus, Shift, ShiftStatus, Staff


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def parse_week(value: str | None) -> date:
    try:
        day = date.fromisoformat(value) if value else timezone.localdate()
    except ValueError:
        day = timezone.localdate()
    return week_start(day)


@dataclass
class ShiftCell:
    shift: Shift
    label: str  # "Day 07–19"
    during_leave: bool = False
    has_pending_offer: bool = False


@dataclass
class Cell:
    day: date
    shifts: list[ShiftCell] = field(default_factory=list)
    leave: LeaveRequest | None = None


@dataclass
class Row:
    staff: Staff | None  # None = the "Uncovered" row
    cells: list[Cell]


def shift_label(shift: Shift) -> str:
    start, end = timezone.localtime(shift.start), timezone.localtime(shift.end)
    part = "Night" if start.hour >= 17 or start.hour < 5 else "Day"
    return f"{part} {start:%H}–{end:%H}"


def build_week(monday: date, *, ward_id: int | None, leave_only: bool, show_pending_leave: bool) -> dict:
    days = [monday + timedelta(days=i) for i in range(7)]
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(monday, datetime.min.time()), tz)
    end = start + timedelta(days=7)

    shifts = list(
        Shift.objects.filter(start__gte=start, start__lt=end).select_related("ward", "staff").prefetch_related("offers")
    )
    if ward_id:
        shifts = [s for s in shifts if s.ward_id == ward_id]

    leave_statuses = [LeaveStatus.APPROVED] + ([LeaveStatus.PENDING] if show_pending_leave else [])
    leaves = list(
        LeaveRequest.objects.filter(status__in=leave_statuses, start_date__lte=days[-1], end_date__gte=days[0])
        .select_related("staff")
        .order_by("status")  # "approved" sorts before "pending": approved wins a cell
    )

    staff_ids = {s.staff_id for s in shifts if s.staff_id}
    if leave_only:
        staff_ids = set()
    leave_staff = {lv.staff_id for lv in leaves}
    staff_q = Staff.objects.filter(Q(pk__in=staff_ids | leave_staff))
    if ward_id:
        staff_q = staff_q.filter(Q(ward_id=ward_id) | Q(pk__in=staff_ids))
    staff_list = list(staff_q.select_related("ward"))

    def cells_for(staff_id: int | None, shift_list: list[Shift]) -> list[Cell]:
        cells = [Cell(day=d) for d in days]
        staff_leave = [lv for lv in leaves if lv.staff_id == staff_id] if staff_id else []
        for cell in cells:
            cell.leave = next((lv for lv in staff_leave if lv.start_date <= cell.day <= lv.end_date), None)
        if leave_only:
            return cells
        for s in shift_list:
            idx = (timezone.localtime(s.start).date() - monday).days
            on_leave = any(
                lv.status == LeaveStatus.APPROVED and lv.start_date <= monday + timedelta(days=idx) <= lv.end_date
                for lv in staff_leave
            )
            pending = any(o.status == "pending" for o in s.offers.all())
            cells[idx].shifts.append(ShiftCell(s, shift_label(s), during_leave=on_leave, has_pending_offer=pending))
        return cells

    rows: list[Row] = []
    uncovered = [s for s in shifts if s.status == ShiftStatus.UNCOVERED]
    if uncovered and not leave_only:
        rows.append(Row(staff=None, cells=cells_for(None, uncovered)))
    for st in staff_list:
        own = [s for s in shifts if s.staff_id == st.pk and s.status == ShiftStatus.COVERED]
        rows.append(Row(staff=st, cells=cells_for(st.pk, own)))

    return {
        "days": days,
        "rows": rows,
        "uncovered_count": len(uncovered),
        "today": timezone.localdate(),
    }
