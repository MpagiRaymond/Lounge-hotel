from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect


def role_required(*acceptable_roles):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("accounts:login")

            role = getattr(request.user, "role", None)
            if role not in acceptable_roles:
                messages.error(request, "You do not have access to LOUNGE HOTEL for that portal.")
                return redirect("accounts:landing")

            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
