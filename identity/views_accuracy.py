"""identity views — owner: Rich."""

from django.http import HttpRequest, HttpResponse

from core.permissions import role_required
from core.placeholder import placeholder
from core.roles import Role


@role_required(Role.RECEPTIONIST, Role.NURSE, Role.DOCTOR, Role.LAB, Role.PHARMACIST, Role.SUPERVISOR, Role.ADMIN)
def accuracy(request: HttpRequest) -> HttpResponse:
    # Owner: Rich. Replace this placeholder with the real screen.
    return placeholder(
        request,
        title="Accuracy",
        owner="Rich",
        problem="Resolver precision and recall on planted duplicates",
        todo=[
            "Call identity.accuracy.precision_recall()",
            "Show precision, recall and the confusion counts",
        ],
    )
