"""clinical views — owner: Mike."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.NURSE, Role.DOCTOR, Role.LAB)
def chart_search(request: HttpRequest) -> HttpResponse:
    # Owner: Mike. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Patient chart",
        owner="Mike",
        problem="Problems 1 and 3 — one chart across linked records",
        todo=[
            "One page across linked records, newest first, each line linked to source",
            "Test names via clinical.terms.standard_name() with original in small text",
            "Open items say 'no review recorded, please verify'",
        ],
    )
