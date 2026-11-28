from django.contrib.auth import views as auth_views
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from core.models import AuditLog
from core.permissions import role_required
from core.roles import Role


class LoginView(auth_views.LoginView):
    template_name = "core/login.html"
    redirect_authenticated_user = True


def home(request: HttpRequest) -> HttpResponse:
    return render(request, "core/home.html")


@role_required(Role.ADMIN, Role.SUPERVISOR)
def audit_log(request: HttpRequest) -> HttpResponse:
    entries = AuditLog.objects.select_related("who")[:200]
    return render(request, "core/audit_log.html", {"entries": entries})
