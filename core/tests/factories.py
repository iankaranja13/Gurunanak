"""Tiny test helpers shared across apps. Synthetic data only."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from clinical.models import Department, LabOrder, LabStatusEvent, ServiceCatalogue
from core.roles import Role
from frontdesk.models import AppointmentSlot, Clinic
from identity.services import create_patient


def user(role: str = Role.RECEPTIONIST, username: str | None = None):
    """Get or create a user; same username returns the same person."""
    found, created = get_user_model().objects.get_or_create(username=username or f"u-{role}", defaults={"role": role})
    if created:
        found.set_password("x")
        found.save()
    return found


def department(name: str = "Laboratory") -> Department:
    return Department.objects.get_or_create(name=name)[0]


def patient(first: str = "Mary", last: str = "Kamau", **fields):
    return create_patient(first_name=first, last_name=last, **fields)


def lab_order(
    *, patient_obj=None, ordered_by=None, hours_ago: float = 1, turnaround: int = 6, steps=(), result: str = ""
):
    """steps = [("collected", hours_ago), ...]"""
    now = timezone.now()
    service = ServiceCatalogue.objects.get_or_create(
        code="FBC",
        defaults={
            "standard_name": "Full Blood Count",
            "department": department(),
            "expected_turnaround_hours": turnaround,
        },
    )[0]
    order = LabOrder.objects.create(
        patient=patient_obj or patient(),
        service=service,
        original_name="CBC",
        ordered_by=ordered_by or user(Role.DOCTOR, "lab-order-doc"),
        ordered_at=now - timedelta(hours=hours_ago),
        result=result,
    )
    for step, ago in steps:
        LabStatusEvent.objects.create(order=order, step=step, time=now - timedelta(hours=ago))
    return order


def clinic(name: str = "Paediatrics", en=("child", "paediatric"), sw=("watoto", "kliniki ya watoto")) -> Clinic:
    return Clinic.objects.create(name=name, department=department(name), keywords_en=list(en), keywords_sw=list(sw))


def slot(clinic_obj: Clinic, *, doctor=None, hours_ahead: float = 24) -> AppointmentSlot:
    start = timezone.now() + timedelta(hours=hours_ahead)
    return AppointmentSlot.objects.create(
        clinic=clinic_obj,
        doctor=doctor or user(Role.DOCTOR, f"doc-{clinic_obj.pk}"),
        start=start,
        end=start + timedelta(minutes=20),
    )
