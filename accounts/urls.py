from django.urls import path

from .views import (
    DashboardRedirectView,
    GuestForcePasswordChangeView,
    GuestSignupView,
    LandingView,
    LoungeLoginView,
    LoungeLogoutView,
)

app_name = "accounts"

urlpatterns = [
    path("", LandingView.as_view(), name="landing"),
    path("login/", LoungeLoginView.as_view(), name="login"),
    path("signup/", GuestSignupView.as_view(), name="signup"),
    path("logout/", LoungeLogoutView.as_view(), name="logout"),
    path(
        "force-password-change/",
        GuestForcePasswordChangeView.as_view(),
        name="force_password_change",
    ),
    path("portal/", DashboardRedirectView.as_view(), name="dashboard_redirect"),
]
