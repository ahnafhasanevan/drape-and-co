from django.urls import path

from . import views


app_name = "payments"
urlpatterns = [
    path("ssl/return/", views.return_from_gateway, name="return"),
    path("ssl/ipn/", views.ipn, name="ipn"),
    path("simulate/<uuid:attempt_id>/", views.simulate, name="simulate"),
]
