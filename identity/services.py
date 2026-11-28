"""Patient numbering and registration. Owner: Nelson (numbering), Ian (registration flow)."""

from django.db import transaction
from django.utils import timezone

from identity.models import IdentifierSequence, Patient, PersonLink


def next_gnh_id(year: int | None = None) -> str:
    """Next GNH-YYYY-XXXX. Must be called inside transaction.atomic(). Never MAX(id)+1."""
    year = year or timezone.localdate().year
    seq, _ = IdentifierSequence.objects.select_for_update().get_or_create(name="patient", year=year)
    seq.last_value += 1
    seq.save(update_fields=["last_value"])
    return f"GNH-{year}-{seq.last_value:04d}"


@transaction.atomic
def create_patient(*, created_by=None, **fields) -> Patient:
    """Create a patient with a fresh GNH ID and its own person key. Audit it in the view."""
    patient = Patient.objects.create(gnh_id=next_gnh_id(), created_by=created_by, **fields)
    PersonLink.objects.create(patient=patient)
    return patient


def linked_records(patient: Patient) -> list[Patient]:
    """Every patient record sharing this patient's person key (for the chart)."""
    link = getattr(patient, "person_link", None)
    if link is None:
        return [patient]
    return list(Patient.objects.filter(person_link__person_key=link.person_key))
