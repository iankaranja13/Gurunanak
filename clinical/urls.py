from django.urls import path

from clinical import views

app_name = "clinical"

urlpatterns = [
    path("wards/", views.ward_board, name="ward_board"),
    path("chart/", views.chart_search, name="chart_search"),
    path("chart/source/<slug:kind>/<int:pk>/", views.chart_source, name="chart_source"),
    path("chart/<str:gnh_id>/", views.chart_detail, name="chart_detail"),
    path("lab-status/", views.lab_status, name="lab_status"),
    path("notes/", views.visit_notes, name="visit_notes"),
]
