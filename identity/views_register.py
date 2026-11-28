"""identity views — owner: Ian."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.RECEPTIONIST, Role.ADMIN)
def register(request: HttpRequest) -> HttpResponse:
    # Owner: Ian. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Register patient",
        owner="Ian",
        problem="Problem 1 — registration with live duplicate check",
        todo=[
            "HTMX search as reception types (name, phone or ID)",
            "Show possible matches with score and reasons before creating",
            "GNH-YYYY-XXXX via identity.services.next_gnh_id()",
            "Log the choice with core.audit.log()",
        ],
    )
