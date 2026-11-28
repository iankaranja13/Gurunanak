"""The seven roles from the proposal. Import from here; never hardcode role strings."""

from django.db import models


class Role(models.TextChoices):
    RECEPTIONIST = "receptionist", "Receptionist"
    NURSE = "nurse", "Nurse"
    DOCTOR = "doctor", "Doctor"
    LAB = "lab", "Lab"
    PHARMACIST = "pharmacist", "Pharmacist"
    SUPERVISOR = "supervisor", "Supervisor"
    ADMIN = "admin", "Admin"


# Roles allowed to see diagnoses, results and clinical notes.
# Reception and other non-clinical roles NEVER see these — including in search and banners.
CLINICAL_ROLES = frozenset({Role.NURSE, Role.DOCTOR, Role.LAB})

ALL_ROLES = frozenset(Role.values)
