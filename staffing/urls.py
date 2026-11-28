from django.urls import path

from staffing import views

app_name = "staffing"

urlpatterns = [
    path("roster/", views.roster, name="roster"),
    path("shift/<int:pk>/", views.shift_panel, name="shift_panel"),
    path("shift/<int:pk>/sick-call/", views.sick_call, name="sick_call"),
    path("shift/<int:pk>/offer/", views.offer_next, name="offer_next"),
    path("offer/<int:pk>/respond/", views.respond_offer, name="respond_offer"),
    path("leave/", views.leave, name="leave"),
    path("leave/<int:pk>/decide/", views.leave_decide, name="leave_decide"),
]
