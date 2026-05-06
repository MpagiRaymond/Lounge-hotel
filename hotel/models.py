from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

# Guest-facing card imagery (Unsplash); used when `card_image_url` is empty.
_ROOM_CATEGORY_DEFAULT_CARD: dict[str, str] = {
    "deluxe": "https://images.unsplash.com/photo-1618773928121-c32242e63f39?w=900&q=80&auto=format&fit=crop",
    "family": "https://images.unsplash.com/photo-1578683010236-d716f9a3f461?w=900&q=80&auto=format&fit=crop",
    "suite": "https://images.unsplash.com/photo-1631049307264-da0ec9d70304?w=900&q=80&auto=format&fit=crop",
    "studio": "https://images.unsplash.com/photo-1522771739844-6a9f6d5f14af?w=900&q=80&auto=format&fit=crop",
}
_DEFAULT_HOTEL_CARD = "https://images.unsplash.com/photo-1566073771259-6a8506099945?w=900&q=80&auto=format&fit=crop"
_EXPERIENCE_CARD_ROTATION: tuple[str, ...] = (
    "https://images.unsplash.com/photo-1514933651103-005eec06c04b?w=900&q=80&auto=format&fit=crop",
    "https://images.unsplash.com/photo-1469854523086-cc02fe5d8800?w=900&q=80&auto=format&fit=crop",
    "https://images.unsplash.com/photo-1540555700478-4be289fbecef?w=900&q=80&auto=format&fit=crop",
    "https://images.unsplash.com/photo-1544161515-4ab6ce6db874?w=900&q=80&auto=format&fit=crop",
    "https://images.unsplash.com/photo-1504674900247-0877df9cc836?w=900&q=80&auto=format&fit=crop",
    "https://images.unsplash.com/photo-1414235077428-338989a2e8c0?w=900&q=80&auto=format&fit=crop",
    "https://images.unsplash.com/photo-1499696010180-025ede6d1d1a?w=900&q=80&auto=format&fit=crop",
    "https://images.unsplash.com/photo-1507038738689-803004fbede1?w=900&q=80&auto=format&fit=crop",
)


def room_card_fallback_url(category_slug: str) -> str:
    return _ROOM_CATEGORY_DEFAULT_CARD.get(category_slug, _DEFAULT_HOTEL_CARD)


class RoomCategory(models.Model):
    """Rate-card grouping (deluxe, suite, family, etc.) for bulk pricing updates."""

    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=80, unique=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("sort_order", "name")

    def __str__(self):
        return self.name


class Room(models.Model):
    """Bookable accommodation unit with public rate card."""

    room_number = models.CharField(max_length=12, unique=True)
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    category = models.ForeignKey(
        RoomCategory,
        on_delete=models.PROTECT,
        related_name="rooms",
    )
    price_per_night = models.DecimalField(max_digits=10, decimal_places=2)
    max_guests = models.PositiveSmallIntegerField(default=2)
    sort_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    card_image_url = models.URLField(
        max_length=512,
        blank=True,
        help_text="Photo for guest room cards; leave blank to use the category default.",
    )

    class Meta:
        ordering = ("sort_order", "room_number")

    def __str__(self):
        return f"{self.room_number} — {self.title}"

    def get_card_image_url(self) -> str:
        from django.apps import apps

        HotelGuestImage = apps.get_model("hotel", "HotelGuestImage")
        row = HotelGuestImage.objects.filter(room_id=self.pk).first()
        if row:
            u = row.resolve_url()
            if u:
                return u
        u = (self.card_image_url or "").strip()
        if u:
            return u
        if self.category_id:
            crow = HotelGuestImage.objects.filter(room_category_id=self.category_id).first()
            if crow:
                cu = crow.resolve_url()
                if cu:
                    return cu
        slug = getattr(self.category, "slug", "") or ""
        return room_card_fallback_url(slug)


class Stay(models.Model):
    STATUS_BOOKED = "booked"
    STATUS_CHECKED_IN = "checked_in"
    STATUS_CHECKED_OUT = "checked_out"

    STATUS_CHOICES = (
        (STATUS_BOOKED, "Booked"),
        (STATUS_CHECKED_IN, "Checked in"),
        (STATUS_CHECKED_OUT, "Checked out"),
    )

    guest = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="stays",
    )
    room = models.ForeignKey(
        Room,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="stays",
    )
    reservation_code = models.CharField(max_length=32)
    room_number = models.CharField(max_length=12)
    check_in = models.DateField()
    check_out = models.DateField()
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_BOOKED
    )
    partial_balance_received = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0"),
        help_text="Simulated partial room payments taken at reception before final settlement.",
    )

    class Meta:
        ordering = ("-check_in",)

    def __str__(self):
        return f"{self.room_number} ({self.guest})"

    @property
    def stay_nights(self) -> int:
        return max(0, (self.check_out - self.check_in).days)

    @property
    def stay_line_total(self) -> Decimal | None:
        if not self.room_id or self.stay_nights <= 0:
            return None
        return Decimal(self.room.price_per_night) * self.stay_nights

    def save(self, *args, **kwargs):
        if self.room_id:
            self.room_number = self.room.room_number
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        if self.check_out and self.check_in and self.check_out <= self.check_in:
            raise ValidationError({"check_out": "Check-out must be after check-in."})

    @property
    def room_balance_remaining(self) -> Decimal:
        """Room folio balance before checkout (full stay total minus desk partials)."""
        total = self.stay_line_total
        if total is None:
            return Decimal("0")
        total = Decimal(total)
        try:
            if self.payment.status == BookingPayment.STATUS_PAID:
                return Decimal("0")
        except BookingPayment.DoesNotExist:
            pass
        return max(Decimal("0"), total - self.partial_balance_received)

    @property
    def is_paid(self) -> bool:
        total = self.stay_line_total
        if total is not None and total > 0 and self.partial_balance_received >= total:
            return True
        try:
            payment = self.payment
        except BookingPayment.DoesNotExist:
            return False
        return payment.status == BookingPayment.STATUS_PAID


class BookingPayment(models.Model):
    STATUS_PENDING = "pending"
    STATUS_PAID = "paid"

    STATUS_CHOICES = (
        (STATUS_PENDING, "Pending"),
        (STATUS_PAID, "Paid"),
    )

    METHOD_CARD = "card"
    METHOD_MOBILE = "mobile_money"
    METHOD_CASH = "cash"

    METHOD_CHOICES = (
        (METHOD_CARD, "Card"),
        (METHOD_MOBILE, "Mobile Money"),
        (METHOD_CASH, "Cash"),
    )

    stay = models.OneToOneField(Stay, on_delete=models.CASCADE, related_name="payment")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=20, choices=METHOD_CHOICES, default=METHOD_CARD)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_PENDING)
    transaction_ref = models.CharField(max_length=40, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"Payment for {self.stay.reservation_code}"


class RecommendedItem(models.Model):
    """Curated picks shown on the guest Recommended page."""

    SECTION_FEATURED = "featured"
    SECTION_MORE = "more"
    SECTION_CHOICES = (
        (SECTION_FEATURED, "Featured picks"),
        (SECTION_MORE, "More suggestions"),
    )

    title = models.CharField(max_length=160)
    blurb = models.TextField(blank=True)
    tag = models.CharField(
        max_length=64,
        blank=True,
        help_text='Short label, e.g. "Evening · Rooftop".',
    )
    accent = models.CharField(
        max_length=16,
        blank=True,
        help_text="Optional single emoji or symbol for the card.",
    )
    section = models.CharField(
        max_length=16,
        choices=SECTION_CHOICES,
        default=SECTION_FEATURED,
    )
    sort_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    card_image_url = models.URLField(
        max_length=512,
        blank=True,
        help_text="Hero photo on the guest Recommended card; leave blank for a rotated default.",
    )

    class Meta:
        ordering = ("sort_order", "title")

    def __str__(self):
        return self.title

    def get_card_image_url(self) -> str:
        from django.apps import apps

        HotelGuestImage = apps.get_model("hotel", "HotelGuestImage")
        row = HotelGuestImage.objects.filter(recommended_item_id=self.pk).first()
        if row:
            u = row.resolve_url()
            if u:
                return u
        u = (self.card_image_url or "").strip()
        if u:
            return u
        idx = (self.pk or 0) % len(_EXPERIENCE_CARD_ROTATION)
        return _EXPERIENCE_CARD_ROTATION[idx]


class ExperienceReservation(models.Model):
    """Simulated deposit hold for a recommended experience (concierge fulfillment)."""

    guest = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="experience_reservations",
    )
    item = models.ForeignKey(
        RecommendedItem,
        on_delete=models.CASCADE,
        related_name="experience_bookings",
    )
    preferred_date = models.DateField()
    party_size = models.PositiveSmallIntegerField(default=2)
    method = models.CharField(
        max_length=20,
        choices=BookingPayment.METHOD_CHOICES,
        default=BookingPayment.METHOD_CARD,
    )
    deposit_amount = models.DecimalField(max_digits=10, decimal_places=2)
    transaction_ref = models.CharField(max_length=40)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.item.title} ({self.guest}) {self.preferred_date}"

    @staticmethod
    def compute_deposit(party_size: int) -> Decimal:
        size = max(1, party_size)
        base = Decimal("180000.00")
        extra = Decimal("65000.00") * Decimal(max(0, size - 1))
        return (base + extra).quantize(Decimal("0.01"))


class HotelNotification(models.Model):
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="hotel_notifications",
    )
    headline = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    read_flag = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.headline


class Complaint(models.Model):
    OPEN = "open"
    ACK = "acknowledged"
    RESOLVED = "resolved"

    STATUS_CHOICES = (
        (OPEN, "Open"),
        (ACK, "Acknowledged"),
        (RESOLVED, "Resolved"),
    )

    guest = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="complaints",
    )
    related_stay = models.ForeignKey(
        Stay, null=True, blank=True, on_delete=models.SET_NULL, related_name="complaints"
    )
    subject = models.CharField(max_length=160)
    details = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=OPEN)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.subject


class ServicePart(models.Model):
    """Predefined service options guests ask for."""

    slug = models.SlugField(unique=True)
    label = models.CharField(max_length=120)
    description = models.CharField(max_length=255, blank=True)
    housekeeping_related = models.BooleanField(default=False)
    maintenance_related = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("label",)

    def __str__(self):
        return self.label


class ServiceRequest(models.Model):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"

    STATUS_CHOICES = (
        (PENDING, "Pending"),
        (IN_PROGRESS, "In progress"),
        (DONE, "Done"),
    )

    guest = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="service_requests",
    )
    stay = models.ForeignKey(
        Stay, null=True, blank=True, on_delete=models.SET_NULL, related_name="service_requests"
    )
    service_part = models.ForeignKey(ServicePart, on_delete=models.PROTECT)
    detail = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.service_part} — {self.guest}"


class GuestComment(models.Model):
    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"

    SENTIMENT_CHOICES = (
        (POSITIVE, "Positive"),
        (NEGATIVE, "Negative"),
        (NEUTRAL, "Neutral"),
        ("", "Pending classification"),
    )

    guest = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="guest_comments",
    )
    stay = models.ForeignKey(
        Stay, null=True, blank=True, on_delete=models.SET_NULL, related_name="guest_comments"
    )
    body = models.TextField()
    ai_sentiment = models.CharField(
        max_length=16, blank=True, choices=SENTIMENT_CHOICES, default=""
    )
    ai_topics = models.JSONField(blank=True, default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        snippet = self.body[:60] + ("…" if len(self.body) > 60 else "")
        return snippet


class StaffDirectMessage(models.Model):
    """One-to-one staff messaging (manager, receptionist, housekeeper only — not guests)."""

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="staff_dm_sent",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="staff_dm_received",
    )
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [
            models.Index(fields=["recipient", "read_at"], name="hotel_sdm_recv_read_idx"),
            models.Index(
                fields=["sender", "recipient", "created_at"],
                name="hotel_sdm_pair_created_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sender_id} → {self.recipient_id} @ {self.created_at}"


class DailyAiBriefing(models.Model):
    """Caches the generated manager narrative for reproducible exports."""

    generated_at = models.DateTimeField(auto_now_add=True)
    payload_html = models.TextField(blank=True)
    payload_json = models.JSONField(blank=True, default=dict)
    summary_text = models.TextField(blank=True)

    class Meta:
        ordering = ("-generated_at",)

    def __str__(self):
        return f"Briefing {self.generated_at}"


class HotelGuestImage(models.Model):
    """Manager-uploaded or linked image for guest cards (room / category / experience) or fixed banners."""

    BANNER_GUEST_DASHBOARD_OVERVIEW = "guest_dashboard_overview"
    BANNER_GUEST_DASHBOARD_PROPERTY = "guest_dashboard_property"
    BANNER_GUEST_DASHBOARD_STAT_LEFT = "guest_dashboard_stat_left"
    BANNER_GUEST_DASHBOARD_STAT_RIGHT = "guest_dashboard_stat_right"
    BANNER_GUEST_RECOMMENDED_HERO = "guest_recommended_hero"
    BANNER_GUEST_STAYS = "guest_stays_banner"
    BANNER_GUEST_NOTIFICATIONS = "guest_notifications_banner"
    BANNER_GUEST_FEEDBACK_FORM = "guest_feedback_form_banner"
    BANNER_GUEST_FEEDBACK_RECENT = "guest_feedback_recent_banner"
    BANNER_GUEST_SERVICE_FORM = "guest_service_form_banner"
    BANNER_GUEST_SERVICE_HISTORY = "guest_service_history_banner"
    BANNER_GUEST_COMPLAINTS_FORM = "guest_complaints_form_banner"
    BANNER_GUEST_COMPLAINTS_LIST = "guest_complaints_list_banner"

    BANNER_CHOICES = (
        ("", "— Not a page banner —"),
        (BANNER_GUEST_DASHBOARD_OVERVIEW, "Dashboard — Overview strip"),
        (BANNER_GUEST_DASHBOARD_PROPERTY, "Dashboard — Property care strip"),
        (BANNER_GUEST_DASHBOARD_STAT_LEFT, "Dashboard — Stat card (itineraries)"),
        (BANNER_GUEST_DASHBOARD_STAT_RIGHT, "Dashboard — Stat card (notifications)"),
        (BANNER_GUEST_RECOMMENDED_HERO, "Recommended — Top hero strip"),
        (BANNER_GUEST_STAYS, "My stays — Page banner"),
        (BANNER_GUEST_NOTIFICATIONS, "Notifications — Inbox banner"),
        (BANNER_GUEST_FEEDBACK_FORM, "Feedback — Compose column"),
        (BANNER_GUEST_FEEDBACK_RECENT, "Feedback — Recent column"),
        (BANNER_GUEST_SERVICE_FORM, "Service — Request column"),
        (BANNER_GUEST_SERVICE_HISTORY, "Service — History column"),
        (BANNER_GUEST_COMPLAINTS_FORM, "Complaints — File column"),
        (BANNER_GUEST_COMPLAINTS_LIST, "Complaints — Submitted column"),
    )

    title = models.CharField(max_length=160)
    alt_text = models.CharField(max_length=200, blank=True)
    image = models.ImageField(upload_to="hotel/guest/%Y/%m/", blank=True, null=True)
    external_url = models.URLField(max_length=512, blank=True)
    room = models.OneToOneField(
        Room,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="manager_guest_card_image",
    )
    room_category = models.OneToOneField(
        RoomCategory,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="manager_guest_category_image",
    )
    recommended_item = models.OneToOneField(
        RecommendedItem,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="manager_guest_experience_image",
    )
    banner_key = models.CharField(max_length=80, blank=True, db_index=True, choices=BANNER_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at", "title")
        constraints = [
            models.UniqueConstraint(
                fields=("room",),
                condition=models.Q(room__isnull=False),
                name="hotel_guest_image_room_unique",
            ),
            models.UniqueConstraint(
                fields=("room_category",),
                condition=models.Q(room_category__isnull=False),
                name="hotel_guest_image_category_unique",
            ),
            models.UniqueConstraint(
                fields=("recommended_item",),
                condition=models.Q(recommended_item__isnull=False),
                name="hotel_guest_image_recommended_unique",
            ),
            models.UniqueConstraint(
                fields=("banner_key",),
                condition=~models.Q(banner_key=""),
                name="hotel_guest_image_banner_key_unique",
            ),
        ]

    def __str__(self):
        return self.title

    def resolve_url(self) -> str:
        ext = (self.external_url or "").strip()
        if ext:
            return ext
        if self.image:
            try:
                return self.image.url
            except ValueError:
                return ""
        return ""

    def placement_summary(self) -> str:
        if self.room_id:
            return f"Room {self.room.room_number}"
        if self.room_category_id:
            return f"Category: {self.room_category.name}"
        if self.recommended_item_id:
            return f"Experience: {self.recommended_item.title}"
        bk = (self.banner_key or "").strip()
        if bk:
            return dict(self.BANNER_CHOICES).get(bk, bk)
        return "Library (unassigned)"

    def clean(self):
        super().clean()
        n = sum(
            bool(x)
            for x in (
                self.room_id,
                self.room_category_id,
                self.recommended_item_id,
                (self.banner_key or "").strip(),
            )
        )
        if n > 1:
            raise ValidationError(
                "Link each image to only one of: a room, a room category, an experience, or a banner slot."
            )

    def save(self, *args, **kwargs):
        if not (self.banner_key or "").strip():
            self.banner_key = ""
        super().save(*args, **kwargs)


class HousekeepingSection(models.Model):
    """Logical zone (wing, public areas, laundry) used when assigning daily roster."""

    name = models.CharField(max_length=120)
    sort_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("sort_order", "name")

    def __str__(self) -> str:
        return self.name


class HousekeepingDailyAssignment(models.Model):
    """Manager assigns one housekeeper per section per calendar day."""

    work_date = models.DateField(db_index=True)
    section = models.ForeignKey(
        HousekeepingSection,
        on_delete=models.CASCADE,
        related_name="assignments",
    )
    housekeeper = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="housekeeping_assignments",
        limit_choices_to={"role": "housekeeper"},
    )
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ("work_date", "section__sort_order", "section_id")
        constraints = [
            models.UniqueConstraint(
                fields=("work_date", "section"),
                name="uniq_housekeeping_day_section",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.work_date} · {self.section} → {self.housekeeper}"


class HousekeepingRoomBoardEntry(models.Model):
    """Housekeeper field board: per-room status visible on the room board tab."""

    STATUS_CLEANING = "cleaning"
    STATUS_MAINTENANCE = "maintenance"
    STATUS_ISSUE = "issue_reported"
    STATUS_READY = "ready"

    STATUS_CHOICES = (
        (STATUS_CLEANING, "Cleaning in progress"),
        (STATUS_MAINTENANCE, "Under maintenance"),
        (STATUS_ISSUE, "Issue reported"),
        (STATUS_READY, "Ready for booking / use"),
    )

    room = models.OneToOneField(
        Room,
        on_delete=models.CASCADE,
        related_name="housekeeping_board_entry",
    )
    status = models.CharField(
        max_length=24,
        choices=STATUS_CHOICES,
        default=STATUS_READY,
    )
    issue_detail = models.CharField(
        max_length=500,
        blank=True,
        help_text="Optional note when status is issue reported.",
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="housekeeping_board_updates",
    )

    class Meta:
        ordering = ("room__sort_order", "room__room_number")

    def __str__(self) -> str:
        return f"{self.room.room_number} · {self.get_status_display()}"


class DiningIntelligenceBriefing(models.Model):
    """Caches F&B / dining AI synthesis for the monthly dining reviews console."""

    generated_at = models.DateTimeField(auto_now_add=True)
    payload_html = models.TextField(blank=True)
    payload_json = models.JSONField(blank=True, default=dict)
    summary_text = models.TextField(blank=True)

    class Meta:
        ordering = ("-generated_at",)

    def __str__(self) -> str:
        return f"Dining intelligence {self.generated_at}"
