"""identity: Patient, MatchCandidate, MatchDecision, PersonLink, IdentifierSequence.

FROZEN at 00:45. Changes go through Nelson only.
Source records are never edited or merged. Links sit on top ("flag, never merge").
"""

import uuid

from django.conf import settings
from django.db import models


class Sex(models.TextChoices):
    FEMALE = "F", "Female"
    MALE = "M", "Male"
    UNKNOWN = "U", "Unknown"


class IdentifierSequence(models.Model):
    """Row-locked counter for GNH-YYYY-XXXX. Use identity.services.next_gnh_id()."""

    name = models.CharField(max_length=32)  # "patient"
    year = models.PositiveIntegerField()
    last_value = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["name", "year"], name="uniq_sequence_name_year")]


class Patient(models.Model):
    gnh_id = models.CharField("Patient ID", max_length=16, unique=True)  # GNH-2026-0142
    first_name = models.CharField(max_length=80)
    middle_name = models.CharField(max_length=80, blank=True)
    last_name = models.CharField(max_length=80)
    date_of_birth = models.DateField(null=True, blank=True)
    dob_is_estimated = models.BooleanField(default=False)  # placeholder DOBs count for less
    sex = models.CharField(max_length=1, choices=Sex.choices, default=Sex.UNKNOWN)
    phone = models.CharField(max_length=12, blank=True)  # always stored as 2547xxxxxxxx
    national_id = models.CharField(max_length=20, null=True, blank=True)
    next_of_kin_name = models.CharField(max_length=160, blank=True)
    next_of_kin_phone = models.CharField(max_length=12, blank=True)
    next_of_kin_relationship = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["last_name", "first_name"]

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.first_name, self.middle_name, self.last_name) if p)

    def __str__(self) -> str:
        return f"{self.full_name} ({self.gnh_id})"


class Band(models.TextChoices):
    LIKELY = "likely", "Likely same person"
    REVIEW = "review", "Needs review"
    DIFFERENT = "different", "Different people"


class MatchCandidate(models.Model):
    """A scored pair produced by the resolver. reasons = points per field (JSON)."""

    patient_a = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="+")
    patient_b = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="+")
    score = models.PositiveSmallIntegerField()  # 0-100
    band = models.CharField(max_length=10, choices=Band.choices)
    reasons = models.JSONField(default=dict)  # {"phone": {"points": 30, "note": "same phone"}, ...}
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-score"]
        constraints = [models.UniqueConstraint(fields=["patient_a", "patient_b"], name="uniq_candidate_pair")]


class Decision(models.TextChoices):
    LINK = "link", "Link"
    KEEP_SEPARATE = "separate", "Keep separate"
    NOT_SURE = "unsure", "Not sure"


class MatchDecision(models.Model):
    """Staff decision on a candidate. Reversal sets reversed_at; rows are never deleted."""

    candidate = models.ForeignKey(MatchCandidate, on_delete=models.CASCADE, related_name="decisions")
    decision = models.CharField(max_length=10, choices=Decision.choices)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    note = models.TextField(blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)
    reversed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-decided_at"]


class PersonLink(models.Model):
    """One row per patient record. Records sharing a person_key are the same person."""

    patient = models.OneToOneField(Patient, on_delete=models.CASCADE, related_name="person_link")
    person_key = models.UUIDField(default=uuid.uuid4, db_index=True)
    decision = models.ForeignKey(MatchDecision, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)
