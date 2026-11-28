from django.urls import path

from pharmacy import views

app_name = "pharmacy"

urlpatterns = [
    path("medicine-requests/", views.medicine_requests, name="medicine_requests"),
    path("medicine-requests/check/", views.check, name="check"),
    path("medicine-requests/<int:pk>/edit/", views.edit, name="edit"),
    path("medicine-requests/<int:pk>/decide/", views.decide, name="decide"),
]
