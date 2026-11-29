from django.urls import path

from outreach import views

app_name = "outreach"

urlpatterns = [
    path("camps/", views.camps, name="camps"),
    path("camps/referral/<int:pk>/link/", views.camp_referral_link, name="camp_referral_link"),
    path("camps/referral/<int:pk>/register/", views.camp_referral_register, name="camp_referral_register"),
    path("camps/referral/<int:pk>/status/", views.camp_referral_status, name="camp_referral_status"),
    path("follow-ups/", views.follow_ups, name="follow_ups"),
    path("follow-ups/<int:pk>/attempt/", views.follow_up_attempt, name="follow_up_attempt"),
    path("follow-ups/<int:pk>/resolve/", views.follow_up_resolve, name="follow_up_resolve"),
]
