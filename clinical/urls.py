from django.urls import path

from clinical import views

app_name = "clinical"

urlpatterns = [
    path("wards/", views.ward_board, name="ward_board"),
    path("chart/", views.chart_search, name="chart_search"),
    path("lab-status/", views.lab_status, name="lab_status"),
    path("lab-status/<int:pk>/", views.lab_order_detail, name="lab_order_detail"),
    path("lab-status/<int:pk>/advance/", views.lab_advance, name="lab_advance"),
    path("notes/", views.visit_notes, name="visit_notes"),
]
