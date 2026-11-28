"""The one way to write the audit log.

Call it for every link, registration choice, review decision, status change and cover assignment:

    from core.audit import log
    log(request.user, "identity.link", obj=decision, score=86, band="likely")
"""

from typing import Any

from django.db import models

from core.models import AuditLog


def log(user: Any, action: str, obj: models.Model | None = None, **details: Any) -> AuditLog:
    return AuditLog.objects.create(
        who=user if getattr(user, "is_authenticated", False) else None,
        action=action,
        object_type=obj._meta.label if obj is not None else "",
        object_id=str(obj.pk) if obj is not None else "",
        details=details,
    )
