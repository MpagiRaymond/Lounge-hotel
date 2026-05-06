from django.contrib import messages
from django.contrib.auth.views import LoginView, LogoutView, PasswordChangeView
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.views.generic import FormView, TemplateView, View

from .forms import (
    GuestForcePasswordChangeForm,
    GuestRegistrationForm,
    LoungeAuthenticationForm,
)
from .models import User


class LandingView(TemplateView):
    template_name = "pages/landing.html"


class LoungeLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoungeAuthenticationForm
    redirect_authenticated_user = True

    def get_success_url(self) -> str:
        user = self.request.user
        if getattr(user, "role", None) == User.ROLE_GUEST and getattr(
            user, "password_change_required", False
        ):
            return reverse("accounts:force_password_change")
        return str(super().get_success_url())

    def form_valid(self, form):
        return super().form_valid(form)


class GuestForcePasswordChangeView(PasswordChangeView):
    """Guests who were created at reception must set a new password before using the portal."""

    form_class = GuestForcePasswordChangeForm
    template_name = "accounts/force_password_change.html"
    success_url = reverse_lazy("hotel:guest_dashboard")

    def dispatch(self, request: HttpRequest, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:login")
        if getattr(request.user, "role", None) != User.ROLE_GUEST:
            return redirect("accounts:dashboard_redirect")
        if not getattr(request.user, "password_change_required", False):
            return redirect("hotel:guest_dashboard")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        User.objects.filter(pk=self.request.user.pk).update(
            password_change_required=False
        )
        messages.success(
            self.request,
            "Your new password is saved. Welcome to the guest portal.",
        )
        return response


class LoungeLogoutView(LogoutView):
    next_page = reverse_lazy("accounts:landing")


class GuestSignupView(FormView):
    form_class = GuestRegistrationForm
    template_name = "accounts/signup.html"
    success_url = reverse_lazy("accounts:login")

    def form_valid(self, form):
        form.save()
        messages.success(
            self.request, "Your guest account has been created. Please sign in."
        )
        return super().form_valid(form)


class DashboardRedirectView(View):
    """Route authenticated users by role."""

    def get(self, request: HttpRequest) -> HttpResponse:
        role = getattr(request.user, "role", User.ROLE_GUEST)
        if role == User.ROLE_MANAGER:
            return redirect("hotel:manager_dashboard")
        if role == User.ROLE_RECEPTIONIST:
            return redirect("hotel:receptionist_dashboard")
        if role == User.ROLE_HOUSEKEEPER:
            return redirect("hotel:housekeeper_dashboard")
        return redirect("hotel:guest_dashboard")
