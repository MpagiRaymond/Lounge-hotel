"""PDF and Excel exporters for managerial reporting."""

from __future__ import annotations

from io import BytesIO

from django.template.loader import render_to_string


def timezone_repr(dt) -> str:
    """ISO-like string safe for spreadsheets."""
    if dt is None:
        return ""
    return dt.isoformat(sep=" ", timespec="minutes")


def briefing_to_pdf(analysis_html: str) -> BytesIO:
    from xhtml2pdf import pisa

    rendered = render_to_string(
        "reports/daily_briefing_pdf.html",
        {"content": analysis_html},
    )

    pdf_buffer = BytesIO()
    pisa.CreatePDF(rendered.encode("utf-8"), dest=pdf_buffer, encoding="utf-8")
    pdf_buffer.seek(0)
    return pdf_buffer


def dining_intelligence_to_pdf(analysis_html: str) -> BytesIO:
    from xhtml2pdf import pisa

    rendered = render_to_string(
        "reports/dining_intelligence_pdf.html",
        {"content": analysis_html},
    )
    pdf_buffer = BytesIO()
    pisa.CreatePDF(rendered.encode("utf-8"), dest=pdf_buffer, encoding="utf-8")
    pdf_buffer.seek(0)
    return pdf_buffer


def operational_workbook(structured_bundle: dict) -> BytesIO:
    from openpyxl import Workbook

    workbook = Workbook()

    ws_inv = workbook.active
    ws_inv.title = "Inventory"
    headers = ["Category", "Name", "Qty", "Threshold"]
    ws_inv.append(headers)
    rows = structured_bundle.get("consumables_snapshot", [])
    for row in rows:
        ws_inv.append(
            [
                row.get("category"),
                row.get("name"),
                row.get("quantity"),
                row.get("threshold"),
            ]
        )

    ws_req = workbook.create_sheet(title="Alerts")
    ws_req.append(["Type", "Item", "Severity", "Detail"])
    for alert in structured_bundle.get("low_supply_alerts", []):
        ws_req.append(
            [
                "supply",
                alert.get("item"),
                alert.get("severity"),
                alert.get("detail"),
            ]
        )

    ws_sr = workbook.create_sheet(title="ServiceRequests")
    ws_sr.append(["Guest", "Status", "Label", "Detail"])
    for sr in structured_bundle.get("service_requests_recent", [])[:500]:
        ws_sr.append(
            [
                sr.get("guest"),
                sr.get("status"),
                sr.get("label"),
                sr.get("detail"),
            ]
        )

    ws_logins = workbook.create_sheet(title="Logins_recent")
    ws_logins.append(["User", "When", "IP"])
    for log in structured_bundle.get("login_events_recent", [])[:500]:
        ws_logins.append(
            [
                log.get("user"),
                log.get("when"),
                log.get("ip"),
            ]
        )

    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return buffer


def _save_workbook(workbook) -> BytesIO:
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return buffer


def guest_comments_to_excel() -> BytesIO:
    from openpyxl import Workbook

    from hotel.models import GuestComment

    wb = Workbook()
    ws = wb.active
    ws.title = "Guest comments"
    ws.append(
        ["ID", "Created at", "Guest username", "Stay ID", "Sentiment", "Topics", "Body"]
    )
    for c in GuestComment.objects.select_related("guest").order_by("-created_at").iterator(
        chunk_size=256,
    ):
        topics = ""
        if isinstance(c.ai_topics, list):
            topics = ", ".join(str(t) for t in c.ai_topics)
        ws.append(
            [
                c.id,
                timezone_repr(c.created_at),
                c.guest.username,
                c.stay_id or "",
                c.get_ai_sentiment_display() if c.ai_sentiment else "",
                topics,
                c.body,
            ]
        )
    return _save_workbook(wb)


def complaints_to_excel() -> BytesIO:
    from openpyxl import Workbook

    from hotel.models import Complaint

    wb = Workbook()
    ws = wb.active
    ws.title = "Complaints"
    ws.append(
        [
            "ID",
            "Created at",
            "Guest username",
            "Related stay ID",
            "Subject",
            "Details",
            "Status",
        ]
    )
    for row in Complaint.objects.select_related("guest").order_by("-created_at").iterator(
        chunk_size=256,
    ):
        ws.append(
            [
                row.id,
                timezone_repr(row.created_at),
                row.guest.username,
                row.related_stay_id or "",
                row.subject,
                row.details,
                row.get_status_display(),
            ]
        )
    return _save_workbook(wb)


def service_requests_to_excel() -> BytesIO:
    from openpyxl import Workbook

    from hotel.models import ServiceRequest

    wb = Workbook()
    ws = wb.active
    ws.title = "Service requests"
    ws.append(
        [
            "ID",
            "Created at",
            "Guest username",
            "Stay ID",
            "Service label",
            "Detail",
            "Status",
            "Updated at",
        ]
    )
    for row in ServiceRequest.objects.select_related("guest", "service_part").order_by(
        "-created_at"
    ).iterator(chunk_size=256):
        ws.append(
            [
                row.id,
                timezone_repr(row.created_at),
                row.guest.username,
                row.stay_id or "",
                row.service_part.label,
                row.detail,
                row.get_status_display(),
                timezone_repr(row.updated_at),
            ]
        )
    return _save_workbook(wb)


def booking_payments_to_excel() -> BytesIO:
    from openpyxl import Workbook

    from hotel.models import BookingPayment

    wb = Workbook()
    ws = wb.active
    ws.title = "Booking payments"
    ws.append(
        [
            "ID",
            "Created at",
            "Reservation code",
            "Guest username",
            "Room",
            "Method",
            "Amount",
            "Status",
            "Paid at",
            "Transaction ref",
        ]
    )
    qs = BookingPayment.objects.select_related(
        "stay",
        "stay__guest",
    ).order_by("-created_at")
    for row in qs.iterator(chunk_size=256):
        stay = row.stay
        ws.append(
            [
                row.id,
                timezone_repr(row.created_at),
                stay.reservation_code if stay else "",
                stay.guest.username if stay and stay.guest_id else "",
                stay.room_number if stay else "",
                row.get_method_display(),
                float(row.amount),
                row.get_status_display(),
                timezone_repr(row.paid_at) if row.paid_at else "",
                row.transaction_ref or "",
            ]
        )
    return _save_workbook(wb)


def consumables_to_excel() -> BytesIO:
    from openpyxl import Workbook

    from inventory.models import Consumable

    wb = Workbook()
    ws = wb.active
    ws.title = "Consumables"
    ws.append(["ID", "Name", "Category", "Qty", "Threshold", "Unit", "Updated at"])
    for row in Consumable.objects.select_related("category").all().order_by("category__sort_order", "category__name", "name").iterator(chunk_size=256):
        ws.append(
            [
                row.id,
                row.name,
                row.category.name,
                row.quantity_on_hand,
                row.low_stock_threshold,
                row.unit_label,
                timezone_repr(row.updated_at),
            ]
        )
    return _save_workbook(wb)


def fnb_consumables_to_excel() -> BytesIO:
    from openpyxl import Workbook

    from inventory.models import Consumable

    wb = Workbook()
    ws = wb.active
    ws.title = "F and B consumables"
    ws.append(["ID", "Name", "Category", "Qty", "Threshold", "Unit", "Updated at"])
    qs = Consumable.objects.filter(
        category__name__in=("Food", "Beverages"),
    ).select_related("category").order_by("category__sort_order", "category__name", "name")
    for row in qs.iterator(chunk_size=256):
        ws.append(
            [
                row.id,
                row.name,
                row.category.name,
                row.quantity_on_hand,
                row.low_stock_threshold,
                row.unit_label,
                timezone_repr(row.updated_at),
            ]
        )
    return _save_workbook(wb)


def equipment_to_excel() -> BytesIO:
    from openpyxl import Workbook

    from inventory.models import Equipment

    wb = Workbook()
    ws = wb.active
    ws.title = "Equipment"
    ws.append(
        ["ID", "Name", "Asset tag", "Category", "Location", "Status", "Notes", "Updated"]
    )
    for row in Equipment.objects.all().order_by("name").iterator(chunk_size=256):
        ws.append(
            [
                row.id,
                row.name,
                row.asset_tag,
                row.category,
                row.location,
                row.get_status_display(),
                row.notes or "",
                timezone_repr(row.updated_at),
            ]
        )
    return _save_workbook(wb)


def food_reviews_to_excel() -> BytesIO:
    from openpyxl import Workbook

    from inventory.models import FoodReview

    wb = Workbook()
    ws = wb.active
    ws.title = "Food reviews"
    ws.append(
        [
            "ID",
            "Year",
            "Month",
            "Summary",
            "Average score",
            "Recorded by user ID",
            "Created",
        ]
    )
    for row in FoodReview.objects.all().select_related("created_by").order_by(
        "-year", "-month"
    ):
        creator = row.created_by.username if row.created_by_id else ""
        ws.append(
            [
                row.id,
                row.year,
                row.get_month_display(),
                row.summary,
                float(row.average_score) if row.average_score is not None else "",
                creator,
                timezone_repr(row.created_at),
            ]
        )
    return _save_workbook(wb)


def reception_booking_stays_to_excel() -> BytesIO:
    from datetime import timedelta

    from django.db.models import Q
    from django.utils import timezone
    from openpyxl import Workbook

    from hotel.models import Stay

    wb = Workbook()
    ws = wb.active
    ws.title = "Stays"
    ws.append(
        [
            "ID",
            "Status",
            "Reservation code",
            "Guest",
            "Room",
            "Check-in",
            "Check-out",
            "Nights",
            "Line total",
            "Partial received",
            "Balance remaining",
        ]
    )
    cutoff = timezone.localdate() - timedelta(days=120)
    qs = (
        Stay.objects.select_related("guest", "room", "payment")
        .filter(
            Q(status__in=(Stay.STATUS_BOOKED, Stay.STATUS_CHECKED_IN))
            | Q(status=Stay.STATUS_CHECKED_OUT, check_out__gte=cutoff)
        )
        .order_by("-check_in")
    )
    for row in qs.iterator(chunk_size=256):
        ws.append(
            [
                row.id,
                row.get_status_display(),
                row.reservation_code,
                row.guest.username,
                row.room_number,
                row.check_in,
                row.check_out,
                row.stay_nights,
                float(row.stay_line_total) if row.stay_line_total is not None else "",
                float(row.partial_balance_received),
                float(row.room_balance_remaining),
            ]
        )
    return _save_workbook(wb)


def reception_concierge_queue_to_excel() -> BytesIO:
    from openpyxl import Workbook

    from hotel.models import ServiceRequest

    wb = Workbook()
    ws = wb.active
    ws.title = "Concierge queue"
    ws.append(
        ["ID", "Created", "Guest", "Part", "Status", "Stay room", "Detail"]
    )
    qs = ServiceRequest.objects.select_related("guest", "service_part", "stay").filter(
        status__in=(ServiceRequest.PENDING, ServiceRequest.IN_PROGRESS),
    ).order_by("-created_at")
    for row in qs.iterator(chunk_size=256):
        ws.append(
            [
                row.id,
                timezone_repr(row.created_at),
                row.guest.username,
                row.service_part.label,
                row.get_status_display(),
                row.stay.room_number if row.stay_id else "",
                row.detail or "",
            ]
        )
    return _save_workbook(wb)


def reception_housekeeping_coordination_to_excel() -> BytesIO:
    from datetime import timedelta

    from django.utils import timezone
    from openpyxl import Workbook

    from hotel.models import ServiceRequest, Stay

    wb = Workbook()
    ws = wb.active
    ws.title = "HK tickets"
    ws.append(
        ["ID", "Created", "Guest", "Part", "Status", "Stay room", "Detail"]
    )
    qs = (
        ServiceRequest.objects.select_related("guest", "service_part", "stay")
        .filter(service_part__housekeeping_related=True)
        .exclude(status=ServiceRequest.DONE)
        .order_by("-created_at")
    )
    for row in qs.iterator(chunk_size=256):
        ws.append(
            [
                row.id,
                timezone_repr(row.created_at),
                row.guest.username,
                row.service_part.label,
                row.get_status_display(),
                row.stay.room_number if row.stay_id else "",
                row.detail or "",
            ]
        )
    ws2 = wb.create_sheet(title="Departures")
    ws2.append(["Guest", "Room", "Check-in", "Check-out"])
    cutoff = timezone.localdate() - timedelta(days=120)
    for row in Stay.objects.select_related("guest").filter(
        status=Stay.STATUS_CHECKED_OUT,
        check_out__gte=cutoff,
    ).order_by("-check_out")[:500]:
        ws2.append(
            [
                row.guest.username,
                row.room_number,
                row.check_in,
                row.check_out,
            ]
        )
    return _save_workbook(wb)


def reception_guest_directory_to_excel() -> BytesIO:
    from django.db.models import Count
    from openpyxl import Workbook

    from accounts.models import User

    wb = Workbook()
    ws = wb.active
    ws.title = "Guests"
    ws.append(
        ["ID", "Username", "First name", "Last name", "Email", "Phone", "Stay count"]
    )
    qs = (
        User.objects.filter(role=User.ROLE_GUEST)
        .annotate(total_stays=Count("stays", distinct=True))
        .order_by("username")
    )
    for row in qs.iterator(chunk_size=256):
        ws.append(
            [
                row.id,
                row.username,
                row.first_name,
                row.last_name,
                row.email or "",
                row.phone or "",
                row.total_stays,
            ]
        )
    return _save_workbook(wb)


def reception_experience_reservations_to_excel() -> BytesIO:
    from openpyxl import Workbook

    from hotel.models import ExperienceReservation

    wb = Workbook()
    ws = wb.active
    ws.title = "Experience holds"
    ws.append(
        [
            "ID",
            "Created",
            "Guest",
            "Experience",
            "Preferred date",
            "Party",
            "Method",
            "Deposit",
            "Ref",
            "Notes",
        ]
    )
    for row in ExperienceReservation.objects.select_related("guest", "item").order_by(
        "-created_at"
    ).iterator(chunk_size=256):
        ws.append(
            [
                row.id,
                timezone_repr(row.created_at),
                row.guest.username,
                row.item.title,
                row.preferred_date,
                row.party_size,
                row.get_method_display(),
                float(row.deposit_amount),
                row.transaction_ref,
                row.notes or "",
            ]
        )
    return _save_workbook(wb)
