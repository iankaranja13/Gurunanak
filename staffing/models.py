"""staffing: Staff, Shift, LeaveRequest, CoverOffer.

FROZEN at 00:45. Changes go through Nelson only.
"""

from django.conf import settings
from django.db import models

from core.roles import Role


class Staff(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=160)
    role = models.CharField(max_length=20, choices=Role.choices)
    ward = models.ForeignKey("clinical.Ward", null=True, blank=True, on_delete=models.SET_NULL, related_name="staff")
    skills = models.JSONField(default=list, blank=True)
    weekly_cap_hours = models.PositiveSmallIntegerField(null=True, blank=True)  # null = core setting
    phone = models.CharField(max_length=12, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ShiftStatus(models.TextChoices):
    COVERED = "covered", "Covered"
    UNCOVERED = "uncovered", "Uncovered"


class Shift(models.Model):
    ward = models.ForeignKey("clinical.Ward", on_delete=models.CASCADE, related_name="shifts")
    staff = models.ForeignKey(Staff, null=True, blank=True, on_delete=models.SET_NULL, related_name="shifts")
    start = models.DateTimeField()
    end = models.DateTimeField()
    status = models.CharField(max_length=10, choices=ShiftStatus.choices, default=ShiftStatus.COVERED)
    is_extra = models.BooleanField(default=False)  # picked up as cover — used for fairness

    class Meta:
        ordering = ["start"]


class LeaveType(models.TextChoices):
    ANNUAL = "annual", "Annual"
    SICK = "sick", "Sick"
    OTHER = "other", "Other"


class LeaveStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class LeaveRequest(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="leave")
    start_date = models.DateField()
    end_date = models.DateField()
    type = models.CharField(max_length=10, choices=LeaveType.choices)
    status = models.CharField(max_length=10, choices=LeaveStatus.choices, default=LeaveStatus.PENDING)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)


class OfferStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACCEPTED = "accepted", "Accepted"
    DECLINED = "declined", "Declined"
    EXPIRED = "expired", "Expired"


class CoverOffer(models.Model):
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="offers")
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="offers")
    rank = models.PositiveSmallIntegerField()
    reasons = models.JSONField(default=list)  # ["Ward B skills", "11h rest", "2 extra shifts this month"]
    status = models.CharField(max_length=10, choices=OfferStatus.choices, default=OfferStatus.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["shift", "rank"]
