"""pharmacy: MedicineRequest.

FROZEN at 00:45. Changes go through Nelson only.
"""

from django.conf import settings
from django.db import models


class RequestStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"
    APPROVED = "approved", "Approved"
    RETURNED = "returned", "Returned"


class MedicineRequest(models.Model):
    """Request to add a medicine to the approved list."""

    medicine = models.CharField(max_length=120)
    strength = models.CharField(max_length=40, blank=True)
    form = models.CharField(max_length=40, blank=True)  # tablet, syrup, injection...
    reason = models.TextField(blank=True)
    attachment = models.FileField(upload_to="medicine_requests/", blank=True)
    missing_fields = models.JSONField(default=list, blank=True)  # the fix list
    status = models.CharField(max_length=10, choices=RequestStatus.choices, default=RequestStatus.DRAFT)
    return_reason = models.TextField(blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
