from django.contrib.auth import views as auth
from django.urls import path, reverse_lazy

from . import views
from .forms import CustomerLoginForm

app_name = "accounts"
urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", auth.LoginView.as_view(
        template_name="accounts/login.html", authentication_form=CustomerLoginForm,
    ), name="login"),
    path("logout/", auth.LogoutView.as_view(next_page="catalog:home"), name="logout"),
    path("profile/", views.profile, name="profile"),
    path(
        "password/change/",
        auth.PasswordChangeView.as_view(
            template_name="accounts/change.html", success_url=reverse_lazy("accounts:change_done")
        ),
        name="change",
    ),
    path(
        "password/changed/",
        auth.PasswordChangeDoneView.as_view(template_name="accounts/change_done.html"),
        name="change_done",
    ),
    path(
        "password/reset/",
        auth.PasswordResetView.as_view(
            template_name="accounts/reset.html",
            email_template_name="accounts/reset_email.txt",
            subject_template_name="accounts/reset_subject.txt",
            success_url=reverse_lazy("accounts:reset_sent"),
        ),
        name="reset",
    ),
    path(
        "password/reset/sent/",
        auth.PasswordResetDoneView.as_view(template_name="accounts/reset_sent.html"),
        name="reset_sent",
    ),
    path(
        "password/reset/<uidb64>/<token>/",
        auth.PasswordResetConfirmView.as_view(
            template_name="accounts/reset_confirm.html", success_url=reverse_lazy("accounts:reset_done")
        ),
        name="reset_confirm",
    ),
    path(
        "password/reset/complete/",
        auth.PasswordResetCompleteView.as_view(template_name="accounts/reset_done.html"),
        name="reset_done",
    ),
]
