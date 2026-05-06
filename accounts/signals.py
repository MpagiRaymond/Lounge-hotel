from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .models import LoginLog


def _client_ip(meta: dict) -> str | None:
    xff = meta.get("HTTP_X_FORWARDED_FOR")
    if xff:
        candidate = xff.split(",")[0].strip()
    else:
        candidate = meta.get("REMOTE_ADDR")
    return candidate


@receiver(user_logged_in)
def log_successful_login(sender, request, user, **kwargs):
    ip_raw = _client_ip(request.META)
    LoginLog.objects.create(
        user=user,
        ip_address=ip_raw if _looks_like_ip(ip_raw) else None,
        browser_agent=(request.META.get("HTTP_USER_AGENT") or "")[:500],
    )


def _looks_like_ip(ip: str | None) -> bool:
    if not ip:
        return False
    return "." in ip or ":" in ip
