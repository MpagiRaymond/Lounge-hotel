from django.contrib import admin

from .models import Consumable, ConsumableCategory, Equipment, FoodReview, GuestConsumableOrder, MealSchedule


@admin.register(Consumable)
class ConsumableAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "quantity_on_hand", "low_stock_threshold", "unit_price", "card_image_url")


@admin.register(ConsumableCategory)
class ConsumableCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "sort_order", "active")


@admin.register(Equipment)
class EquipmentAdmin(admin.ModelAdmin):
    list_display = ("name", "asset_tag", "status", "location")


@admin.register(FoodReview)
class FoodReviewAdmin(admin.ModelAdmin):
    list_display = ("year", "month", "average_score", "created_at")


@admin.register(MealSchedule)
class MealScheduleAdmin(admin.ModelAdmin):
    list_display = ("day_of_week", "meal_type", "start_time", "end_time", "active")
    list_filter = ("day_of_week", "meal_type", "active")


@admin.register(GuestConsumableOrder)
class GuestConsumableOrderAdmin(admin.ModelAdmin):
    list_display = ("guest", "item", "quantity", "total_price", "status", "created_at")
    list_filter = ("status", "item__category")
