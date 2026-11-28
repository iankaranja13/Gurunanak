from django.urls import path

from identity import views

app_name = "identity"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("register/matches/", views.register_matches, name="register_matches"),
    path("register/use/<int:pk>/", views.register_use_existing, name="register_use_existing"),
    path("review/", views.review_queue, name="review_queue"),
    path("review/<int:pk>/", views.review_detail, name="review_detail"),
    path("review/<int:pk>/decide/", views.review_decide, name="review_decide"),
    path("review/decision/<int:pk>/reverse/", views.review_reverse, name="review_reverse"),
    path("accuracy/", views.accuracy, name="accuracy"),
]
