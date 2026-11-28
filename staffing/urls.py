from django.urls import path

from staffing import views

app_name = "staffing"

urlpatterns = [
    path("roster/", views.roster, name="roster"),
    path("leave/", views.leave, name="leave"),
]
