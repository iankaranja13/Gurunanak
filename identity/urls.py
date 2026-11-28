from django.urls import path

from identity import views

app_name = "identity"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("register/check/", views.register_check, name="register_check"),
    path("review/", views.review_queue, name="review_queue"),
    path("review/<int:pk>/", views.review_detail, name="review_detail"),
    path("review/<int:pk>/decide/", views.review_decide, name="review_decide"),
    path("review/decision/<int:pk>/reverse/", views.review_reverse, name="review_reverse"),
    path("accuracy/", views.accuracy, name="accuracy"),
]
