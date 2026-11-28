from django.urls import path

from outreach import views

app_name = "outreach"

urlpatterns = [
    path("camps/", views.camps, name="camps"),
    path("camps/<int:pk>/", views.camp_detail, name="camp_detail"),
    path("referrals/<int:pk>/", views.referral_detail, name="referral_detail"),
    path("referrals/<int:pk>/link/", views.referral_link, name="referral_link"),
    path("referrals/<int:pk>/unlink/", views.referral_unlink, name="referral_unlink"),
    path("referrals/<int:pk>/status/", views.referral_status, name="referral_status"),
    path("referrals/<int:pk>/no-answer/", views.referral_no_answer, name="referral_no_answer"),
    path("follow-ups/", views.follow_ups, name="follow_ups"),
    path("follow-ups/<int:pk>/", views.follow_up_detail, name="follow_up_detail"),
    path("admissions/<int:pk>/discharge/", views.discharge, name="discharge"),
]
