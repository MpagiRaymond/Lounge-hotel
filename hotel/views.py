from __future__ import annotations

import uuid
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, F, Prefetch, Q, Sum
from django.http import FileResponse, HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.forms import ReceptionGuestCreateForm
from accounts.models import User
from inventory.models import (
    Consumable,
    ConsumableCategory,
    Equipment,
    FoodReview,
    GuestConsumableOrder,
    MealSchedule,
)

from . import ai_services, exports, whatsapp_notify
from .decorators import role_required
from .forms import (
    ComplaintForm,
    ConsumableInventoryFormSet,
    EquipmentInventoryFormSet,
    ExperienceReservationForm,
    GuestConsumableOrderForm,
    GuestCommentForm,
    GuestReceptionUpdateForm,
    ManagerHotelGuestImageForm,
    ManagerRoomCategoryBulkPriceForm,
    ManagerRoomRateFormSet,
    MealScheduleFormSet,
    ReceptionDeskBookingForm,
    RoomBookingForm,
    ServiceRequestForm,
    StaffMessageComposeForm,
)
from .models import (
    BookingPayment,
    Complaint,
    DailyAiBriefing,
    DiningIntelligenceBriefing,
    ExperienceReservation,
    GuestComment,
    HotelGuestImage,
    HotelNotification,
    HousekeepingDailyAssignment,
    HousekeepingRoomBoardEntry,
    HousekeepingSection,
    RecommendedItem,
    Room,
    ServiceRequest,
    StaffDirectMessage,
    Stay,
)


def _positive_int_ids(request: HttpRequest, key: str) -> list[int]:
    out: list[int] = []
    for raw in request.POST.getlist(key):
        try:
            v = int(raw)
            if v > 0:
                out.append(v)
        except (TypeError, ValueError):
            continue
    return out


def _build_room_board_rows() -> list[dict]:
    """Active rooms with optional housekeeping board entry (shared across portals)."""
    rooms = list(
        Room.objects.filter(active=True)
        .select_related("category")
        .order_by("sort_order", "room_number")
    )
    if not rooms:
        return []
    room_ids = [r.pk for r in rooms]
    entries = {
        e.room_id: e
        for e in HousekeepingRoomBoardEntry.objects.select_related("room", "updated_by").filter(
            room_id__in=room_ids,
        )
    }
    return [{"room": r, "entry": entries.get(r.pk)} for r in rooms]


def _notify_room_board_watchers(
    *,
    housekeeper: User,
    room: Room,
    entry: HousekeepingRoomBoardEntry,
    changed: bool,
) -> None:
    """Staff DMs to manager + receptionists when a housekeeper changes the room board."""
    if not changed:
        return
    hk_label = housekeeper.get_full_name() or housekeeper.username
    status_label = entry.get_status_display()
    body = (
        f"Room board: Room {room.room_number} is now «{status_label}».\n"
        f"Updated by {hk_label}."
    )
    if (entry.issue_detail or "").strip():
        body += f"\nNote: {entry.issue_detail.strip()}"
    recipients = User.objects.filter(
        is_active=True,
        role__in=(User.ROLE_MANAGER, User.ROLE_RECEPTIONIST),
    ).exclude(pk=housekeeper.pk)
    for recipient in recipients:
        StaffDirectMessage.objects.create(
            sender=housekeeper,
            recipient=recipient,
            body=body[:4000],
        )


def _notify_receptionists_price_change(manager: User, lines: list[str]) -> None:
    if not lines:
        return
    body = "Inventory pricing updated by manager:\n" + "\n".join(lines[:40])
    recipients = User.objects.filter(role=User.ROLE_RECEPTIONIST, is_active=True)
    for recipient in recipients:
        if recipient.pk == manager.pk:
            continue
        StaffDirectMessage.objects.create(
            sender=manager,
            recipient=recipient,
            body=body[:4000],
        )


def _notify_staff_new_order(guest: User, order: GuestConsumableOrder) -> None:
    body = (
        f"New guest order #{order.pk}: {guest.get_full_name() or guest.username} requested "
        f"{order.quantity} x {order.item.name} (total {order.total_price})."
    )
    recipients = User.objects.filter(
        role__in=(User.ROLE_MANAGER, User.ROLE_RECEPTIONIST),
        is_active=True,
    )
    for recipient in recipients:
        if recipient.pk == guest.pk:
            continue
        StaffDirectMessage.objects.create(
            sender=guest,
            recipient=recipient,
            body=body[:4000],
        )
        if recipient.role == User.ROLE_RECEPTIONIST:
            HotelNotification.objects.create(
                recipient=recipient,
                headline="New guest dining order",
                body=(
                    f"{guest.get_full_name() or guest.username} placed order #{order.pk}: "
                    f"{order.quantity} x {order.item.name}."
                ),
            )


@login_required
@role_required(User.ROLE_GUEST)
def guest_dashboard(request: HttpRequest):
    active_stays = Stay.objects.filter(
        guest=request.user,
        status__in=(Stay.STATUS_BOOKED, Stay.STATUS_CHECKED_IN),
    ).select_related("room", "payment")
    active_stay_count = active_stays.count()
    unread = HotelNotification.objects.filter(recipient=request.user, read_flag=False).count()

    alerts_payload = ai_services.build_daily_analysis_context_bundle().get(
        "low_supply_alerts", []
    )
    localized_alerts = [
        a for a in alerts_payload if a.get("category") in {"toilet_paper", "cleaning"}
    ]

    room_cards = (
        Room.objects.filter(active=True)
        .select_related("category")
        .order_by("sort_order", "room_number")
    )

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "book_pay_room":
            pay_form = RoomBookingForm(request.POST)
            if pay_form.is_valid():
                ri = pay_form.cleaned_data["check_in"]
                ro = pay_form.cleaned_data["check_out"]
                selected = pay_form.cleaned_data["room"]
                method = request.POST.get("method", BookingPayment.METHOD_CARD)
                valid_methods = {m[0] for m in BookingPayment.METHOD_CHOICES}
                if method not in valid_methods:
                    method = BookingPayment.METHOD_CARD

                nights = max(0, (ro - ri).days)
                amount = Decimal(selected.price_per_night) * Decimal(nights)
                code = uuid.uuid4().hex[:10].upper()

                with transaction.atomic():
                    stay = Stay.objects.create(
                        guest=request.user,
                        room=selected,
                        reservation_code=code,
                        check_in=ri,
                        check_out=ro,
                        status=Stay.STATUS_BOOKED,
                    )
                    BookingPayment.objects.create(
                        stay=stay,
                        amount=amount.quantize(Decimal("0.01")),
                        method=method,
                        status=BookingPayment.STATUS_PAID,
                        transaction_ref=f"FAKE-{uuid.uuid4().hex[:10].upper()}",
                        paid_at=timezone.now(),
                    )

                messages.success(
                    request,
                    (
                        f"Payment received (simulated). Reservation {code} for room "
                        f"{selected.room_number} is confirmed."
                    ),
                )
                return redirect("hotel:guest_dashboard")

            err_text = " ".join(
                f"{k}: {'; '.join(e for e in v)}" for k, v in pay_form.errors.items()
            )
            messages.error(
                request,
                err_text or "Unable to complete reservation. Check your dates and room.",
            )
            return redirect("hotel:guest_dashboard")

    return render(
        request,
        "hotel/guest/dashboard.html",
        {
            "active_stay_count": active_stay_count,
            "unread_notifications": unread,
            "hygiene_alerts": localized_alerts,
            "room_cards": room_cards,
        },
    )


@login_required
@role_required(User.ROLE_GUEST)
def guest_stays(request: HttpRequest):
    if request.method == "POST" and request.POST.get("action") == "pay_stay":
        stay = get_object_or_404(Stay, pk=request.POST.get("stay_id"), guest=request.user)
        method = request.POST.get("method", BookingPayment.METHOD_CARD)
        valid_methods = {m[0] for m in BookingPayment.METHOD_CHOICES}
        if method not in valid_methods:
            method = BookingPayment.METHOD_CARD

        if stay.is_paid:
            messages.info(request, f"Stay {stay.reservation_code} is already paid.")
            return redirect("hotel:guest_stays")

        amount = stay.stay_line_total or (stay.room.price_per_night if stay.room_id else 0)
        payment, _ = BookingPayment.objects.get_or_create(
            stay=stay,
            defaults={
                "amount": amount,
                "method": method,
                "status": BookingPayment.STATUS_PENDING,
            },
        )
        payment.amount = amount
        payment.method = method
        payment.status = BookingPayment.STATUS_PAID
        payment.paid_at = timezone.now()
        payment.transaction_ref = f"FAKE-{uuid.uuid4().hex[:10].upper()}"
        payment.save()
        Stay.objects.filter(pk=stay.pk).update(partial_balance_received=Decimal("0"))
        messages.success(
            request,
            f"Fake payment completed for reservation {stay.reservation_code}.",
        )
        return redirect("hotel:guest_stays")

    stays = Stay.objects.filter(guest=request.user).select_related(
        "room",
        "room__category",
        "payment",
    )
    return render(request, "hotel/guest/stays.html", {"stays": stays})


@login_required
@role_required(User.ROLE_GUEST)
def guest_recommended(request: HttpRequest):
    if request.method == "POST" and request.POST.get("action") == "reserve_experience":
        form = ExperienceReservationForm(request.POST)
        if form.is_valid():
            item = form.cleaned_data["item"]
            party = form.cleaned_data["party_size"]
            method = request.POST.get("method", BookingPayment.METHOD_CARD)
            valid_methods = {m[0] for m in BookingPayment.METHOD_CHOICES}
            if method not in valid_methods:
                method = BookingPayment.METHOD_CARD
            deposit = ExperienceReservation.compute_deposit(party)
            ref = f"XP-{uuid.uuid4().hex[:10].upper()}"
            ExperienceReservation.objects.create(
                guest=request.user,
                item=item,
                preferred_date=form.cleaned_data["preferred_date"],
                party_size=party,
                method=method,
                deposit_amount=deposit,
                transaction_ref=ref,
                notes=form.cleaned_data.get("notes") or "",
            )
            messages.success(
                request,
                (
                    f"Experience hold placed (simulated). {item.title} — "
                    f"ref {ref}, deposit USh {deposit} — concierge will confirm."
                ),
            )
            return redirect("hotel:guest_recommended")

        err_text = " ".join(
            f"{k}: {'; '.join(e for e in v)}" for k, v in form.errors.items()
        )
        messages.error(
            request,
            err_text or "Unable to reserve that experience. Check the form.",
        )
        return redirect("hotel:guest_recommended")

    qs = RecommendedItem.objects.filter(active=True)
    featured = qs.filter(section=RecommendedItem.SECTION_FEATURED)
    more_recommendations = qs.filter(section=RecommendedItem.SECTION_MORE)
    return render(
        request,
        "hotel/guest/recommended.html",
        {
            "featured_recommendations": featured,
            "more_recommendations": more_recommendations,
        },
    )


@login_required
@role_required(User.ROLE_GUEST)
def guest_notifications(request: HttpRequest):
    notes = HotelNotification.objects.filter(recipient=request.user)
    if request.method == "POST":
        note_id = request.POST.get("mark_read")
        if note_id:
            HotelNotification.objects.filter(recipient=request.user, pk=note_id).update(
                read_flag=True
            )
            messages.success(request, "Notification archived as read.")
            return redirect("hotel:guest_notifications")

    return render(request, "hotel/guest/notifications.html", {"notes": notes})


@login_required
@role_required(User.ROLE_GUEST)
def guest_complaints(request: HttpRequest):
    complaints = Complaint.objects.filter(guest=request.user)
    form = ComplaintForm(request.POST or None)
    stays = Stay.objects.filter(guest=request.user)

    if request.method == "POST" and form.is_valid():
        complaint = form.save(commit=False)
        complaint.guest = request.user
        complaint.save()
        HotelNotification.objects.create(
            recipient=request.user,
            headline="Complaint received",
            body=(
                f"We registered your complaint: {complaint.subject}. "
                "Management has been notified and may reach you via the desk."
            ),
        )
        guest_label = request.user.get_full_name() or request.user.username
        whatsapp_notify.notify_staff_whatsapp_complaint(
            guest_name=guest_label,
            subject=complaint.subject,
            details_preview=complaint.details,
        )
        messages.success(request, "Complaint submitted to LOUNGE HOTEL management.")
        return redirect("hotel:guest_complaints")

    form.fields["related_stay"].queryset = stays
    return render(
        request,
        "hotel/guest/complaints.html",
        {"complaints": complaints, "form": form},
    )


@login_required
@role_required(User.ROLE_GUEST)
def guest_service_request(request: HttpRequest):
    form = ServiceRequestForm(request.POST or None)
    stays = Stay.objects.filter(guest=request.user)
    history = ServiceRequest.objects.filter(guest=request.user).select_related("service_part")

    if request.method == "POST" and form.is_valid():
        record = form.save(commit=False)
        record.guest = request.user
        record.save()
        record = ServiceRequest.objects.select_related("service_part").get(pk=record.pk)
        HotelNotification.objects.create(
            recipient=request.user,
            headline="Service request sent",
            body=f"We routed “{record.service_part.label}” to concierge.",
        )
        guest_label = request.user.get_full_name() or request.user.username
        whatsapp_notify.notify_staff_whatsapp_service_request(
            guest_name=guest_label,
            part_label=record.service_part.label,
            detail=record.detail,
        )
        messages.success(request, "Concierge routed your Service Part request.")
        return redirect("hotel:guest_service")

    form.fields["stay"].queryset = stays
    form.fields["service_part"].queryset = form.fields["service_part"].queryset.filter(
        active=True
    )
    return render(
        request,
        "hotel/guest/service.html",
        {"form": form, "history": history},
    )


@login_required
@role_required(User.ROLE_GUEST)
def guest_orders(request: HttpRequest):
    orders = GuestConsumableOrder.objects.select_related("item").filter(guest=request.user)
    schedules = MealSchedule.objects.filter(active=True).order_by("day_of_week", "start_time")
    order_tab = (request.GET.get("tab") or "make_orders").strip().lower()
    if order_tab not in {"schedule", "make_orders", "view_orders"}:
        order_tab = "make_orders"
    item_cards = list(
        Consumable.objects.select_related("category")
        .filter(
            category__active=True,
            category__show_on_guest_menu=True,
            show_on_guest_menu=True,
        )
        .order_by("category__sort_order", "category__name", "name")
    )
    image_by_keyword = {
        "soda": "https://images.unsplash.com/photo-1629203851122-3726ecdf080e?w=800&q=80&auto=format&fit=crop",
        "wine": "https://images.unsplash.com/photo-1516594915697-87eb3b1c14ea?w=800&q=80&auto=format&fit=crop",
        "water": "https://images.unsplash.com/photo-1559839914-17aae19cec71?w=800&q=80&auto=format&fit=crop",
        "beer": "https://images.unsplash.com/photo-1572490122747-3968b75cc699?w=800&q=80&auto=format&fit=crop",
        "juice": "https://images.unsplash.com/photo-1621506289937-a8e4df240d0b?w=800&q=80&auto=format&fit=crop",
        "matooke": "https://images.unsplash.com/photo-1631452180519-c014fe946bc7?w=800&q=80&auto=format&fit=crop",
        "rice": "https://images.unsplash.com/photo-1516684669134-de6f7c473a2a?w=800&q=80&auto=format&fit=crop",
        "posho": "https://images.unsplash.com/photo-1604908177522-4293769a4ec6?w=800&q=80&auto=format&fit=crop",
        "meat": "https://images.unsplash.com/photo-1551024506-0bccd828d307?w=800&q=80&auto=format&fit=crop",
        "chicken": "https://images.unsplash.com/photo-1604503468506-a8da13d82791?w=800&q=80&auto=format&fit=crop",
        "soap": "https://images.unsplash.com/photo-1584305574647-acf8d4cf8d93?w=800&q=80&auto=format&fit=crop",
        "brush": "https://images.unsplash.com/photo-1556228453-efd6c1ff04f6?w=800&q=80&auto=format&fit=crop",
        "jik": "https://images.unsplash.com/photo-1583947215259-38e31be8751f?w=800&q=80&auto=format&fit=crop",
    }
    fallback_by_category = {
        "beverages": "https://images.unsplash.com/photo-1497534446932-c925b458314e?w=800&q=80&auto=format&fit=crop",
        "food": "https://images.unsplash.com/photo-1543352634-a1c51d9f1fa7?w=800&q=80&auto=format&fit=crop",
        "cleaning products": "https://images.unsplash.com/photo-1581578731548-c64695cc6952?w=800&q=80&auto=format&fit=crop",
    }
    for row in item_cards:
        if (row.card_image_url or "").strip():
            row.card_image_url = row.card_image_url.strip()
            continue
        hay = f"{row.name} {row.category.name}".lower()
        card = ""
        for key, image in image_by_keyword.items():
            if key in hay:
                card = image
                break
        if not card:
            card = fallback_by_category.get(
                row.category.name.lower(),
                "https://images.unsplash.com/photo-1414235077428-338989a2e8c0?w=800&q=80&auto=format&fit=crop",
            )
        row.card_image_url = card

    if request.method == "POST" and request.POST.get("action") == "place_order":
        item = get_object_or_404(
            Consumable.objects.select_related("category"),
            pk=request.POST.get("item_id"),
        )
        if (not item.show_on_guest_menu) or (not item.category.show_on_guest_menu):
            messages.warning(request, "That item is currently hidden from the order menu.")
            return redirect(f"{reverse('hotel:guest_orders')}?tab=make_orders")
        try:
            qty = int((request.POST.get("quantity") or "1").strip())
        except ValueError:
            qty = 0
        if qty <= 0:
            messages.warning(request, "Quantity must be at least 1.")
            return redirect(f"{reverse('hotel:guest_orders')}?tab=make_orders")
        with transaction.atomic():
            locked_item = Consumable.objects.select_for_update().get(pk=item.pk)
            unit_price = locked_item.unit_price
            total = (unit_price * qty).quantize(Decimal("0.01"))
            order = GuestConsumableOrder.objects.create(
                guest=request.user,
                item=locked_item,
                quantity=qty,
                unit_price_snapshot=unit_price,
                total_price=total,
                notes=(request.POST.get("notes") or "").strip()[:300],
            )
        HotelNotification.objects.create(
            recipient=request.user,
            headline="Order placed",
            body=(
                f"Your order for {order.quantity} x {order.item.name} is pending reception approval. "
                f"Estimated charge: {total}."
            ),
        )
        _notify_staff_new_order(request.user, order)
        messages.success(
            request,
            f"Order placed for {order.quantity} x {order.item.name}. Reception will confirm shortly.",
        )
        return redirect(f"{reverse('hotel:guest_orders')}?tab=view_orders")

    return render(
        request,
        "hotel/guest/orders.html",
        {
            "orders": orders,
            "meal_schedules": schedules,
            "order_tab": order_tab,
            "item_cards": item_cards,
        },
    )


@login_required
@role_required(User.ROLE_GUEST)
def guest_feedback(request: HttpRequest):
    form = GuestCommentForm(request.POST or None)
    stays = Stay.objects.filter(guest=request.user)
    recent = GuestComment.objects.filter(guest=request.user)

    if request.method == "POST" and form.is_valid():
        note = form.save(commit=False)
        note.guest = request.user
        note.save()
        guest_label = request.user.get_full_name() or request.user.username
        whatsapp_notify.notify_staff_whatsapp_guest_feedback(
            guest_name=guest_label,
            snippet=note.body,
        )
        messages.success(request, "Thank you. Hospitality AI classification is queued.")
        return redirect("hotel:guest_feedback")

    form.fields["stay"].queryset = stays

    return render(
        request,
        "hotel/guest/feedback.html",
        {"form": form, "recent": recent},
    )


def _persist_briefing(result: dict) -> DailyAiBriefing:
    decoded = result.get("decoded") or {}
    structured = result.get("structured") or {}

    bundle = decoded if decoded else structured
    payload_json = {"structured": structured, "ai": decoded} if decoded else structured

    return DailyAiBriefing.objects.create(
        summary_text=result.get("markdown") or structured.get("plain_text_digest", ""),
        payload_html=result.get("html") or "",
        payload_json=payload_json,
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_dashboard(request: HttpRequest):
    briefing = DailyAiBriefing.objects.first()

    if request.method == "POST" and request.POST.get("action") == "refresh_ai":
        analysis = ai_services.run_daily_report_analysis()
        briefing = _persist_briefing(analysis)
        descriptor = "refreshed" if analysis.get("ok") else "saved with offline snapshot only"
        messages.success(request, f"LOUNGE HOTEL AI briefing {descriptor}.")

    alerts = Consumable.objects.filter(
        quantity_on_hand__lte=F("low_stock_threshold"),
    ).order_by("category", "name")

    recent_payments = BookingPayment.objects.select_related(
        "stay",
        "stay__guest",
        "stay__room",
    ).order_by("-created_at")[:10]

    payment_totals = BookingPayment.objects.filter(status=BookingPayment.STATUS_PAID).aggregate(
        total_revenue=Sum("amount")
    )
    pending_count = Stay.objects.filter(
        status__in=(Stay.STATUS_BOOKED, Stay.STATUS_CHECKED_IN),
    ).exclude(payment__status=BookingPayment.STATUS_PAID).count()

    maintenance_queue = Equipment.objects.exclude(status=Equipment.STATUS_OPERATIONAL)

    return render(
        request,
        "hotel/manager/dashboard.html",
        {
            "briefing": briefing,
            "low_supply": alerts,
            "equipment_attention": maintenance_queue,
            "recent_payments": recent_payments,
            "total_revenue": payment_totals["total_revenue"] or 0,
            "pending_payments": pending_count,
        },
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_room_rates(request: HttpRequest):
    """Edit nightly rates per room or apply one rate to all rooms in a category."""
    rooms_qs = Room.objects.select_related("category").order_by(
        "category__sort_order",
        "category__name",
        "sort_order",
        "room_number",
    )
    bulk_form = ManagerRoomCategoryBulkPriceForm()
    formset = ManagerRoomRateFormSet(queryset=rooms_qs)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "bulk_category_price":
            bulk_form = ManagerRoomCategoryBulkPriceForm(request.POST)
            if bulk_form.is_valid():
                cat = bulk_form.cleaned_data["category"]
                price = bulk_form.cleaned_data["price_per_night"]
                updated = Room.objects.filter(category=cat).update(price_per_night=price)
                sym = getattr(settings, "HOTEL_CURRENCY_SYMBOL", "")
                messages.success(
                    request,
                    f"Set nightly rate to {sym} {price:,.0f} for {updated} room(s) in “{cat.name}”.",
                )
                return redirect("hotel:manager_room_rates")
            formset = ManagerRoomRateFormSet(queryset=rooms_qs)
        elif action == "save_individual_rates":
            formset = ManagerRoomRateFormSet(request.POST, queryset=rooms_qs)
            bulk_form = ManagerRoomCategoryBulkPriceForm()
            if formset.is_valid():
                formset.save()
                messages.success(request, "Room categories and nightly rates saved.")
                return redirect("hotel:manager_room_rates")

    return render(
        request,
        "hotel/manager/room_rates.html",
        {"formset": formset, "bulk_form": bulk_form},
    )


def _monday_on_or_before(d: date) -> date:
    return d - timedelta(days=d.weekday())


@login_required
@role_required(User.ROLE_MANAGER)
def manager_housekeeping_schedule(request: HttpRequest):
    """Weekly grid: assign each housekeeping section to a housekeeper per day."""
    today = timezone.localdate()
    raw_start = (request.GET.get("week") or "").strip()
    try:
        anchor = date.fromisoformat(raw_start) if raw_start else today
    except ValueError:
        anchor = today
    week_start = _monday_on_or_before(anchor)
    week_dates = [week_start + timedelta(days=i) for i in range(7)]
    week_end = week_dates[-1]

    sections = list(
        HousekeepingSection.objects.filter(active=True).order_by("sort_order", "name")
    )
    housekeepers = list(
        User.objects.filter(role=User.ROLE_HOUSEKEEPER, is_active=True).order_by(
            "first_name", "last_name", "username"
        )
    )

    existing = {
        (a.work_date, a.section_id): a
        for a in HousekeepingDailyAssignment.objects.filter(
            work_date__gte=week_dates[0],
            work_date__lte=week_dates[-1],
        ).select_related("housekeeper", "section")
    }

    if request.method == "POST" and request.POST.get("action") == "save_hk_assignment":
        try:
            wd = date.fromisoformat((request.POST.get("work_date") or "").strip())
        except ValueError:
            messages.error(request, "Invalid date.")
            return redirect(reverse("hotel:manager_housekeeping_schedule"))
        redirect_week = _monday_on_or_before(wd)
        section = get_object_or_404(HousekeepingSection, pk=request.POST.get("section_id"), active=True)
        hk_raw = (request.POST.get("housekeeper_id") or "").strip()
        if not hk_raw:
            deleted, _ = HousekeepingDailyAssignment.objects.filter(work_date=wd, section=section).delete()
            if deleted:
                messages.success(request, f"Cleared assignment for {section.name} on {wd:%b %d}.")
            else:
                messages.info(request, "No assignment to clear.")
        else:
            try:
                hk_pk = int(hk_raw)
            except ValueError:
                messages.error(request, "Invalid housekeeper.")
                return redirect(
                    f"{reverse('hotel:manager_housekeeping_schedule')}?week={redirect_week.isoformat()}"
                )
            hk = get_object_or_404(User, pk=hk_pk, role=User.ROLE_HOUSEKEEPER, is_active=True)
            HousekeepingDailyAssignment.objects.update_or_create(
                work_date=wd,
                section=section,
                defaults={
                    "housekeeper": hk,
                    "created_by": request.user,
                },
            )
            messages.success(
                request,
                f"{section.name} on {wd:%a %b %d}: assigned to {hk.get_full_name() or hk.username}.",
            )
        return redirect(
            f"{reverse('hotel:manager_housekeeping_schedule')}?week={redirect_week.isoformat()}"
        )

    grid: list[dict] = []
    for sec in sections:
        row = {"section": sec, "cells": []}
        for d in week_dates:
            row["cells"].append({"date": d, "assignment": existing.get((d, sec.pk))})
        grid.append(row)

    prev_week = week_start - timedelta(days=7)
    next_week = week_start + timedelta(days=7)

    return render(
        request,
        "hotel/manager/housekeeping_schedule.html",
        {
            "week_start": week_start,
            "week_end": week_end,
            "week_dates": week_dates,
            "sections": sections,
            "housekeepers": housekeepers,
            "grid": grid,
            "prev_week": prev_week,
            "next_week": next_week,
            "today": today,
        },
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_room_management(request: HttpRequest):
    """Live housekeeping room board (read-only); updates come from housekeeper portal."""
    room_board_rows = _build_room_board_rows()
    return render(
        request,
        "hotel/manager/room_management.html",
        {"room_board_rows": room_board_rows},
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_guest_images(request: HttpRequest):
    images = HotelGuestImage.objects.select_related(
        "room",
        "room_category",
        "recommended_item",
    ).order_by("-updated_at")
    return render(
        request,
        "hotel/manager/guest_images_list.html",
        {"images": images},
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_guest_image_create(request: HttpRequest):
    if request.method == "POST":
        form = ManagerHotelGuestImageForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(request, "Guest image saved.")
            return redirect("hotel:manager_guest_images")
    else:
        form = ManagerHotelGuestImageForm()
    return render(
        request,
        "hotel/manager/guest_image_form.html",
        {"form": form, "heading": "Add guest image", "is_edit": False},
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_guest_image_edit(request: HttpRequest, pk: int):
    obj = get_object_or_404(HotelGuestImage, pk=pk)
    if request.method == "POST":
        form = ManagerHotelGuestImageForm(request.POST, request.FILES, instance=obj)
        if form.is_valid():
            form.save()
            messages.success(request, "Guest image updated.")
            return redirect("hotel:manager_guest_images")
    else:
        form = ManagerHotelGuestImageForm(instance=obj)
    return render(
        request,
        "hotel/manager/guest_image_form.html",
        {"form": form, "heading": "Edit guest image", "is_edit": True, "object": obj},
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_guest_image_delete(request: HttpRequest, pk: int):
    obj = get_object_or_404(HotelGuestImage, pk=pk)
    if request.method == "POST":
        obj.delete()
        messages.success(request, "Guest image deleted.")
        return redirect("hotel:manager_guest_images")
    return render(
        request,
        "hotel/manager/guest_image_confirm_delete.html",
        {"object": obj},
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_fnb_snapshot(request: HttpRequest):
    fnb_rows = (
        Consumable.objects.filter(
            category__name__in=("Food", "Beverages"),
        )
        .select_related("category")
        .order_by("category__sort_order", "category__name", "name")
    )
    return render(
        request,
        "hotel/manager/fnb_snapshot.html",
        {"fnb_rows": fnb_rows},
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_guest_reflections(request: HttpRequest):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "delete_comments_selected":
            ids = _positive_int_ids(request, "comment_ids")
            if not ids:
                messages.warning(request, "Select at least one comment to remove.")
            else:
                qs_del = GuestComment.objects.filter(pk__in=ids)
                n_del = qs_del.count()
                qs_del.delete()
                messages.success(request, f"Removed {n_del} reflection(s).")
            return redirect("hotel:manager_guest_reflections")
        if action == "delete_all_comments":
            n_guest = GuestComment.objects.count()
            GuestComment.objects.all().delete()
            messages.success(request, f"Removed all {n_guest} guest reflection(s).")
            return redirect("hotel:manager_guest_reflections")

    sentiment_rows = list(
        GuestComment.objects.select_related("guest").order_by("-created_at")[:200]
    )
    return render(
        request,
        "hotel/manager/guest_reflections.html",
        {"sentiment_rows": sentiment_rows},
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_inventory(request: HttpRequest):
    required_catalog = {
        "Beverages": ("Soda", "Wine", "Water", "Beer", "Juice"),
        "Food": ("Matooke", "Rice", "Posho", "Meat", "Chicken"),
        "Cleaning products": ("Soap", "Brushes", "Jik"),
    }
    for cat_name, names in required_catalog.items():
        cat_obj, _ = ConsumableCategory.objects.get_or_create(name=cat_name)
        for nm in names:
            Consumable.objects.get_or_create(
                category=cat_obj,
                name=nm,
                defaults={
                    "quantity_on_hand": 0,
                    "low_stock_threshold": 0,
                    "unit_label": "units",
                },
            )

    selected_tab = (request.GET.get("tab") or "prices").strip().lower()
    if selected_tab not in {"prices", "menu", "time_schedule"}:
        selected_tab = "prices"
    category_tab_raw = (request.GET.get("category") or "").strip()

    category_qs = ConsumableCategory.objects.order_by("sort_order", "name")
    if category_qs.exists():
        active_category = (
            category_qs.filter(pk=category_tab_raw).first()
            if category_tab_raw.isdigit()
            else category_qs.first()
        )
    else:
        active_category = None

    consumable_qs = (
        Consumable.objects.select_related("category")
        .order_by("category__sort_order", "category__name", "name")
    )
    price_editor_qs = (
        consumable_qs.filter(category=active_category) if active_category else consumable_qs.none()
    )
    equipment_qs = Equipment.objects.all().order_by("name", "pk")
    meal_qs = MealSchedule.objects.filter(
        meal_type__in=(
            MealSchedule.MEAL_BREAKFAST,
            MealSchedule.MEAL_LUNCH,
            MealSchedule.MEAL_DINNER,
        )
    ).order_by("day_of_week", "start_time", "meal_type")
    low_stock_items = list(
        Consumable.objects.filter(quantity_on_hand__lte=F("low_stock_threshold"))
        .select_related("category")
        .order_by("category__sort_order", "category__name", "name")
    )

    if request.method == "POST":
        which = (request.POST.get("formset") or "").strip()
        if which == "category_add":
            name = (request.POST.get("category_name") or "").strip()
            show_on_guest_menu = request.POST.get("show_on_guest_menu") == "on"
            if not name:
                messages.warning(request, "Category name is required.")
            elif ConsumableCategory.objects.filter(name__iexact=name).exists():
                messages.info(request, "That category already exists.")
            else:
                ConsumableCategory.objects.create(
                    name=name,
                    show_on_guest_menu=show_on_guest_menu,
                )
                messages.success(request, f"Category '{name}' saved.")
            return redirect(reverse("hotel:manager_inventory"))
        if which == "category_edit":
            category = get_object_or_404(ConsumableCategory, pk=request.POST.get("category_id"))
            name = (request.POST.get("category_name") or "").strip()
            show_on_guest_menu = request.POST.get("show_on_guest_menu") == "on"
            if not name:
                messages.warning(request, "Category name cannot be empty.")
            elif ConsumableCategory.objects.exclude(pk=category.pk).filter(name__iexact=name).exists():
                messages.warning(request, "Another category with that name already exists.")
            else:
                category.name = name
                category.show_on_guest_menu = show_on_guest_menu
                category.save(update_fields=("name", "show_on_guest_menu"))
                messages.success(request, "Category updated.")
            return redirect(f"{reverse('hotel:manager_inventory')}?tab={selected_tab}&category={category.pk}")
        if which == "category_delete":
            category = get_object_or_404(ConsumableCategory, pk=request.POST.get("category_id"))
            removed_name = category.name
            category.delete()
            messages.success(request, f"Category '{removed_name}' and its items deleted.")
            return redirect(reverse("hotel:manager_inventory"))
        if which == "item_add":
            if not active_category:
                messages.warning(request, "Select a category first.")
                return redirect(f"{reverse('hotel:manager_inventory')}?tab=prices")
            item_name = (request.POST.get("item_name") or "").strip()
            item_unit = (request.POST.get("unit_label") or "").strip() or "units"
            image_url = (request.POST.get("card_image_url") or "").strip()[:512]
            show_on_guest_menu = request.POST.get("show_on_guest_menu") == "on"
            raw_price = (request.POST.get("unit_price") or "").strip()
            if not item_name:
                messages.warning(request, "Item name is required.")
                return redirect(
                    f"{reverse('hotel:manager_inventory')}?tab=prices&category={active_category.pk}"
                )
            try:
                unit_price = Decimal(raw_price).quantize(Decimal("0.01")) if raw_price else Decimal("0.00")
            except (InvalidOperation, ValueError, TypeError):
                messages.warning(request, "Enter a valid item price.")
                return redirect(
                    f"{reverse('hotel:manager_inventory')}?tab=prices&category={active_category.pk}"
                )
            if unit_price < 0:
                messages.warning(request, "Price cannot be negative.")
                return redirect(
                    f"{reverse('hotel:manager_inventory')}?tab=prices&category={active_category.pk}"
                )
            if Consumable.objects.filter(category=active_category, name__iexact=item_name).exists():
                messages.info(request, "That item already exists in this category.")
                return redirect(
                    f"{reverse('hotel:manager_inventory')}?tab=prices&category={active_category.pk}"
                )
            Consumable.objects.create(
                name=item_name,
                category=active_category,
                unit_label=item_unit,
                unit_price=unit_price,
                card_image_url=image_url,
                show_on_guest_menu=show_on_guest_menu,
                quantity_on_hand=0,
                low_stock_threshold=0,
            )
            messages.success(request, f"Added item '{item_name}' to {active_category.name}.")
            return redirect(
                f"{reverse('hotel:manager_inventory')}?tab=prices&category={active_category.pk}"
            )
        if which == "item_delete":
            row = get_object_or_404(Consumable, pk=request.POST.get("item_id"))
            cat_pk = row.category_id
            row_name = row.name
            row.delete()
            messages.success(request, f"Deleted item '{row_name}'.")
            return redirect(
                f"{reverse('hotel:manager_inventory')}?tab=prices&category={cat_pk}"
            )
        if which == "item_update":
            row = get_object_or_404(Consumable, pk=request.POST.get("item_id"))
            cat_pk = row.category_id
            item_name = (request.POST.get("item_name") or "").strip()
            item_unit = (request.POST.get("unit_label") or "").strip() or row.unit_label or "units"
            image_url = (request.POST.get("card_image_url") or "").strip()[:512]
            show_on_guest_menu = request.POST.get("show_on_guest_menu") == "on"
            raw_price = (request.POST.get("unit_price") or "").strip()
            if not item_name:
                messages.warning(request, "Item name is required.")
                return redirect(f"{reverse('hotel:manager_inventory')}?tab=prices&category={cat_pk}")
            try:
                unit_price = Decimal(raw_price).quantize(Decimal("0.01"))
            except (InvalidOperation, ValueError, TypeError):
                messages.warning(request, "Enter a valid price.")
                return redirect(f"{reverse('hotel:manager_inventory')}?tab=prices&category={cat_pk}")
            if unit_price < 0:
                messages.warning(request, "Price cannot be negative.")
                return redirect(f"{reverse('hotel:manager_inventory')}?tab=prices&category={cat_pk}")
            if Consumable.objects.exclude(pk=row.pk).filter(
                category=row.category, name__iexact=item_name
            ).exists():
                messages.warning(request, "Another item with that name already exists in this category.")
                return redirect(f"{reverse('hotel:manager_inventory')}?tab=prices&category={cat_pk}")

            old_price = row.unit_price
            row.name = item_name
            row.unit_label = item_unit
            row.unit_price = unit_price
            row.card_image_url = image_url
            row.show_on_guest_menu = show_on_guest_menu
            row.save(
                update_fields=(
                    "name",
                    "unit_label",
                    "unit_price",
                    "card_image_url",
                    "show_on_guest_menu",
                    "updated_at",
                )
            )

            if old_price != unit_price:
                _notify_receptionists_price_change(
                    request.user,
                    [f"- {row.name}: {old_price} -> {unit_price}"],
                )
                pending_orders = GuestConsumableOrder.objects.filter(
                    status=GuestConsumableOrder.STATUS_PENDING,
                    item_id=row.pk,
                )
                for order in pending_orders:
                    order.unit_price_snapshot = unit_price
                    order.total_price = (unit_price * order.quantity).quantize(Decimal("0.01"))
                    order.save(update_fields=("unit_price_snapshot", "total_price"))
            messages.success(request, f"Updated item '{row.name}'.")
            return redirect(f"{reverse('hotel:manager_inventory')}?tab=prices&category={cat_pk}")

        if which == "consumables":
            direct_delete_pk = (request.POST.get("delete_item_pk") or "").strip()
            if direct_delete_pk.isdigit():
                row = get_object_or_404(Consumable, pk=int(direct_delete_pk))
                cat_pk = row.category_id
                row_name = row.name
                row.delete()
                messages.success(request, f"Deleted item '{row_name}'.")
                return redirect(
                    f"{reverse('hotel:manager_inventory')}?tab=prices&category={cat_pk}"
                )
            consumable_formset = ConsumableInventoryFormSet(
                request.POST,
                queryset=price_editor_qs,
                prefix="inv_c",
            )
            equipment_formset = EquipmentInventoryFormSet(queryset=equipment_qs, prefix="inv_e")
            meal_formset = MealScheduleFormSet(queryset=meal_qs, prefix="inv_m")
            if consumable_formset.is_valid():
                price_before = {
                    row.pk: row.unit_price for row in price_editor_qs if row.pk
                }
                changed_prices: list[str] = []
                for form in consumable_formset.forms:
                    if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                        continue
                    if not form.instance.pk or "unit_price" not in form.changed_data:
                        continue
                    old_price = price_before.get(form.instance.pk)
                    new_price = form.cleaned_data.get("unit_price")
                    if old_price is None or new_price is None:
                        continue
                    if old_price != new_price:
                        changed_prices.append(
                            f"- {form.cleaned_data.get('name') or form.instance.name}: "
                            f"{old_price} -> {new_price}"
                        )
                consumable_formset.save()
                # Keep pending guest orders aligned with latest manager pricing edits.
                if changed_prices:
                    changed_item_ids = [
                        f.instance.pk
                        for f in consumable_formset.forms
                        if f.instance.pk and "unit_price" in (f.changed_data or [])
                    ]
                    if changed_item_ids:
                        pending_orders = GuestConsumableOrder.objects.select_related("item").filter(
                            status=GuestConsumableOrder.STATUS_PENDING,
                            item_id__in=changed_item_ids,
                        )
                        for order in pending_orders:
                            live_price = order.item.unit_price
                            order.unit_price_snapshot = live_price
                            order.total_price = (live_price * order.quantity).quantize(Decimal("0.01"))
                            order.save(update_fields=("unit_price_snapshot", "total_price"))
                _notify_receptionists_price_change(request.user, changed_prices)
                messages.success(
                    request,
                    "Item prices updated.",
                )
                target_cat = request.POST.get("category") or (str(active_category.pk) if active_category else "")
                suffix = f"&category={target_cat}" if target_cat else ""
                return redirect(f"{reverse('hotel:manager_inventory')}?tab={selected_tab}{suffix}")
            messages.error(request, "Consumables: correct the highlighted errors, then save again.")
        elif which == "equipment":
            equipment_formset = EquipmentInventoryFormSet(
                request.POST,
                queryset=equipment_qs,
                prefix="inv_e",
            )
            consumable_formset = ConsumableInventoryFormSet(queryset=consumable_qs, prefix="inv_c")
            meal_formset = MealScheduleFormSet(queryset=meal_qs, prefix="inv_m")
            if equipment_formset.is_valid():
                equipment_formset.save()
                messages.success(
                    request,
                    "Equipment registry saved — updates, new assets, and removals are applied.",
                )
                return redirect(f"{reverse('hotel:manager_inventory')}?tab={selected_tab}")
            messages.error(request, "Equipment: correct the highlighted errors, then save again.")
        elif which == "meals":
            meal_formset = MealScheduleFormSet(
                request.POST,
                queryset=meal_qs,
                prefix="inv_m",
            )
            consumable_formset = ConsumableInventoryFormSet(queryset=consumable_qs, prefix="inv_c")
            equipment_formset = EquipmentInventoryFormSet(queryset=equipment_qs, prefix="inv_e")
            if meal_formset.is_valid():
                meal_formset.save()
                messages.success(request, "Meal and breakfast schedule saved.")
                return redirect(f"{reverse('hotel:manager_inventory')}?tab=time_schedule")
            messages.error(request, "Meal schedule: correct the highlighted errors, then save again.")
            selected_tab = "time_schedule"
        else:
            consumable_formset = ConsumableInventoryFormSet(queryset=consumable_qs, prefix="inv_c")
            equipment_formset = EquipmentInventoryFormSet(queryset=equipment_qs, prefix="inv_e")
            meal_formset = MealScheduleFormSet(queryset=meal_qs, prefix="inv_m")
    else:
        consumable_formset = ConsumableInventoryFormSet(queryset=price_editor_qs, prefix="inv_c")
        equipment_formset = EquipmentInventoryFormSet(queryset=equipment_qs, prefix="inv_e")
        meal_formset = MealScheduleFormSet(queryset=meal_qs, prefix="inv_m")

    return render(
        request,
        "hotel/manager/inventory.html",
        {
            "consumable_formset": consumable_formset,
            "equipment_formset": equipment_formset,
            "meal_formset": meal_formset,
            "low_stock_items": low_stock_items,
            "inventory_tab": selected_tab,
            "pricing_categories": list(category_qs),
            "active_inventory_category": active_category,
            "menu_items": list(consumable_qs),
        },
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_reports_pdf(request: HttpRequest):
    briefing = DailyAiBriefing.objects.first()
    if briefing is None:
        messages.warning(request, "Generate an AI briefing first.")
        return redirect("hotel:manager_dashboard")

    buffer = exports.briefing_to_pdf(briefing.payload_html)
    filename = f"lounge-hotel-briefing-{timezone.now():%Y%m%d-%H%M}.pdf"
    return FileResponse(buffer, as_attachment=True, filename=filename)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_reports_excel(request: HttpRequest):
    briefing = DailyAiBriefing.objects.first()
    structured = {}
    if briefing and briefing.payload_json:
        structured = briefing.payload_json.get(
            "structured",
            briefing.payload_json,
        )
    if not structured:
        structured = ai_services.build_daily_analysis_context_bundle()

    buffer = exports.operational_workbook(structured if isinstance(structured, dict) else {})
    filename = f"lounge-hotel-operations-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buffer, as_attachment=True, filename=filename)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_food_review(request: HttpRequest):
    if request.method == "POST" and request.POST.get("action") == "refresh_dining_ai":
        result = ai_services.run_dining_intelligence_analysis()
        DiningIntelligenceBriefing.objects.create(
            payload_html=result.get("html") or "",
            payload_json=result.get("structured") if isinstance(result.get("structured"), dict) else {},
            summary_text=(result.get("markdown") or "")[:20000],
        )
        messages.success(request, "Dining intelligence analysis updated.")
        return redirect("hotel:manager_food_review")

    dining_intel = DiningIntelligenceBriefing.objects.first()
    dining_review_count = FoodReview.objects.count()
    dining_fnb_low_stock = Consumable.objects.filter(
        Q(category__name="Food") | Q(category__name="Beverages"),
        quantity_on_hand__lte=F("low_stock_threshold"),
    ).count()

    return render(
        request,
        "hotel/manager/food_reviews.html",
        {
            "dining_intel": dining_intel,
            "dining_review_count": dining_review_count,
            "dining_fnb_low_stock": dining_fnb_low_stock,
        },
    )


@login_required
@role_required(User.ROLE_MANAGER)
def manager_dining_intelligence_pdf(request: HttpRequest):
    briefing = DiningIntelligenceBriefing.objects.first()
    if not briefing or not (briefing.payload_html or "").strip():
        messages.warning(
            request,
            "Generate a dining intelligence report first using Refresh analysis.",
        )
        return redirect("hotel:manager_food_review")
    buffer = exports.dining_intelligence_to_pdf(briefing.payload_html)
    filename = f"lounge-dining-intelligence-{timezone.now():%Y%m%d-%H%M}.pdf"
    return FileResponse(buffer, as_attachment=True, filename=filename)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_feedback_audit(request: HttpRequest):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "delete_comments_selected":
            ids = _positive_int_ids(request, "comment_ids")
            if not ids:
                messages.warning(request, "Select at least one comment to remove.")
            else:
                qc = GuestComment.objects.filter(pk__in=ids)
                n_del = qc.count()
                qc.delete()
                messages.success(request, f"Removed {n_del} comment(s).")
            return redirect("hotel:manager_feedback_audit")
        if action == "delete_all_comments":
            n = GuestComment.objects.count()
            GuestComment.objects.all().delete()
            messages.success(request, f"Removed all {n} guest comment(s).")
            return redirect("hotel:manager_feedback_audit")
        if action == "delete_complaints_selected":
            ids = _positive_int_ids(request, "complaint_ids")
            if not ids:
                messages.warning(request, "Select at least one complaint to remove.")
            else:
                qc = Complaint.objects.filter(pk__in=ids)
                n_del = qc.count()
                qc.delete()
                messages.success(request, f"Removed {n_del} complaint(s).")
            return redirect("hotel:manager_feedback_audit")
        if action == "delete_all_complaints":
            n = Complaint.objects.count()
            Complaint.objects.all().delete()
            messages.success(request, f"Removed all {n} complaint(s).")
            return redirect("hotel:manager_feedback_audit")

        return redirect("hotel:manager_feedback_audit")

    comments = GuestComment.objects.select_related("guest").order_by("-created_at")
    complaints = Complaint.objects.select_related("guest").order_by("-created_at")
    requests_qs = ServiceRequest.objects.select_related(
        "guest", "service_part"
    ).order_by("-created_at")

    context = {"comments": comments, "complaints": complaints, "requests": requests_qs}
    return render(request, "hotel/manager/feedback_audit.html", context)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_export_guest_comments_xlsx(request: HttpRequest):
    buf = exports.guest_comments_to_excel()
    name = f"lounge-guest-comments-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_export_complaints_xlsx(request: HttpRequest):
    buf = exports.complaints_to_excel()
    name = f"lounge-complaints-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_export_service_requests_xlsx(request: HttpRequest):
    buf = exports.service_requests_to_excel()
    name = f"lounge-service-requests-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_export_booking_payments_xlsx(request: HttpRequest):
    buf = exports.booking_payments_to_excel()
    name = f"lounge-booking-payments-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_export_consumables_xlsx(request: HttpRequest):
    buf = exports.consumables_to_excel()
    name = f"lounge-consumables-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_export_equipment_xlsx(request: HttpRequest):
    buf = exports.equipment_to_excel()
    name = f"lounge-equipment-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_export_fnb_xlsx(request: HttpRequest):
    buf = exports.fnb_consumables_to_excel()
    name = f"lounge-fnb-stock-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_MANAGER)
def manager_export_food_reviews_xlsx(request: HttpRequest):
    buf = exports.food_reviews_to_excel()
    name = f"lounge-food-reviews-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_dashboard(request: HttpRequest):
    return redirect("hotel:receptionist_bookings")


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_legacy_open_complaints(request: HttpRequest):
    return redirect("hotel:receptionist_complaints")


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_add_guest(request: HttpRequest):
    if request.method == "POST":
        form = ReceptionGuestCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(
                request,
                (
                    f"Guest account “{user.username}” was created. "
                    f"Tell them to sign in with temporary password {User.RECEPTION_DESK_INITIAL_PASSWORD} "
                    "(digits 1 through 9); they will be required to choose a new password before using the portal."
                ),
            )
            return redirect("hotel:receptionist_guest_records")
    else:
        form = ReceptionGuestCreateForm()
    return render(
        request,
        "hotel/staff/receptionist_add_guest.html",
        {"form": form},
    )


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_desk_book_room(request: HttpRequest):
    """Create a reservation for a guest account (walk-in / phone / companion booking)."""
    if request.method == "POST":
        form = ReceptionDeskBookingForm(request.POST)
        if form.is_valid():
            guest = form.cleaned_data["guest"]
            room = form.cleaned_data["room"]
            ci = form.cleaned_data["check_in"]
            co = form.cleaned_data["check_out"]
            opt = form.cleaned_data["payment_option"]
            method = form.cleaned_data["payment_method"]
            code = uuid.uuid4().hex[:10].upper()

            with transaction.atomic():
                stay = Stay.objects.create(
                    guest=guest,
                    room=room,
                    reservation_code=code,
                    check_in=ci,
                    check_out=co,
                    status=Stay.STATUS_BOOKED,
                )
                total = stay.stay_line_total
                if opt == ReceptionDeskBookingForm.PAY_FULL and total and total > 0:
                    BookingPayment.objects.create(
                        stay=stay,
                        amount=total,
                        method=method,
                        status=BookingPayment.STATUS_PAID,
                        transaction_ref=f"FAKE-{uuid.uuid4().hex[:10].upper()}",
                        paid_at=timezone.now(),
                    )
                elif opt == ReceptionDeskBookingForm.PAY_PARTIAL:
                    amt = form.cleaned_data["initial_payment"]
                    if amt is None:
                        amt = Decimal("0")
                    if total and total > 0:
                        if amt >= total:
                            BookingPayment.objects.create(
                                stay=stay,
                                amount=total,
                                method=method,
                                status=BookingPayment.STATUS_PAID,
                                transaction_ref=f"FAKE-{uuid.uuid4().hex[:10].upper()}",
                                paid_at=timezone.now(),
                            )
                        else:
                            stay.partial_balance_received = amt
                            stay.save(update_fields=("partial_balance_received",))

            stay.refresh_from_db()

            if opt == ReceptionDeskBookingForm.PAY_FULL:
                msg = (
                    f"Reservation {code} for {guest.username} in room {room.room_number} "
                    "is confirmed with full payment logged."
                )
            elif opt == ReceptionDeskBookingForm.PAY_PARTIAL:
                msg = (
                    f"Reservation {code} for {guest.username} in room {room.room_number} "
                    f"created; partial desk payment recorded. Remaining balance: "
                    f"USh {stay.room_balance_remaining}."
                )
            else:
                msg = (
                    f"Reservation {code} for {guest.username} in room {room.room_number} "
                    "created — balance will show under Billing until settled."
                )
            messages.success(request, msg)
            return redirect("hotel:receptionist_billing")
    else:
        form = ReceptionDeskBookingForm()

    return render(
        request,
        "hotel/staff/receptionist_desk_book_room.html",
        {"form": form},
    )


def _reception_booking_stays_ordered():
    """Booked / in-house plus recent checked-out (same window as reception stay export)."""
    cutoff = timezone.localdate() - timedelta(days=120)
    return Stay.objects.select_related("guest", "room", "payment").filter(
        Q(status__in=(Stay.STATUS_BOOKED, Stay.STATUS_CHECKED_IN))
        | Q(status=Stay.STATUS_CHECKED_OUT, check_out__gte=cutoff)
    )


def _handle_reception_order_action(request: HttpRequest) -> bool:
    accept_pk = request.POST.get("order_accept_pk")
    reject_pk = request.POST.get("order_reject_pk")
    if not accept_pk and not reject_pk:
        return False

    if accept_pk:
        order = get_object_or_404(
            GuestConsumableOrder.objects.select_related("guest", "item"),
            pk=accept_pk,
        )
        if order.status != GuestConsumableOrder.STATUS_PENDING:
            messages.info(request, "Order is already processed.")
            return True
        with transaction.atomic():
            locked_order = GuestConsumableOrder.objects.select_for_update().select_related(
                "guest", "item"
            ).get(pk=order.pk)
            locked_item = Consumable.objects.select_for_update().get(pk=locked_order.item_id)
            if locked_order.status != GuestConsumableOrder.STATUS_PENDING:
                messages.info(request, "Order is already processed.")
                return True
            stock_sufficient = locked_item.quantity_on_hand >= locked_order.quantity
            # Always charge with current manager-set item price.
            live_price = locked_item.unit_price
            locked_order.unit_price_snapshot = live_price
            locked_order.total_price = (live_price * locked_order.quantity).quantize(
                Decimal("0.01")
            )
            if stock_sufficient:
                locked_item.quantity_on_hand -= locked_order.quantity
                locked_item.save(update_fields=("quantity_on_hand", "updated_at"))
            locked_order.status = GuestConsumableOrder.STATUS_ACCEPTED
            locked_order.accepted_by = request.user
            locked_order.accepted_at = timezone.now()
            note = (request.POST.get("order_note") or "").strip()
            if not stock_sufficient:
                low_stock_note = (
                    f"Accepted with low stock flag (available: {locked_item.quantity_on_hand})."
                )
                note = (f"{note} {low_stock_note}".strip() if note else low_stock_note)
            locked_order.receptionist_note = note[:300]
            locked_order.save(
                update_fields=(
                    "unit_price_snapshot",
                    "total_price",
                    "status",
                    "accepted_by",
                    "accepted_at",
                    "receptionist_note",
                )
            )
        HotelNotification.objects.create(
            recipient=order.guest,
            headline="Order approved",
            body=(
                f"Reception approved your order for {order.quantity} x {order.item.name}. "
                f"Charge posted: {order.total_price}."
            ),
        )
        if stock_sufficient:
            messages.success(request, f"Accepted order #{order.pk}. Stock and charge posted.")
        else:
            messages.success(
                request,
                f"Accepted order #{order.pk}. Charge posted with low-stock flag.",
            )
        return True

    order = get_object_or_404(
        GuestConsumableOrder.objects.select_related("guest", "item"),
        pk=reject_pk,
    )
    if order.status != GuestConsumableOrder.STATUS_PENDING:
        messages.info(request, "Order is already processed.")
        return True
    order.status = GuestConsumableOrder.STATUS_REJECTED
    order.accepted_by = request.user
    order.accepted_at = timezone.now()
    order.receptionist_note = (request.POST.get("order_note") or "").strip()[:300]
    order.save(update_fields=("status", "accepted_by", "accepted_at", "receptionist_note"))
    HotelNotification.objects.create(
        recipient=order.guest,
        headline="Order update",
        body=(
            f"Your order for {order.quantity} x {order.item.name} was not approved."
            + (f" Note: {order.receptionist_note}" if order.receptionist_note else "")
        ),
    )
    messages.success(request, f"Rejected order #{order.pk}.")
    return True


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_bookings(request: HttpRequest):
    if request.method == "POST":
        if _handle_reception_order_action(request):
            return redirect("hotel:receptionist_bookings")

        if request.POST.get("check_in_pk"):
            stay = get_object_or_404(Stay, pk=request.POST["check_in_pk"])
            if stay.status != Stay.STATUS_BOOKED:
                messages.warning(request, "That stay is not awaiting check-in.")
                return redirect("hotel:receptionist_bookings")
            stay.status = Stay.STATUS_CHECKED_IN
            stay.save(update_fields=("status",))
            messages.success(request, "Guest formally checked into LOUNGE HOTEL.")
            return redirect("hotel:receptionist_bookings")

        if request.POST.get("check_out_pk"):
            stay = get_object_or_404(Stay, pk=request.POST["check_out_pk"])
            if stay.status != Stay.STATUS_CHECKED_IN:
                messages.warning(request, "Only in-house stays can be checked out.")
                return redirect("hotel:receptionist_bookings")
            stay.status = Stay.STATUS_CHECKED_OUT
            stay.save(update_fields=("status",))
            messages.success(request, "Guest checked out — room released for housekeeping.")
            return redirect("hotel:receptionist_bookings")

        if request.POST.get("service_done_pk"):
            req = get_object_or_404(ServiceRequest, pk=request.POST["service_done_pk"])
            req.status = ServiceRequest.DONE
            req.save(update_fields=("status", "updated_at"))
            messages.success(request, "Service desk closed the ticket.")
            return redirect("hotel:receptionist_bookings")

        return redirect("hotel:receptionist_bookings")

    desk_stays = list(_reception_booking_stays_ordered())
    desk_stays.sort(
        key=lambda s: (
            0
            if s.status == Stay.STATUS_CHECKED_IN
            else 1
            if s.status == Stay.STATUS_BOOKED
            else 2,
            s.check_in.toordinal()
            if s.status != Stay.STATUS_CHECKED_OUT
            else -s.check_out.toordinal(),
        )
    )
    concierge_queue = ServiceRequest.objects.select_related("guest", "service_part").filter(
        status__in=(
            ServiceRequest.PENDING,
            ServiceRequest.IN_PROGRESS,
        )
    )
    pending_orders = GuestConsumableOrder.objects.select_related("guest", "item").filter(
        status=GuestConsumableOrder.STATUS_PENDING
    )[:40]

    return render(
        request,
        "hotel/staff/receptionist_bookings.html",
        {
            "desk_stays": desk_stays,
            "service_queue": concierge_queue,
            "pending_guest_orders": pending_orders,
        },
    )


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_orders(request: HttpRequest):
    active_order_tab = (request.GET.get("orders_tab") or "pending").strip().lower()
    if active_order_tab not in {"pending", "accepted", "recent", "declined"}:
        active_order_tab = "pending"
    if request.method == "POST":
        if request.POST.get("mark_notification_read"):
            note = get_object_or_404(
                HotelNotification,
                pk=request.POST.get("mark_notification_read"),
                recipient=request.user,
            )
            note.read_flag = True
            note.save(update_fields=("read_flag",))
            return redirect(f"{reverse('hotel:receptionist_orders')}?orders_tab=recent")

        handled = _handle_reception_order_action(request)
        if handled:
            if request.POST.get("order_accept_pk"):
                order = get_object_or_404(
                    GuestConsumableOrder,
                    pk=request.POST.get("order_accept_pk"),
                )
                if order.status == GuestConsumableOrder.STATUS_ACCEPTED:
                    return redirect(f"{reverse('hotel:receptionist_orders')}?orders_tab=accepted")
                return redirect(f"{reverse('hotel:receptionist_orders')}?orders_tab=pending")
            if request.POST.get("order_reject_pk"):
                order = get_object_or_404(
                    GuestConsumableOrder,
                    pk=request.POST.get("order_reject_pk"),
                )
                if order.status == GuestConsumableOrder.STATUS_REJECTED:
                    return redirect(f"{reverse('hotel:receptionist_orders')}?orders_tab=declined")
                return redirect(f"{reverse('hotel:receptionist_orders')}?orders_tab=pending")
            return redirect(f"{reverse('hotel:receptionist_orders')}?orders_tab={active_order_tab}")

    desk_notifications = HotelNotification.objects.filter(
        recipient=request.user,
        headline="New guest dining order",
    ).order_by("-created_at")[:20]
    pending_orders = GuestConsumableOrder.objects.select_related("guest", "item").filter(
        status=GuestConsumableOrder.STATUS_PENDING
    )[:100]
    accepted_orders = GuestConsumableOrder.objects.select_related("guest", "item", "accepted_by").filter(
        status=GuestConsumableOrder.STATUS_ACCEPTED
    ).order_by("-accepted_at", "-created_at")[:200]
    for accepted_order in accepted_orders:
        note_text = (accepted_order.receptionist_note or "").lower()
        accepted_order.is_low_stock_flagged = "low stock flag" in note_text
    declined_orders = GuestConsumableOrder.objects.select_related("guest", "item", "accepted_by").filter(
        status=GuestConsumableOrder.STATUS_REJECTED
    ).order_by("-accepted_at", "-created_at")[:200]
    return render(
        request,
        "hotel/staff/receptionist_orders.html",
        {
            "pending_orders": pending_orders,
            "accepted_orders": accepted_orders,
            "declined_orders": declined_orders,
            "desk_notifications": desk_notifications,
            "orders_tab": active_order_tab,
        },
    )


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_billing(request: HttpRequest):
    if request.method == "POST":
        action = request.POST.get("action")

        if action == "partial_stay_payment":
            stay_id = request.POST.get("stay_id")
            stay = get_object_or_404(
                Stay.objects.select_related("room", "payment"),
                pk=stay_id,
            )
            method = request.POST.get("method", BookingPayment.METHOD_CARD)
            valid_methods = {m[0] for m in BookingPayment.METHOD_CHOICES}
            if method not in valid_methods:
                method = BookingPayment.METHOD_CARD

            total = stay.stay_line_total
            if total is None or total <= 0:
                messages.warning(
                    request,
                    "This stay has no billable room nights — partial payment is not available.",
                )
                return redirect("hotel:receptionist_billing")

            raw_amt = (request.POST.get("amount") or "").strip()
            try:
                amt = Decimal(raw_amt).quantize(Decimal("0.01"))
            except (InvalidOperation, ValueError, TypeError):
                messages.warning(request, "Enter a valid partial amount.")
                return redirect("hotel:receptionist_billing")

            if amt <= 0:
                messages.warning(request, "Amount must be greater than zero.")
                return redirect("hotel:receptionist_billing")

            with transaction.atomic():
                locked = Stay.objects.select_for_update().select_related(
                    "room", "payment"
                ).get(pk=stay.pk)
                balance = locked.room_balance_remaining
                if balance <= 0:
                    messages.info(
                        request,
                        f"Reservation {locked.reservation_code} has no balance to apply.",
                    )
                    return redirect("hotel:receptionist_billing")
                if amt > balance:
                    messages.warning(
                        request,
                        f"Amount exceeds balance remaining (USh {balance}).",
                    )
                    return redirect("hotel:receptionist_billing")

                new_partial = (locked.partial_balance_received or Decimal("0")) + amt
                line_total = locked.stay_line_total or Decimal("0")
                if new_partial >= line_total:
                    locked.partial_balance_received = Decimal("0")
                    locked.save(update_fields=("partial_balance_received",))
                    pay, _ = BookingPayment.objects.get_or_create(
                        stay=locked,
                        defaults={
                            "amount": line_total,
                            "method": method,
                            "status": BookingPayment.STATUS_PENDING,
                        },
                    )
                    pay.amount = line_total
                    pay.method = method
                    pay.status = BookingPayment.STATUS_PAID
                    pay.paid_at = timezone.now()
                    pay.transaction_ref = f"FAKE-{uuid.uuid4().hex[:10].upper()}"
                    pay.save()
                    messages.success(
                        request,
                        f"Partial and final amount recorded for {locked.reservation_code} "
                        f"({pay.transaction_ref}).",
                    )
                else:
                    locked.partial_balance_received = new_partial
                    locked.save(update_fields=("partial_balance_received",))
                    messages.success(
                        request,
                        f"Logged partial of USh {amt} for {locked.reservation_code}.",
                    )
            return redirect("hotel:receptionist_billing")

        if action == "complete_stay_payment":
            stay = get_object_or_404(
                Stay.objects.select_related("room", "payment"),
                pk=request.POST.get("stay_id"),
            )
            method = request.POST.get("method", BookingPayment.METHOD_CARD)
            valid_methods = {m[0] for m in BookingPayment.METHOD_CHOICES}
            if method not in valid_methods:
                method = BookingPayment.METHOD_CARD

            if stay.is_paid:
                messages.info(request, f"Reservation {stay.reservation_code} is already paid.")
                return redirect("hotel:receptionist_billing")

            amount = stay.stay_line_total or (
                Decimal(stay.room.price_per_night) if stay.room_id else Decimal("0")
            )
            with transaction.atomic():
                locked = Stay.objects.select_for_update().select_related(
                    "room", "payment"
                ).get(pk=stay.pk)
                payment, _ = BookingPayment.objects.get_or_create(
                    stay=locked,
                    defaults={
                        "amount": amount,
                        "method": method,
                        "status": BookingPayment.STATUS_PENDING,
                    },
                )
                payment.amount = amount
                payment.method = method
                payment.status = BookingPayment.STATUS_PAID
                payment.paid_at = timezone.now()
                payment.transaction_ref = f"FAKE-{uuid.uuid4().hex[:10].upper()}"
                payment.save()
                locked.partial_balance_received = Decimal("0")
                locked.save(update_fields=("partial_balance_received",))
            messages.success(
                request,
                f"Logged simulated payment for {stay.reservation_code} (reference {payment.transaction_ref}).",
            )
            return redirect("hotel:receptionist_billing")

        return redirect("hotel:receptionist_billing")

    recent_payments = BookingPayment.objects.select_related(
        "stay",
        "stay__guest",
        "stay__room",
    ).order_by("-created_at")[:50]

    cutoff = timezone.localdate() - timedelta(days=120)
    billing_candidates = (
        Stay.objects.select_related("guest", "room", "payment")
        .filter(
            Q(status__in=(Stay.STATUS_BOOKED, Stay.STATUS_CHECKED_IN))
            | Q(status=Stay.STATUS_CHECKED_OUT, check_out__gte=cutoff)
        )
        .order_by("check_in")
    )
    unpaid_stays = [s for s in billing_candidates if not s.is_paid and s.stay_line_total][:200]

    payment_totals = BookingPayment.objects.filter(
        status=BookingPayment.STATUS_PAID
    ).aggregate(total=Sum("amount"))
    unpaid_count = len(unpaid_stays)

    pending_experience = ExperienceReservation.objects.select_related("guest", "item").order_by(
        "-created_at"
    )[:40]

    return render(
        request,
        "hotel/staff/receptionist_billing.html",
        {
            "recent_payments": recent_payments,
            "unpaid_stays": unpaid_stays,
            "total_collected": payment_totals["total"] or 0,
            "unpaid_booking_count": unpaid_count,
            "pending_experience": pending_experience,
        },
    )


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_open_complaints(request: HttpRequest):
    if request.method == "POST":
        if request.POST.get("close_complaint_pk"):
            complaint = get_object_or_404(
                Complaint, pk=request.POST["close_complaint_pk"]
            )
            complaint.status = Complaint.RESOLVED
            complaint.save(update_fields=("status",))
            messages.success(request, "Complaint marked resolved.")
            return redirect("hotel:receptionist_complaints")

        action = request.POST.get("action")
        if action == "delete_complaints_selected":
            ids = _positive_int_ids(request, "complaint_ids")
            if not ids:
                messages.warning(request, "Select at least one complaint to remove.")
            else:
                qc = Complaint.objects.filter(pk__in=ids)
                n_del = qc.count()
                qc.delete()
                messages.success(request, f"Removed {n_del} complaint(s).")
            return redirect("hotel:receptionist_complaints")
        if action == "delete_all_complaints":
            n = Complaint.objects.count()
            Complaint.objects.all().delete()
            messages.success(request, f"Removed all {n} complaint(s).")
            return redirect("hotel:receptionist_complaints")

        return redirect("hotel:receptionist_complaints")

    complaints_all = Complaint.objects.select_related("guest").order_by("-created_at")

    return render(
        request,
        "hotel/staff/receptionist_complaints.html",
        {"complaints_all": complaints_all},
    )


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_housekeeping_coordination(request: HttpRequest):
    housekeeping_tickets = (
        ServiceRequest.objects.select_related("guest", "service_part", "stay")
        .filter(service_part__housekeeping_related=True)
        .exclude(status=ServiceRequest.DONE)
        .order_by("status", "-created_at")
    )
    recent_departures = Stay.objects.select_related("guest", "room").filter(
        status=Stay.STATUS_CHECKED_OUT,
    ).order_by("-check_out")[:30]
    room_board_rows = _build_room_board_rows()

    return render(
        request,
        "hotel/staff/receptionist_housekeeping.html",
        {
            "housekeeping_tickets": housekeeping_tickets,
            "recent_departures": recent_departures,
            "room_board_rows": room_board_rows,
        },
    )


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_guest_records(request: HttpRequest):
    if request.method == "POST" and request.POST.get("action") == "update_guest":
        guest = get_object_or_404(
            User.objects.filter(role=User.ROLE_GUEST),
            pk=request.POST.get("guest_id"),
        )
        form = GuestReceptionUpdateForm(request.POST, instance=guest)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                f"Updated profile for {guest.username}.",
            )
            return redirect("hotel:receptionist_guest_records")
        messages.error(request, "Please correct the highlighted fields.")
        stay_prefetch_err = Prefetch(
            "stays",
            queryset=Stay.objects.select_related("room").order_by("-check_in"),
        )
        guests_err = (
            User.objects.filter(role=User.ROLE_GUEST)
            .annotate(total_stays=Count("stays", distinct=True))
            .prefetch_related(stay_prefetch_err)
            .order_by("username")
        )
        active_lookup_err = {}
        for s in Stay.objects.select_related("room").filter(
            status__in=(Stay.STATUS_BOOKED, Stay.STATUS_CHECKED_IN),
        ):
            active_lookup_err[s.guest_id] = s
        guest_rows_err = []
        for g in guests_err:
            stays_pf = list(g.stays.all())
            guest_rows_err.append(
                {
                    "profile": g,
                    "active_stay": active_lookup_err.get(g.pk),
                    "last_stay": stays_pf[0] if stays_pf else None,
                }
            )
        return render(
            request,
            "hotel/staff/receptionist_guest_records.html",
            {
                "guest_records": guest_rows_err,
                "editing_guest": guest,
                "edit_form": form,
            },
        )

    stay_prefetch = Prefetch(
        "stays",
        queryset=Stay.objects.select_related("room").order_by("-check_in"),
    )
    guests = (
        User.objects.filter(role=User.ROLE_GUEST)
        .annotate(total_stays=Count("stays", distinct=True))
        .prefetch_related(stay_prefetch)
        .order_by("username")
    )

    active_lookup = {}
    for s in Stay.objects.select_related("room").filter(
        status__in=(Stay.STATUS_BOOKED, Stay.STATUS_CHECKED_IN),
    ):
        active_lookup[s.guest_id] = s

    guest_rows = []
    for g in guests:
        stays_pf = list(g.stays.all())
        guest_rows.append(
            {
                "profile": g,
                "active_stay": active_lookup.get(g.pk),
                "last_stay": stays_pf[0] if stays_pf else None,
            }
        )

    editing_guest = None
    edit_form = None
    raw_edit = request.GET.get("edit")
    if raw_edit:
        try:
            eg = User.objects.get(pk=int(raw_edit), role=User.ROLE_GUEST)
        except (ValueError, TypeError, User.DoesNotExist):
            eg = None
        if eg is not None:
            editing_guest = eg
            edit_form = GuestReceptionUpdateForm(instance=eg)

    return render(
        request,
        "hotel/staff/receptionist_guest_records.html",
        {
            "guest_records": guest_rows,
            "editing_guest": editing_guest,
            "edit_form": edit_form,
        },
    )


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_export_stays_xlsx(request: HttpRequest):
    buf = exports.reception_booking_stays_to_excel()
    name = f"lounge-reception-stays-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_export_concierge_xlsx(request: HttpRequest):
    buf = exports.reception_concierge_queue_to_excel()
    name = f"lounge-reception-concierge-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_export_complaints_xlsx(request: HttpRequest):
    buf = exports.complaints_to_excel()
    name = f"lounge-reception-complaints-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_export_housekeeping_xlsx(request: HttpRequest):
    buf = exports.reception_housekeeping_coordination_to_excel()
    name = f"lounge-reception-housekeeping-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_export_guests_xlsx(request: HttpRequest):
    buf = exports.reception_guest_directory_to_excel()
    name = f"lounge-reception-guests-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_export_experience_xlsx(request: HttpRequest):
    buf = exports.reception_experience_reservations_to_excel()
    name = f"lounge-reception-experience-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


@login_required
@role_required(User.ROLE_RECEPTIONIST)
def receptionist_export_booking_payments_xlsx(request: HttpRequest):
    buf = exports.booking_payments_to_excel()
    name = f"lounge-reception-booking-payments-{timezone.now():%Y%m%d-%H%M}.xlsx"
    return FileResponse(buf, as_attachment=True, filename=name)


def _staff_messaging_peers(user: User):
    return User.objects.filter(
        role__in=(
            User.ROLE_MANAGER,
            User.ROLE_RECEPTIONIST,
            User.ROLE_HOUSEKEEPER,
        )
    ).exclude(pk=user.pk).order_by("username")


@login_required
@role_required(User.ROLE_MANAGER, User.ROLE_RECEPTIONIST, User.ROLE_HOUSEKEEPER)
def staff_messages(request: HttpRequest):
    """Direct messages between manager, receptionist, and housekeeper (not guests)."""
    peers_qs = _staff_messaging_peers(request.user)
    raw_with = request.GET.get("with") or request.POST.get("with")
    partner = None
    if raw_with:
        partner = get_object_or_404(peers_qs, pk=raw_with)

    thread: list[StaffDirectMessage] = []
    if partner and request.method == "GET":
        StaffDirectMessage.objects.filter(
            recipient=request.user,
            sender=partner,
            read_at__isnull=True,
        ).update(read_at=timezone.now())
    unread_by_sender = Counter(
        StaffDirectMessage.objects.filter(
            recipient=request.user, read_at__isnull=True
        ).values_list("sender_id", flat=True)
    )
    peer_rows = [
        {"peer": p, "unread": unread_by_sender.get(p.pk, 0)} for p in peers_qs
    ]
    if partner:
        thread = list(
            StaffDirectMessage.objects.filter(
                Q(sender=request.user, recipient=partner)
                | Q(sender=partner, recipient=request.user)
            )
            .select_related("sender", "recipient")
            .order_by("created_at")
        )

    if request.method == "POST":
        delete_pk = (request.POST.get("delete_message_pk") or "").strip()
        if delete_pk.isdigit():
            msg = get_object_or_404(
                StaffDirectMessage.objects.filter(
                    Q(sender=request.user) | Q(recipient=request.user)
                ),
                pk=int(delete_pk),
            )
            peer_id = (
                msg.recipient_id if msg.sender_id == request.user.pk else msg.sender_id
            )
            msg.delete()
            messages.success(request, "Message deleted.")
            return redirect(f"{reverse('hotel:staff_messages')}?with={peer_id}")

        form = StaffMessageComposeForm(request.POST, sender=request.user)
        if form.is_valid():
            msg = form.save()
            whatsapp_notify.notify_staff_dm_recipient(
                recipient=msg.recipient,
                sender=request.user,
                snippet=msg.body,
            )
            messages.success(request, "Message sent.")
            return redirect(f"{reverse('hotel:staff_messages')}?with={msg.recipient_id}")
        messages.error(request, "Could not send the message. Check the form and try again.")
    else:
        initial = {}
        if partner:
            initial["recipient"] = partner
        form = StaffMessageComposeForm(sender=request.user, initial=initial)

    return render(
        request,
        "hotel/staff/staff_messages.html",
        {
            "peer_rows": peer_rows,
            "partner": partner,
            "thread": thread,
            "form": form,
        },
    )


@login_required
@role_required(User.ROLE_HOUSEKEEPER)
def housekeeper_dashboard(request: HttpRequest):
    today = timezone.localdate()
    if request.method == "POST":
        if request.POST.get("start_pk"):
            req = get_object_or_404(ServiceRequest, pk=request.POST["start_pk"])
            req.status = ServiceRequest.IN_PROGRESS
            req.save(update_fields=("status", "updated_at"))
            return redirect("hotel:housekeeper_dashboard")

        if request.POST.get("done_pk"):
            req = get_object_or_404(ServiceRequest, pk=request.POST["done_pk"])
            req.status = ServiceRequest.DONE
            req.save(update_fields=("status", "updated_at"))
            return redirect("hotel:housekeeper_dashboard")

    housekeeping_tickets = ServiceRequest.objects.select_related(
        "guest",
        "service_part",
        "stay",
    ).filter(
        service_part__housekeeping_related=True,
    ).exclude(status=ServiceRequest.DONE)

    roster_end = today + timedelta(days=13)
    hk_roster = list(
        HousekeepingDailyAssignment.objects.filter(
            housekeeper=request.user,
            work_date__gte=today,
            work_date__lte=roster_end,
        ).select_related("section").order_by("work_date", "section__sort_order", "section_id")
    )

    return render(
        request,
        "hotel/staff/housekeeper.html",
        {
            "tickets": housekeeping_tickets,
            "hk_roster": hk_roster,
            "hk_active": "requests",
        },
    )


@login_required
@role_required(User.ROLE_HOUSEKEEPER)
def housekeeper_board(request: HttpRequest):
    allowed_statuses = {
        HousekeepingRoomBoardEntry.STATUS_CLEANING,
        HousekeepingRoomBoardEntry.STATUS_MAINTENANCE,
        HousekeepingRoomBoardEntry.STATUS_ISSUE,
        HousekeepingRoomBoardEntry.STATUS_READY,
    }
    if request.method == "POST":
        raw_room = (request.POST.get("room_id") or "").strip()
        status = (request.POST.get("hk_status") or "").strip()
        if raw_room.isdigit() and status in allowed_statuses:
            room = get_object_or_404(Room, pk=int(raw_room), active=True)
            issue_detail = (request.POST.get("issue_detail") or "").strip()[:500]
            new_issue = (
                issue_detail
                if status == HousekeepingRoomBoardEntry.STATUS_ISSUE
                else ""
            ).strip()
            existing = (
                HousekeepingRoomBoardEntry.objects.filter(room=room)
                .values("status", "issue_detail")
                .first()
            )
            old_status = existing["status"] if existing else None
            old_issue = (existing.get("issue_detail") or "").strip() if existing else ""
            entry, created = HousekeepingRoomBoardEntry.objects.get_or_create(
                room=room,
                defaults={
                    "status": HousekeepingRoomBoardEntry.STATUS_READY,
                    "updated_by": request.user,
                },
            )
            entry.status = status
            entry.issue_detail = new_issue if status == HousekeepingRoomBoardEntry.STATUS_ISSUE else ""
            entry.updated_by = request.user
            entry.save()
            if (
                existing is None
                and status == HousekeepingRoomBoardEntry.STATUS_READY
                and not new_issue
            ):
                changed = False
            else:
                changed = created or (old_status != status) or (old_issue != (entry.issue_detail or "").strip())
            _notify_room_board_watchers(
                housekeeper=request.user,
                room=room,
                entry=entry,
                changed=changed,
            )
            messages.success(request, f"Room {room.room_number} marked: {entry.get_status_display()}.")
        return redirect("hotel:housekeeper_board")

    room_board_rows = _build_room_board_rows()
    roster_end = timezone.localdate() + timedelta(days=13)
    today = timezone.localdate()
    hk_roster = list(
        HousekeepingDailyAssignment.objects.filter(
            housekeeper=request.user,
            work_date__gte=today,
            work_date__lte=roster_end,
        ).select_related("section").order_by("work_date", "section__sort_order", "section_id")
    )

    return render(
        request,
        "hotel/staff/housekeeper_board.html",
        {
            "room_board_rows": room_board_rows,
            "hk_roster": hk_roster,
            "hk_active": "board",
        },
    )


@login_required
def notify_pulse(request: HttpRequest):
    """JSON unread counts for WhatsApp-style in-browser alerts (staff DMs + guest inbox)."""
    role = getattr(request.user, "role", None)
    out: dict = {"ok": True, "role": role or ""}
    if role in (User.ROLE_MANAGER, User.ROLE_RECEPTIONIST, User.ROLE_HOUSEKEEPER):
        out["staff_dm_unread"] = StaffDirectMessage.objects.filter(
            recipient=request.user,
            read_at__isnull=True,
        ).count()
    else:
        out["staff_dm_unread"] = None
    if role == User.ROLE_GUEST:
        out["guest_notifications_unread"] = HotelNotification.objects.filter(
            recipient=request.user,
            read_flag=False,
        ).count()
    else:
        out["guest_notifications_unread"] = None
    if role == User.ROLE_MANAGER:
        out["manager_low_stock_count"] = Consumable.objects.filter(
            quantity_on_hand__lte=F("low_stock_threshold"),
        ).count()
    else:
        out["manager_low_stock_count"] = None
    return JsonResponse(out)


@login_required
@role_required(User.ROLE_MANAGER, User.ROLE_HOUSEKEEPER, User.ROLE_RECEPTIONIST)
def low_stock_pulse(request: HttpRequest):
    """JSON feed for realtime stock alerting (professional portal)."""

    payload = []

    queryset = Consumable.objects.filter(
        quantity_on_hand__lte=F("low_stock_threshold"),
    ).order_by("category", "name")
    for row in queryset.values(
        "name",
        "category",
        "quantity_on_hand",
        "low_stock_threshold",
        "unit_label",
    ):
        payload.append(
            {
                "name": row["name"],
                "category": row["category"],
                "quantity_on_hand": row["quantity_on_hand"],
                "low_stock_threshold": row["low_stock_threshold"],
                "unit_label": row["unit_label"],
            }
        )

    return JsonResponse(
        {"ok": True, "items": payload, "server_time": timezone.now().isoformat()},
        safe=False,
    )
