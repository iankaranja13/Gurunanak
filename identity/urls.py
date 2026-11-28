from django.urls import path

from identity import views

app_name = "identity"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("review/", views.review_queue, name="review_queue"),
    path("accuracy/", views.accuracy, name="accuracy"),
]
