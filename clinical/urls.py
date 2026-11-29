from django.urls import path

from clinical import views

app_name = "clinical"

urlpatterns = [
    path("wards/", views.ward_board, name="ward_board"),
    path("wards/admit/", views.ward_admit, name="ward_admit"),
    path("wards/discharge/<int:admission_id>/", views.ward_discharge, name="ward_discharge"),
    path("chart/", views.chart_search, name="chart_search"),
    path("chart/source/<slug:kind>/<int:pk>/", views.chart_source, name="chart_source"),
    path("chart/<str:gnh_id>/", views.chart_detail, name="chart_detail"),
    path("chart/<str:gnh_id>/order-lab/", views.chart_order_lab, name="chart_order_lab"),
    path("chart/<str:gnh_id>/start-visit/", views.chart_start_visit, name="chart_start_visit"),
    path("lab-status/", views.lab_status, name="lab_status"),
    path("lab-status/<int:pk>/", views.lab_order_detail, name="lab_order_detail"),
    path("lab-status/<int:pk>/advance/", views.lab_advance, name="lab_advance"),
    path("notes/", views.visit_notes, name="visit_notes"),
    path("notes/visit/<int:visit_id>/", views.note_start, name="note_start"),
    path("notes/preview/", views.note_preview, name="note_preview"),
    path("notes/<int:note_id>/", views.note_edit, name="note_edit"),
]
