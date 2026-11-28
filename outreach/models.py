"""outreach: Camp, CampReferral, FollowUp, ContactAttempt.

FROZEN at 00:45. Changes go through Nelson only.
"""

from django.conf import settings
from django.db import models


class Camp(models.Model):
    name = models.CharField(max_length=120)
    date = models.DateField()
    place = models.CharField(max_length=120)

    class Meta:
        ordering = ["-date"]

    def __str__(self) -> str:
        return f"{self.name} ({self.date:%d %b})"


class ReferralStatus(models.TextChoices):
    WAITING = "waiting", "Waiting"
    BOOKED = "booked", "Booked"
    UNREACHABLE = "unreachable", "Unreachable"


class CampReferral(models.Model):
    camp = models.ForeignKey(Camp, on_delete=models.CASCADE, related_name="referrals")
    participant_name = models.CharField(max_length=160)
    participant_phone = models.CharField(max_length=12, blank=True)
    participant_dob = models.DateField(null=True, blank=True)
    reason = models.CharField(max_length=200)
    referred_to = models.ForeignKey("frontdesk.Clinic", null=True, blank=True, on_delete=models.SET_NULL)
    linked_patient = models.ForeignKey("identity.Patient", null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=12, choices=ReferralStatus.choices, default=ReferralStatus.WAITING)


class FollowUpStatus(models.TextChoices):
    DUE = "due", "Due"
    DONE = "done", "Done"
    ESCALATED = "escalated", "Escalated — please verify"


class FollowUp(models.Model):
    """Created at discharge."""

    admission = models.ForeignKey("clinical.Admission", on_delete=models.CASCADE, related_name="follow_ups")
    patient = models.ForeignKey("identity.Patient", on_delete=models.PROTECT, related_name="follow_ups")
    due_date = models.DateField()
    next_clinic = models.ForeignKey("frontdesk.Clinic", null=True, blank=True, on_delete=models.SET_NULL)
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=10, choices=FollowUpStatus.choices, default=FollowUpStatus.DUE)

    class Meta:
        ordering = ["due_date"]


class Outcome(models.TextChoices):
    IMPROVED = "improved", "Improved"
    SAME = "same", "Same"
    WORSE = "worse", "Worse"
    RETURNED = "returned", "Returned to hospital"
    NO_ANSWER = "no_answer", "No answer"


class ContactAttempt(models.Model):
    """A call against a FollowUp or a CampReferral (exactly one is set)."""

    follow_up = models.ForeignKey(FollowUp, null=True, blank=True, on_delete=models.CASCADE, related_name="attempts")
    referral = models.ForeignKey(CampReferral, null=True, blank=True, on_delete=models.CASCADE, related_name="attempts")
    outcome = models.CharField(max_length=10, choices=Outcome.choices)
    service_rating = models.PositiveSmallIntegerField(null=True, blank=True)  # 1-5
    note = models.TextField(blank=True)
    time = models.DateTimeField(auto_now_add=True)
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ["-time"]
