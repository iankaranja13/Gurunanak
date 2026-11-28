from django.urls import path

from frontdesk import views

app_name = "frontdesk"

urlpatterns = [
    path("bookings/", views.bookings, name="bookings"),
]
