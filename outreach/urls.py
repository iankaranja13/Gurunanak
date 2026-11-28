from django.urls import path

from outreach import views

app_name = "outreach"

urlpatterns = [
    path("camps/", views.camps, name="camps"),
    path("follow-ups/", views.follow_ups, name="follow_ups"),
]
