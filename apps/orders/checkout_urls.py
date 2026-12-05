from django.urls import path

from . import views


app_name = "checkout"
urlpatterns = [
    path("", views.checkout, name="shipping"),
    path("review/", views.review, name="review"),
    path("pay/", views.pay, name="pay"),
]
