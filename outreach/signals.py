"""Discharge creates a follow-up task (problem 2).

Whoever discharges an admission (ward board, admin, seed script) just sets Admission.discharged_at.
This hook notices the change and creates the FollowUp, so no other app needs to call outreach.
"""

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from clinical.models import Admission


@receiver(pre_save, sender=Admission, dispatch_uid="outreach_admission_pre_save")
def _remember_discharge(sender, instance: Admission, **kwargs) -> None:
    was_discharged = False
    if instance.pk:
        was_discharged = Admission.objects.filter(pk=instance.pk, discharged_at__isnull=False).exists()
    instance._outreach_was_discharged = was_discharged


@receiver(post_save, sender=Admission, dispatch_uid="outreach_admission_post_save")
def _create_follow_up_on_discharge(sender, instance: Admission, raw: bool = False, **kwargs) -> None:
    if raw or instance.discharged_at is None or getattr(instance, "_outreach_was_discharged", False):
        return
    from outreach.services import create_follow_up_for_admission

    create_follow_up_for_admission(instance)
