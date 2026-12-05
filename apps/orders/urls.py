from django.urls import path

from . import views


app_name = "orders"
urlpatterns = [
    path("", views.history, name="history"),
    path("<uuid:reference>/", views.detail, name="detail"),
    path("<uuid:reference>/payment/", views.payment, name="payment"),
    path("<uuid:reference>/retry/", views.retry, name="retry"),
    path("<uuid:reference>/reconcile/", views.reconcile, name="reconcile"),
]
