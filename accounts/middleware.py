from django.shortcuts import redirect
from django.urls import reverse

from accounts.models import User


class ForcePasswordChangeMiddleware:
    """Guests created at reception must change password before using the hotel portal."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and getattr(user, "role", None) == User.ROLE_GUEST:
            if getattr(user, "password_change_required", False):
                path = request.path
                if path.startswith("/force-password-change/") or path.startswith(
                    "/logout/"
                ):
                    return self.get_response(request)
                if path.startswith("/static/") or path.startswith("/media/"):
                    return self.get_response(request)
                return redirect(reverse("accounts:force_password_change"))

        return self.get_response(request)
