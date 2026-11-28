"""clinical: Department, Ward, Bed, Admission, Visit, ClinicalNote,
ServiceCatalogue, ServiceAlias, LabOrder, LabStatusEvent.

FROZEN at 00:45. Changes go through Nelson only.
"""

from django.conf import settings
from django.db import models


class Department(models.Model):
    name = models.CharField(max_length=80, unique=True)

    def __str__(self) -> str:
        return self.name


class Ward(models.Model):
    name = models.CharField(max_length=40, unique=True)  # "Ward B"
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="wards")
    required_skills = models.JSONField(default=list, blank=True)  # ["adult_medical", "iv_cannulation"]

    def __str__(self) -> str:
        return self.name


class Bed(models.Model):
    ward = models.ForeignKey(Ward, on_delete=models.CASCADE, related_name="beds")
    label = models.CharField(max_length=10)  # "B-04"

    class Meta:
        ordering = ["ward", "label"]
        constraints = [models.UniqueConstraint(fields=["ward", "label"], name="uniq_bed_label")]

    def __str__(self) -> str:
        return self.label


class Admission(models.Model):
    patient = models.ForeignKey("identity.Patient", on_delete=models.PROTECT, related_name="admissions")
    bed = models.ForeignKey(Bed, on_delete=models.PROTECT, related_name="admissions")
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    diagnosis = models.CharField(max_length=200, blank=True)  # clinical roles only
    admitted_at = models.DateTimeField()
    discharged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-admitted_at"]


class Visit(models.Model):
    patient = models.ForeignKey("identity.Patient", on_delete=models.PROTECT, related_name="visits")
    clinic = models.ForeignKey("frontdesk.Clinic", on_delete=models.PROTECT, related_name="visits")
    clinician = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    time = models.DateTimeField()

    class Meta:
        ordering = ["-time"]


class NoteStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SIGNED = "signed", "Signed"


class ClinicalNote(models.Model):
    """sections = {"complaint": "...", "history": "...", "examination": "...", "plan": "..."}"""

    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name="notes")
    raw_text = models.TextField()
    sections = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=NoteStatus.choices, default=NoteStatus.DRAFT)
    signed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    signed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class ServiceCatalogue(models.Model):
    """Standard test names. CBC, FBC and Full Haemogram all point to 'Full Blood Count'."""

    code = models.CharField(max_length=20, unique=True)
    standard_name = models.CharField(max_length=120)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="services")
    expected_turnaround_hours = models.PositiveSmallIntegerField(default=24)

    def __str__(self) -> str:
        return self.standard_name


class ServiceAlias(models.Model):
    service = models.ForeignKey(ServiceCatalogue, on_delete=models.CASCADE, related_name="aliases")
    alias = models.CharField(max_length=120)
    language = models.CharField(max_length=5, default="en")  # "en" | "sw"

    class Meta:
        constraints = [models.UniqueConstraint(fields=["alias", "language"], name="uniq_service_alias")]


class LabStep(models.TextChoices):
    ORDERED = "ordered", "Ordered"
    COLLECTED = "collected", "Sample collected"
    PROCESSING = "processing", "Processing"
    READY = "ready", "Ready"
    REVIEWED = "reviewed", "Reviewed"


class LabOrder(models.Model):
    patient = models.ForeignKey("identity.Patient", on_delete=models.PROTECT, related_name="lab_orders")
    service = models.ForeignKey(ServiceCatalogue, on_delete=models.PROTECT, related_name="orders")
    original_name = models.CharField(max_length=120)  # as typed, e.g. "FBC"
    ordered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    ordered_at = models.DateTimeField()
    result = models.TextField(blank=True)  # clinical roles only — reception never sees this

    class Meta:
        ordering = ["-ordered_at"]


class LabStatusEvent(models.Model):
    order = models.ForeignKey(LabOrder, on_delete=models.CASCADE, related_name="events")
    step = models.CharField(max_length=12, choices=LabStep.choices)
    time = models.DateTimeField()
    desk = models.CharField(max_length=60, blank=True)  # "Lab reception, ground floor"

    class Meta:
        ordering = ["time"]
