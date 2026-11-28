"""Temporary 'not built yet' screen. Owners replace their placeholder() call with the real view."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


def placeholder(request: HttpRequest, *, title: str, owner: str, problem: str, todo: list[str]) -> HttpResponse:
    return render(
        request,
        "core/placeholder.html",
        {"title": title, "owner": owner, "problem": problem, "todo": todo},
    )
