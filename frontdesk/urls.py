from django.urls import path

from frontdesk import views

app_name = "frontdesk"

urlpatterns = [
    path("bookings/", views.bookings, name="bookings"),
    path("bookings/suggest/", views.booking_suggest, name="booking_suggest"),
    path("bookings/<int:pk>/", views.booking_detail, name="booking_detail"),
    path("bookings/<int:pk>/clinic/", views.booking_set_clinic, name="booking_set_clinic"),
    path("bookings/<int:pk>/confirm/", views.booking_confirm, name="booking_confirm"),
    path("bookings/<int:pk>/check-in/", views.booking_checkin, name="booking_checkin"),
    path("bookings/<int:pk>/cancel/", views.booking_cancel, name="booking_cancel"),
]
