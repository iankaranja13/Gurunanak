from django.urls import path

from pharmacy import views

app_name = "pharmacy"

urlpatterns = [
    path("medicine-requests/", views.medicine_requests, name="medicine_requests"),
]
