"""Optional WhatsApp (Twilio) outbound alerts for staff phones.

Configure with environment variables (see lounge_hotel/settings.py). When not
configured, all sends are skipped safely (demo-friendly).
"""

from __future__ import annotations

import base64
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import TYPE_CHECKING

from django.conf import settings

if TYPE_CHECKING:
    from accounts.models import User

logger = logging.getLogger(__name__)


def whatsapp_enabled() -> bool:
    return getattr(settings, "WHATSAPP_ENABLED", False) and bool(
        getattr(settings, "TWILIO_ACCOUNT_SID", "")
        and getattr(settings, "TWILIO_AUTH_TOKEN", "")
        and getattr(settings, "TWILIO_WHATSAPP_FROM", "")
    )


def normalize_whatsapp_to(raw: str) -> str | None:
    """Return Twilio-style recipient, e.g. whatsapp:+2567XXXXXXXX, or None."""
    p = (raw or "").replace(" ", "").replace("-", "")
    if not p:
        return None
    if p.lower().startswith("whatsapp:"):
        rest = p.split(":", 1)[1]
        if not rest.startswith("+"):
            rest = "+" + rest.lstrip("+")
        return f"whatsapp:{rest}"
    if p.startswith("+"):
        return f"whatsapp:{p}"
    cc = getattr(settings, "WHATSAPP_DEFAULT_COUNTRY_CODE", "256")
    if p.startswith("0"):
        return f"whatsapp:+{cc}{p[1:]}"
    digits = "".join(c for c in p if c.isdigit())
    if not digits:
        return None
    return f"whatsapp:+{cc}{digits}"


def send_whatsapp_text(to_address: str, body: str) -> dict:
    """POST to Twilio Messages API. to_address must be like whatsapp:+256...."""
    if not whatsapp_enabled():
        return {"ok": False, "skipped": True, "reason": "whatsapp_not_configured"}
    sid = settings.TWILIO_ACCOUNT_SID
    token = settings.TWILIO_AUTH_TOKEN
    frm = settings.TWILIO_WHATSAPP_FROM
    data = urllib.parse.urlencode(
        {
            "To": to_address,
            "From": frm,
            "Body": (body or "")[:1600],
        }
    ).encode()
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Authorization": "Basic "
            + base64.b64encode(f"{sid}:{token}".encode()).decode(),
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            if resp.status in (200, 201):
                return {"ok": True, "status": resp.status, "response": raw[:500]}
            return {"ok": False, "status": resp.status, "response": raw[:500]}
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace") if e.fp else ""
        logger.warning("Twilio WhatsApp HTTPError %s: %s", e.code, err_body[:400])
        return {"ok": False, "error": f"http_{e.code}", "detail": err_body[:400]}
    except OSError as e:
        logger.warning("Twilio WhatsApp request failed: %s", e)
        return {"ok": False, "error": str(e)}


def _send_to_user_phone(user: User, body: str) -> None:
    phone = getattr(user, "phone", "") or ""
    to = normalize_whatsapp_to(phone)
    if not to:
        logger.debug("Skip WhatsApp: user %s has no normalizable phone", user.pk)
        return
    result = send_whatsapp_text(to, body)
    if not result.get("ok") and not result.get("skipped"):
        logger.warning("WhatsApp send failed for user %s: %s", user.pk, result)


def notify_staff_dm_recipient(*, recipient: User, sender: User, snippet: str) -> None:
    """WhatsApp the recipient when a colleague sends a staff DM."""
    site = getattr(settings, "HOTEL_SITE_NAME", "LOUNGE HOTEL")
    who = sender.get_full_name() or sender.username
    unread = 0
    try:
        from hotel.models import StaffDirectMessage

        unread = StaffDirectMessage.objects.filter(
            recipient=recipient, read_at__isnull=True
        ).count()
    except Exception:
        pass
    body = (
        f"{site} — Staff message from {who}.\n"
        f"You have {unread} unread staff message(s) waiting. Open Staff messages in the portal.\n"
        f"Preview: {(snippet or '').strip()[:200]}"
    )
    _send_to_user_phone(recipient, body)


def _staff_with_phone_roles():
    from accounts.models import User

    return User.objects.filter(
        role__in=(User.ROLE_MANAGER, User.ROLE_RECEPTIONIST, User.ROLE_HOUSEKEEPER)
    ).exclude(phone="")


def notify_staff_whatsapp_complaint(*, guest_name: str, subject: str, details_preview: str) -> None:
    site = getattr(settings, "HOTEL_SITE_NAME", "LOUNGE HOTEL")
    body = (
        f"{site} — New guest complaint.\n"
        f"Guest: {guest_name}\n"
        f"Subject: {subject}\n"
        f"Details: {(details_preview or '')[:400]}"
    )
    for u in _staff_with_phone_roles().iterator():
        _send_to_user_phone(u, body)


def notify_staff_whatsapp_service_request(*, guest_name: str, part_label: str, detail: str) -> None:
    site = getattr(settings, "HOTEL_SITE_NAME", "LOUNGE HOTEL")
    body = (
        f"{site} — New service request.\n"
        f"Guest: {guest_name}\n"
        f"Request: {part_label}\n"
        f"Detail: {(detail or '')[:400]}"
    )
    for u in _staff_with_phone_roles().iterator():
        _send_to_user_phone(u, body)


def notify_staff_whatsapp_guest_feedback(*, guest_name: str, snippet: str) -> None:
    site = getattr(settings, "HOTEL_SITE_NAME", "LOUNGE HOTEL")
    body = (
        f"{site} — New guest reflection / comment.\n"
        f"Guest: {guest_name}\n"
        f"Preview: {(snippet or '')[:500]}"
    )
    for u in _staff_with_phone_roles().iterator():
        _send_to_user_phone(u, body)


def notify_staff_whatsapp_experience_hold(
    *, guest_name: str, item_title: str, ref: str, party: int, when: str
) -> None:
    site = getattr(settings, "HOTEL_SITE_NAME", "LOUNGE HOTEL")
    body = (
        f"{site} — Experience reservation (simulated deposit).\n"
        f"Guest: {guest_name}\n"
        f"Experience: {item_title}\n"
        f"Party: {party} · Ref: {ref}\n"
        f"Preferred date: {when}"
    )
    for u in _staff_with_phone_roles().iterator():
        _send_to_user_phone(u, body)
