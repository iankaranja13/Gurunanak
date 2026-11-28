from django.urls import path

from outreach import views

app_name = "outreach"

urlpatterns = [
    path("camps/", views.camps, name="camps"),
    path("follow-ups/", views.follow_ups, name="follow_ups"),
    path("follow-ups/<int:pk>/attempt/", views.follow_up_attempt, name="follow_up_attempt"),
    path("follow-ups/<int:pk>/resolve/", views.follow_up_resolve, name="follow_up_resolve"),
]
