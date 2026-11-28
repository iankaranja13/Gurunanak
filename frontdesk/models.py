"""frontdesk: Clinic, AppointmentSlot, BookingRequest.

FROZEN at 00:45. Changes go through Nelson only.
"""

from django.conf import settings
from django.db import models


class Clinic(models.Model):
    name = models.CharField(max_length=80, unique=True)  # "Paediatrics"
    department = models.ForeignKey("clinical.Department", on_delete=models.PROTECT, related_name="clinics")
    keywords_en = models.JSONField(default=list, blank=True)  # ["child", "baby", "paediatric"]
    keywords_sw = models.JSONField(default=list, blank=True)  # ["watoto", "mtoto", "kliniki ya watoto"]

    def __str__(self) -> str:
        return self.name


class AppointmentSlot(models.Model):
    clinic = models.ForeignKey(Clinic, on_delete=models.CASCADE, related_name="slots")
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    start = models.DateTimeField()
    end = models.DateTimeField()
    booked_patient = models.ForeignKey(
        "identity.Patient", null=True, blank=True, on_delete=models.SET_NULL, related_name="appointments"
    )

    class Meta:
        ordering = ["start"]


class Channel(models.TextChoices):
    PHONE = "phone", "Phone"
    WALK_IN = "walk_in", "Walk-in"


class BookingStatus(models.TextChoices):
    NEW = "new", "New"
    CONFIRMED = "confirmed", "Confirmed"
    CANCELLED = "cancelled", "Cancelled"


class BookingRequest(models.Model):
    channel = models.CharField(max_length=10, choices=Channel.choices)
    raw_text = models.TextField()  # English or Kiswahili, typed by staff
    language = models.CharField(max_length=5, default="en")
    caller_name = models.CharField(max_length=160, blank=True)
    caller_phone = models.CharField(max_length=12, blank=True)
    patient = models.ForeignKey("identity.Patient", null=True, blank=True, on_delete=models.SET_NULL)
    matched_clinic = models.ForeignKey(Clinic, null=True, blank=True, on_delete=models.SET_NULL)
    slot = models.OneToOneField(AppointmentSlot, null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=10, choices=BookingStatus.choices, default=BookingStatus.NEW)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
