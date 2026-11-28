"""Small builders for Mike's ward board and chart tests. Synthetic people only."""

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from clinical.models import Admission, Bed, Department, LabOrder, LabStatusEvent, ServiceAlias, ServiceCatalogue, Ward
from core.roles import Role
from identity.models import Patient, PersonLink
from identity.services import create_patient


def user(username: str, role: str, first: str = "", last: str = ""):
    return get_user_model().objects.create_user(
        username=username, password="x", role=role, first_name=first or username.title(), last_name=last
    )


def ward(name: str = "Ward B", beds: int = 10) -> Ward:
    dept, _ = Department.objects.get_or_create(name="Internal Medicine")
    w = Ward.objects.create(name=name, department=dept)
    letter = name[-1]
    for i in range(1, beds + 1):
        Bed.objects.create(ward=w, label=f"{letter}-{i:02d}")
    return w


def bed(w: Ward, label: str) -> Bed:
    return Bed.objects.get(ward=w, label=label)


def patient(first: str, last: str, dob: date | None = date(1980, 1, 1), sex: str = "M", **extra) -> Patient:
    return create_patient(first_name=first, last_name=last, date_of_birth=dob, sex=sex, **extra)


def admit(p: Patient, b: Bed, doctor, diagnosis: str = "", days_ago: float = 1, discharged: bool = False) -> Admission:
    now = timezone.now()
    return Admission.objects.create(
        patient=p,
        bed=b,
        doctor=doctor,
        diagnosis=diagnosis,
        admitted_at=now - timedelta(days=days_ago),
        discharged_at=now - timedelta(hours=1) if discharged else None,
    )


def full_blood_count() -> ServiceCatalogue:
    dept, _ = Department.objects.get_or_create(name="Laboratory")
    service = ServiceCatalogue.objects.create(code="FBC", standard_name="Full Blood Count", department=dept)
    for alias in ("CBC", "FBC", "Full Haemogram"):
        ServiceAlias.objects.create(service=service, alias=alias, language="en")
    return service


def lab_order(
    p: Patient, service: ServiceCatalogue, typed: str, doctor, hours_ago: float, steps=(), result: str = ""
) -> LabOrder:
    ordered = timezone.now() - timedelta(hours=hours_ago)
    order = LabOrder.objects.create(
        patient=p, service=service, original_name=typed, ordered_by=doctor, ordered_at=ordered, result=result
    )
    for i, step in enumerate(steps):
        LabStatusEvent.objects.create(order=order, step=step, time=ordered + timedelta(minutes=10 * i))
    return order


def link(*patients: Patient) -> None:
    """Give the records one person key (what a 'Link' decision does)."""
    key = PersonLink.objects.get(patient=patients[0]).person_key
    PersonLink.objects.filter(patient__in=patients).update(person_key=key)


ALL_ROLES = list(Role.values)
