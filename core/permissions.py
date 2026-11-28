"""Server-side permission checks. Every view uses one of these — hiding a button is not enough.

from core.permissions import role_required
from core.roles import Role

@role_required(Role.RECEPTIONIST, Role.ADMIN)
def register(request): ...
"""

from collections.abc import Callable
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse

from core.roles import CLINICAL_ROLES


def role_required(*roles: str) -> Callable:
    allowed = frozenset(roles)

    def decorator(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
        @wraps(view)
        def wrapper(request: HttpRequest, *args, **kwargs) -> HttpResponse:
            if not request.user.is_authenticated or request.user.role not in allowed:
                raise PermissionDenied
            return view(request, *args, **kwargs)

        wrapper.allowed_roles = allowed
        return wrapper

    return decorator


def can_see_clinical(user) -> bool:
    """Use in templates and querysets before showing diagnoses, results or notes."""
    return getattr(user, "is_authenticated", False) and user.role in CLINICAL_ROLES
