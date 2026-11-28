"""core: User + Role, AuditLog, Setting.

FROZEN at 00:45. Changes go through Nelson only.
"""

from django.contrib.auth.models import AbstractUser
from django.db import models

from core.roles import CLINICAL_ROLES, Role


class User(AbstractUser):
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.RECEPTIONIST)

    @property
    def is_clinical(self) -> bool:
        return self.role in CLINICAL_ROLES

    def __str__(self) -> str:
        return self.get_full_name() or self.username


class AuditLog(models.Model):
    """Append-only. Write through core.audit.log(), never .save() directly."""

    who = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_entries")
    action = models.CharField(max_length=64)  # e.g. "identity.link", "staffing.cover_assigned"
    object_type = models.CharField(max_length=64, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    time = models.DateTimeField(auto_now_add=True, db_index=True)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-time"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError("AuditLog entries are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("AuditLog entries cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.time:%Y-%m-%d %H:%M} {self.who} {self.action}"


class Setting(models.Model):
    """Tunable rules shown in the app as assumptions. Read via core.settings_store.get()."""

    key = models.CharField(max_length=64, unique=True)
    value = models.JSONField()
    label = models.CharField(max_length=200, blank=True)
    is_assumption = models.BooleanField(default=True)

    def __str__(self) -> str:
        return f"{self.key}={self.value}"
