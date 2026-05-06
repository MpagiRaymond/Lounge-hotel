from django.conf import settings

from accounts.models import User
from hotel.guest_media import guest_banner_urls_for_request


def hotel_site(request):
    """Currency labels for all pages + staff DM unread badge."""
    ctx = {
        "currency_symbol": getattr(settings, "HOTEL_CURRENCY_SYMBOL", "USh"),
        "currency_code": getattr(settings, "HOTEL_CURRENCY_CODE", "UGX"),
        "guest_banner_urls": guest_banner_urls_for_request(request),
    }
    n = 0
    guest_notifications_unread = 0
    if request.user.is_authenticated:
        role = getattr(request.user, "role", None)
        if role in (
            User.ROLE_MANAGER,
            User.ROLE_RECEPTIONIST,
            User.ROLE_HOUSEKEEPER,
        ):
            from hotel.models import StaffDirectMessage

            n = StaffDirectMessage.objects.filter(
                recipient=request.user, read_at__isnull=True
            ).count()
        if role == User.ROLE_GUEST:
            from hotel.models import HotelNotification

            guest_notifications_unread = HotelNotification.objects.filter(
                recipient=request.user,
                read_flag=False,
            ).count()
    ctx["staff_unread_messages_count"] = n
    ctx["guest_unread_notifications_count"] = guest_notifications_unread
    return ctx
