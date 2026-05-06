"""Default guest-facing banner URLs and helpers for manager-managed imagery."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from django.http import HttpRequest

# Keys must match HotelGuestImage.BANNER_* and templates (guest_banner_urls.KEY).
GUEST_BANNER_DEFAULT_URLS: dict[str, str] = {
    "guest_dashboard_overview": "https://images.unsplash.com/photo-1542314831-068cd1dbfeeb?w=1200&q=80&auto=format&fit=crop",
    "guest_dashboard_property": "https://images.unsplash.com/photo-1584132967334-10e2bd37e84d?w=640&q=80&auto=format&fit=crop",
    "guest_dashboard_stat_left": "https://images.unsplash.com/photo-1566073771259-6a8506099945?w=640&q=80&auto=format&fit=crop",
    "guest_dashboard_stat_right": "https://images.unsplash.com/photo-1551882547-ff40c63fe5fa?w=640&q=80&auto=format&fit=crop",
    "guest_recommended_hero": "https://images.unsplash.com/photo-1571896349842-33c89424de2d?w=1400&q=80&auto=format&fit=crop",
    "guest_stays_banner": "https://images.unsplash.com/photo-1582719478250-c89cae4dc85b?w=1200&q=80&auto=format&fit=crop",
    "guest_notifications_banner": "https://images.unsplash.com/photo-1566073771259-6a8506099945?w=1200&q=80&auto=format&fit=crop",
    "guest_feedback_form_banner": "https://images.unsplash.com/photo-1521737604893-d14cc237f11d?w=800&q=80&auto=format&fit=crop",
    "guest_feedback_recent_banner": "https://images.unsplash.com/photo-1556761175-5973dc0f32e7?w=800&q=80&auto=format&fit=crop",
    "guest_service_form_banner": "https://images.unsplash.com/photo-1584132967334-10e2bd37e84d?w=800&q=80&auto=format&fit=crop",
    "guest_service_history_banner": "https://images.unsplash.com/photo-1551882547-ff40c63fe5fa?w=800&q=80&auto=format&fit=crop",
    "guest_complaints_form_banner": "https://images.unsplash.com/photo-1542314831-068cd1dbfeeb?w=800&q=80&auto=format&fit=crop",
    "guest_complaints_list_banner": "https://images.unsplash.com/photo-1445019980597-93fa8e3840c8?w=800&q=80&auto=format&fit=crop",
}


def guest_banner_urls_merged() -> dict[str, str]:
    """DB overrides + defaults for every known banner slot."""
    from hotel.models import HotelGuestImage

    out = dict(GUEST_BANNER_DEFAULT_URLS)
    rows = HotelGuestImage.objects.filter(
        banner_key__in=list(GUEST_BANNER_DEFAULT_URLS.keys())
    ).only("banner_key", "external_url", "image")
    for row in rows:
        u = row.resolve_url()
        if u:
            out[row.banner_key] = u
    return out


def guest_banner_urls_for_request(request: HttpRequest | None) -> dict[str, str]:
    """Same as merged(); request reserved for future caching per user."""
    return guest_banner_urls_merged()
