from django import forms
from django.contrib import admin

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
    RoomCategory,
    ServicePart,
    ServiceRequest,
    Stay,
)


class RoomCategoryForm(forms.ModelForm):
    apply_nightly_rate_to_all_rooms = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        help_text=(
            "Optional: on save, set every room in this category to this nightly rate "
            "(leave blank to only edit the rows below)."
        ),
    )

    class Meta:
        model = RoomCategory
        fields = ("name", "slug", "sort_order")


class RoomInline(admin.TabularInline):
    model = Room
    fields = ("room_number", "title", "price_per_night", "max_guests", "active")
    extra = 0
    show_change_link = True
    ordering = ("sort_order", "room_number")


@admin.register(HotelGuestImage)
class HotelGuestImageAdmin(admin.ModelAdmin):
    list_display = ("title", "placement_summary_display", "updated_at")
    list_filter = ("banner_key",)
    search_fields = ("title", "external_url")
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="Placement")
    def placement_summary_display(self, obj):
        return obj.placement_summary()


@admin.register(RoomCategory)
class RoomCategoryAdmin(admin.ModelAdmin):
    form = RoomCategoryForm
    list_display = ("name", "slug", "sort_order", "room_count_display")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [RoomInline]

    @admin.display(description="Rooms")
    def room_count_display(self, obj):
        return obj.rooms.count()

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        val = form.cleaned_data.get("apply_nightly_rate_to_all_rooms")
        if val is not None:
            Room.objects.filter(category=obj).update(price_per_night=val)


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = (
        "room_number",
        "title",
        "category",
        "price_per_night",
        "max_guests",
        "active",
        "sort_order",
    )
    list_filter = ("active", "category")
    list_editable = ("price_per_night",)
    list_per_page = 50
    search_fields = ("room_number", "title")
    autocomplete_fields = ("category",)


@admin.register(Stay)
class StayAdmin(admin.ModelAdmin):
    list_display = ("guest", "room", "room_number", "check_in", "check_out", "status")


@admin.register(BookingPayment)
class BookingPaymentAdmin(admin.ModelAdmin):
    list_display = ("stay", "amount", "method", "status", "paid_at", "created_at")
    list_filter = ("status", "method")


@admin.register(RecommendedItem)
class RecommendedAdmin(admin.ModelAdmin):
    list_display = ("title", "section", "tag", "active", "sort_order", "has_card_image")

    @admin.display(description="Custom card image", boolean=True)
    def has_card_image(self, obj):
        return bool((obj.card_image_url or "").strip())

    list_filter = ("section", "active")


@admin.register(ExperienceReservation)
class ExperienceReservationAdmin(admin.ModelAdmin):
    list_display = (
        "guest",
        "item",
        "preferred_date",
        "party_size",
        "deposit_amount",
        "transaction_ref",
        "created_at",
    )
    list_filter = ("method",)
    search_fields = ("transaction_ref", "guest__username", "item__title")
    readonly_fields = ("created_at",)


@admin.register(HotelNotification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("recipient", "headline", "read_flag", "created_at")


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = ("guest", "subject", "status", "created_at")


@admin.register(ServicePart)
class ServicePartAdmin(admin.ModelAdmin):
    list_display = ("label", "slug", "housekeeping_related", "maintenance_related")


@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = ("guest", "service_part", "status", "created_at")


@admin.register(GuestComment)
class GuestCommentAdmin(admin.ModelAdmin):
    list_display = ("guest", "snippet", "ai_sentiment", "created_at")

    @admin.display(description="Comment")
    def snippet(self, obj):
        body = obj.body or ""
        return body[:72] + ("…" if len(body) > 72 else "")


@admin.register(DailyAiBriefing)
class DailyAiBriefingAdmin(admin.ModelAdmin):
    list_display = ("generated_at", "summary_text")


@admin.register(HousekeepingSection)
class HousekeepingSectionAdmin(admin.ModelAdmin):
    list_display = ("name", "sort_order", "active")
    list_editable = ("sort_order", "active")
    ordering = ("sort_order", "name")
    search_fields = ("name",)


@admin.register(HousekeepingDailyAssignment)
class HousekeepingDailyAssignmentAdmin(admin.ModelAdmin):
    list_display = ("work_date", "section", "housekeeper", "updated_at")
    list_filter = ("work_date", "section")
    autocomplete_fields = ("section", "housekeeper")
    search_fields = ("housekeeper__username", "housekeeper__first_name", "housekeeper__last_name")


@admin.register(HousekeepingRoomBoardEntry)
class HousekeepingRoomBoardEntryAdmin(admin.ModelAdmin):
    list_display = ("room", "status", "updated_at", "updated_by")
    list_filter = ("status",)
    autocomplete_fields = ("room", "updated_by")
    search_fields = ("room__room_number", "issue_detail")


@admin.register(DiningIntelligenceBriefing)
class DiningIntelligenceBriefingAdmin(admin.ModelAdmin):
    list_display = ("generated_at", "summary_text")
