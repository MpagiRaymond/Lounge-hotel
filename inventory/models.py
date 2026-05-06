import calendar
from decimal import Decimal

from django.conf import settings
from django.db import models


class ConsumableCategory(models.Model):
    name = models.CharField(max_length=80, unique=True)
    sort_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    show_on_guest_menu = models.BooleanField(default=True)

    class Meta:
        ordering = ("sort_order", "name")

    def __str__(self):
        return self.name


class Consumable(models.Model):
    CATEGORY_TOILET_PAPER = "toilet_paper"
    CATEGORY_CLEANING = "cleaning"
    CATEGORY_FOOD = "food"
    CATEGORY_BEVERAGE = "beverage"
    CATEGORY_OTHER = "other"

    name = models.CharField(max_length=160)
    category = models.ForeignKey(
        ConsumableCategory,
        on_delete=models.CASCADE,
        related_name="items",
    )
    quantity_on_hand = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=10)
    unit_label = models.CharField(max_length=32, default="units")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    card_image_url = models.URLField(max_length=512, blank=True)
    show_on_guest_menu = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("category", "name")

    @property
    def is_below_threshold(self) -> bool:
        return self.quantity_on_hand <= self.low_stock_threshold

    def __str__(self):
        return f"{self.name} ({self.category.name})"


class Equipment(models.Model):
    STATUS_OPERATIONAL = "operational"
    STATUS_MAINTENANCE = "maintenance"
    STATUS_RETIRED = "retired"

    STATUS_CHOICES = (
        (STATUS_OPERATIONAL, "Operational"),
        (STATUS_MAINTENANCE, "Maintenance"),
        (STATUS_RETIRED, "Retired"),
    )

    name = models.CharField(max_length=160)
    asset_tag = models.CharField(max_length=64, blank=True)
    category = models.CharField(max_length=80, blank=True)
    location = models.CharField(max_length=160, blank=True)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_OPERATIONAL
    )
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class FoodReview(models.Model):
    """Monthly guest/staff reflections on dining quality."""

    MONTH_CHOICES = [(f"{i:02d}", calendar.month_name[i]) for i in range(1, 13)]

    year = models.PositiveIntegerField()
    month = models.CharField(max_length=2, choices=MONTH_CHOICES)
    summary = models.TextField()
    average_score = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="food_reviews_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-year", "-month")
        unique_together = ("year", "month")

    def __str__(self):
        return f"Dining review {self.year}-{self.month}"


class MealSchedule(models.Model):
    DAY_CHOICES = (
        (0, "Monday"),
        (1, "Tuesday"),
        (2, "Wednesday"),
        (3, "Thursday"),
        (4, "Friday"),
        (5, "Saturday"),
        (6, "Sunday"),
    )
    MEAL_BREAKFAST = "breakfast"
    MEAL_LUNCH = "lunch"
    MEAL_DINNER = "dinner"
    MEAL_BREAK = "break"
    MEAL_CHOICES = (
        (MEAL_BREAKFAST, "Breakfast"),
        (MEAL_LUNCH, "Lunch"),
        (MEAL_DINNER, "Dinner"),
        (MEAL_BREAK, "Break"),
    )

    day_of_week = models.PositiveSmallIntegerField(choices=DAY_CHOICES)
    meal_type = models.CharField(max_length=16, choices=MEAL_CHOICES)
    start_time = models.TimeField()
    end_time = models.TimeField()
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("day_of_week", "start_time", "meal_type")
        unique_together = ("day_of_week", "meal_type")

    def __str__(self):
        return f"{self.get_day_of_week_display()} · {self.get_meal_type_display()}"


class GuestConsumableOrder(models.Model):
    STATUS_PENDING = "pending"
    STATUS_ACCEPTED = "accepted"
    STATUS_REJECTED = "rejected"

    STATUS_CHOICES = (
        (STATUS_PENDING, "Pending"),
        (STATUS_ACCEPTED, "Accepted"),
        (STATUS_REJECTED, "Rejected"),
    )

    guest = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="consumable_orders",
        limit_choices_to={"role": "guest"},
    )
    item = models.ForeignKey(
        Consumable,
        on_delete=models.PROTECT,
        related_name="guest_orders",
    )
    quantity = models.PositiveIntegerField(default=1)
    unit_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    total_price = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    notes = models.CharField(max_length=300, blank=True)
    receptionist_note = models.CharField(max_length=300, blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="accepted_consumable_orders",
        limit_choices_to={"role": "receptionist"},
    )
    accepted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"Order #{self.pk} · {self.guest} · {self.item.name}"
