from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django import forms
from django.forms.models import modelformset_factory
from django.utils import timezone

from accounts.models import User
from inventory.models import (
    Consumable,
    ConsumableCategory,
    Equipment,
    FoodReview,
    GuestConsumableOrder,
    MealSchedule,
)

from .models import (
    BookingPayment,
    Complaint,
    GuestComment,
    HotelGuestImage,
    RecommendedItem,
    Room,
    RoomCategory,
    ServiceRequest,
    StaffDirectMessage,
    Stay,
)

TW_SELECT = (
    "w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm "
    "text-slate-100 focus:border-lounge-gold focus:outline-none focus:ring-1 focus:ring-lounge-gold"
)
TW_INPUT = (
    "w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm "
    "text-slate-100 focus:border-lounge-gold focus:outline-none focus:ring-1 focus:ring-lounge-gold"
)
TW_TEXTAREA = (
    "w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm "
    "text-slate-100 focus:border-lounge-gold focus:outline-none focus:ring-1 focus:ring-lounge-gold"
)


class RoomBookingForm(forms.Form):
    """Validates hotel stay window + room overlap (used before payment creates the reservation)."""

    room = forms.ModelChoiceField(
        queryset=Room.objects.none(),
        widget=forms.HiddenInput(),
    )
    check_in = forms.DateField(widget=forms.DateInput(attrs={"class": TW_INPUT, "type": "date"}))
    check_out = forms.DateField(widget=forms.DateInput(attrs={"class": TW_INPUT, "type": "date"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["room"].queryset = Room.objects.filter(active=True).order_by(
            "sort_order",
            "room_number",
        )

    def clean(self):
        cleaned = super().clean()
        room = cleaned.get("room")
        ci = cleaned.get("check_in")
        co = cleaned.get("check_out")

        if ci and co:
            if co <= ci:
                raise forms.ValidationError("Check-out must be after check-in.")
            if (co - ci) < timedelta(days=1):
                raise forms.ValidationError("Minimum stay is one night.")
            today = timezone.localdate()
            if ci < today:
                raise forms.ValidationError("Check-in cannot be before today.")

            if room:
                conflict = (
                    Stay.objects.filter(
                        room=room,
                        check_in__lt=co,
                        check_out__gt=ci,
                    )
                    .exclude(status=Stay.STATUS_CHECKED_OUT)
                    .exists()
                )
                if conflict:
                    raise forms.ValidationError(
                        "That room is not available for those dates."
                        " Pick another room or adjust your stay window."
                    )

        return cleaned


class ManagerRoomCategoryBulkPriceForm(forms.Form):
    """Set the same nightly rate for every room in one category."""

    category = forms.ModelChoiceField(
        queryset=RoomCategory.objects.none(),
        widget=forms.Select(attrs={"class": TW_SELECT}),
    )
    price_per_night = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        widget=forms.NumberInput(
            attrs={"class": TW_INPUT, "step": "1000", "min": "1"},
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = RoomCategory.objects.all().order_by(
            "sort_order",
            "name",
        )


class ManagerRoomRateRowForm(forms.ModelForm):
    class Meta:
        model = Room
        fields = ("price_per_night", "category", "card_image_url")
        widgets = {
            "price_per_night": forms.NumberInput(
                attrs={"class": TW_INPUT, "step": "1000", "min": "1"},
            ),
            "category": forms.Select(attrs={"class": TW_SELECT}),
            "card_image_url": forms.URLInput(
                attrs={
                    "class": TW_INPUT,
                    "placeholder": "https://… (optional guest card photo)",
                },
            ),
        }


ManagerRoomRateFormSet = modelformset_factory(
    Room,
    form=ManagerRoomRateRowForm,
    extra=0,
    can_delete=False,
)


class ManagerHotelGuestImageForm(forms.ModelForm):
    """Create or edit a guest-facing image (upload or URL) attached to one placement target."""

    class Meta:
        model = HotelGuestImage
        fields = (
            "title",
            "alt_text",
            "external_url",
            "image",
            "room",
            "room_category",
            "recommended_item",
            "banner_key",
        )
        widgets = {
            "title": forms.TextInput(attrs={"class": TW_INPUT}),
            "alt_text": forms.TextInput(attrs={"class": TW_INPUT}),
            "external_url": forms.URLInput(
                attrs={
                    "class": TW_INPUT,
                    "placeholder": "https://… (optional if you upload a file)",
                },
            ),
            "image": forms.ClearableFileInput(attrs={"class": TW_INPUT}),
            "room": forms.Select(attrs={"class": TW_SELECT}),
            "room_category": forms.Select(attrs={"class": TW_SELECT}),
            "recommended_item": forms.Select(attrs={"class": TW_SELECT}),
            "banner_key": forms.Select(attrs={"class": TW_SELECT}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["room"].queryset = Room.objects.select_related("category").order_by(
            "sort_order",
            "room_number",
        )
        self.fields["room"].required = False
        self.fields["room"].empty_label = "— None —"
        self.fields["room_category"].queryset = RoomCategory.objects.all().order_by(
            "sort_order",
            "name",
        )
        self.fields["room_category"].required = False
        self.fields["room_category"].empty_label = "— None —"
        self.fields["recommended_item"].queryset = RecommendedItem.objects.filter(
            active=True,
        ).order_by("sort_order", "title")
        self.fields["recommended_item"].required = False
        self.fields["recommended_item"].empty_label = "— None —"
        self.fields["banner_key"].required = False

    def clean(self):
        cleaned = super().clean()
        n = sum(
            bool(x)
            for x in (
                cleaned.get("room"),
                cleaned.get("room_category"),
                cleaned.get("recommended_item"),
                (cleaned.get("banner_key") or "").strip(),
            )
        )
        if n > 1:
            raise forms.ValidationError(
                "Only one placement is allowed—clear the fields you do not need."
            )
        ext = (cleaned.get("external_url") or "").strip()
        uploaded = bool(self.files.get("image"))
        has_existing_file = bool(self.instance.pk and self.instance.image)
        if not ext and not uploaded and not has_existing_file:
            raise forms.ValidationError("Upload an image file or enter an external image URL.")
        return cleaned


class StaffMessageComposeForm(forms.ModelForm):
    """Send a direct message to one other staff member (not guests)."""

    class Meta:
        model = StaffDirectMessage
        fields = ("recipient", "body")
        widgets = {
            "body": forms.Textarea(
                attrs={
                    "rows": 4,
                    "class": TW_TEXTAREA,
                    "placeholder": "Write your message…",
                }
            ),
        }

    def __init__(self, *args, sender=None, **kwargs):
        self.sender = sender
        super().__init__(*args, **kwargs)
        self.fields["recipient"].label = "To"
        self.fields["body"].label = "Message"
        if sender is not None:
            self.fields["recipient"].queryset = User.objects.filter(
                role__in=(
                    User.ROLE_MANAGER,
                    User.ROLE_RECEPTIONIST,
                    User.ROLE_HOUSEKEEPER,
                )
            ).exclude(pk=sender.pk).order_by("username")
        self.fields["recipient"].widget.attrs.setdefault("class", TW_SELECT)

    def clean_recipient(self):
        r = self.cleaned_data["recipient"]
        if r.role == User.ROLE_GUEST:
            raise forms.ValidationError("Staff messages cannot be sent to guests.")
        if self.sender is not None and r.pk == self.sender.pk:
            raise forms.ValidationError("Choose another team member.")
        return r

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.sender = self.sender
        if commit:
            obj.save()
        return obj


class ReceptionDeskBookingForm(forms.Form):
    """Reception creates a stay for a guest with optional desk payment (none / partial / full)."""

    PAY_NONE = "none"
    PAY_PARTIAL = "partial"
    PAY_FULL = "full"
    PAYMENT_OPTION_CHOICES = (
        (PAY_NONE, "Bill later — no payment now"),
        (PAY_PARTIAL, "Take a partial payment now"),
        (PAY_FULL, "Pay in full now (simulated ledger)"),
    )

    guest = forms.ModelChoiceField(
        queryset=User.objects.none(),
        widget=forms.Select(attrs={"class": TW_SELECT}),
        label="Guest account",
    )
    room = forms.ModelChoiceField(
        queryset=Room.objects.none(),
        widget=forms.Select(attrs={"class": TW_SELECT, "id": "desk-book-room"}),
        label="Room",
    )
    check_in = forms.DateField(
        widget=forms.DateInput(attrs={"class": TW_INPUT, "type": "date", "id": "desk-book-check-in"}),
        label="Check-in",
    )
    check_out = forms.DateField(
        widget=forms.DateInput(attrs={"class": TW_INPUT, "type": "date", "id": "desk-book-check-out"}),
        label="Check-out",
    )
    payment_option = forms.ChoiceField(
        choices=PAYMENT_OPTION_CHOICES,
        initial=PAY_NONE,
        widget=forms.RadioSelect(attrs={"class": "text-lounge-gold"}),
        label="Payment at desk",
    )
    initial_payment = forms.DecimalField(
        required=False,
        min_value=Decimal("0.01"),
        max_digits=10,
        decimal_places=2,
        widget=forms.TextInput(
            attrs={
                "class": TW_INPUT,
                "inputmode": "decimal",
                "placeholder": "Amount (required if partial)",
                "id": "desk-book-initial-payment",
            }
        ),
        label="Partial amount",
    )
    payment_method = forms.ChoiceField(
        choices=BookingPayment.METHOD_CHOICES,
        initial=BookingPayment.METHOD_CARD,
        widget=forms.Select(attrs={"class": TW_SELECT}),
        label="Payment method (if collecting now)",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["guest"].queryset = User.objects.filter(role=User.ROLE_GUEST).order_by(
            "username",
        )
        self.fields["room"].queryset = Room.objects.filter(active=True).order_by(
            "sort_order",
            "room_number",
        )
        self.fields["room"].empty_label = None

    def clean(self):
        cleaned = super().clean()
        room = cleaned.get("room")
        ci = cleaned.get("check_in")
        co = cleaned.get("check_out")
        opt = cleaned.get("payment_option")
        raw_partial = cleaned.get("initial_payment")

        if ci and co:
            if co <= ci:
                raise forms.ValidationError("Check-out must be after check-in.")
            if (co - ci) < timedelta(days=1):
                raise forms.ValidationError("Minimum stay is one night.")
            today = timezone.localdate()
            if ci < today:
                raise forms.ValidationError("Check-in cannot be before today.")

            if room:
                conflict = (
                    Stay.objects.filter(
                        room=room,
                        check_in__lt=co,
                        check_out__gt=ci,
                    )
                    .exclude(status=Stay.STATUS_CHECKED_OUT)
                    .exists()
                )
                if conflict:
                    raise forms.ValidationError(
                        "That room is not available for those dates. "
                        "Pick another room or adjust the stay window."
                    )

        nights = 0
        if room and ci and co and co > ci:
            nights = max(0, (co - ci).days)
        line_total: Decimal | None = None
        if room and nights > 0:
            line_total = (Decimal(room.price_per_night) * Decimal(nights)).quantize(
                Decimal("0.01")
            )

        if opt == self.PAY_PARTIAL:
            if raw_partial is None:
                raise forms.ValidationError(
                    {"initial_payment": "Enter the partial amount collected at the desk."}
                )
            try:
                amt = Decimal(str(raw_partial)).quantize(Decimal("0.01"))
            except (InvalidOperation, TypeError, ValueError):
                raise forms.ValidationError(
                    {"initial_payment": "Enter a valid amount."}
                ) from None
            if amt <= 0:
                raise forms.ValidationError(
                    {"initial_payment": "Partial amount must be greater than zero."}
                )
            if line_total is not None and amt > line_total:
                raise forms.ValidationError(
                    {
                        "initial_payment": (
                            f"Partial cannot exceed the room folio (USh {line_total}) "
                            f"for {nights} night(s)."
                        )
                    }
                )
            cleaned["initial_payment"] = amt
        elif opt in (self.PAY_NONE, self.PAY_FULL):
            cleaned["initial_payment"] = None

        if opt == self.PAY_FULL and line_total is not None and line_total <= 0:
            raise forms.ValidationError("Cannot take full payment — folio total is zero.")

        cleaned["_line_total"] = line_total
        cleaned["_nights"] = nights
        return cleaned


class ExperienceReservationForm(forms.Form):
    item = forms.ModelChoiceField(
        queryset=RecommendedItem.objects.none(),
        widget=forms.HiddenInput(),
    )
    preferred_date = forms.DateField(
        widget=forms.DateInput(attrs={"class": TW_INPUT, "type": "date"})
    )
    party_size = forms.IntegerField(
        min_value=1,
        max_value=14,
        initial=2,
        widget=forms.NumberInput(
            attrs={"class": TW_INPUT, "min": 1, "max": 14}
        ),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Dietary needs, accessibility, timing…", "class": TW_TEXTAREA}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["item"].queryset = RecommendedItem.objects.filter(active=True).order_by(
            "sort_order", "title"
        )

    def clean_preferred_date(self):
        d = self.cleaned_data["preferred_date"]
        today = timezone.localdate()
        if d < today:
            raise forms.ValidationError("Preferred date cannot be in the past.")
        return d


class ServiceRequestForm(forms.ModelForm):
    class Meta:
        model = ServiceRequest
        fields = ("stay", "service_part", "detail")
        widgets = {
            "stay": forms.Select(attrs={"class": TW_SELECT}),
            "service_part": forms.Select(attrs={"class": TW_SELECT}),
            "detail": forms.Textarea(attrs={"rows": 3, "class": TW_TEXTAREA}),
        }


class ComplaintForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ("related_stay", "subject", "details")
        widgets = {
            "related_stay": forms.Select(attrs={"class": TW_SELECT}),
            "subject": forms.TextInput(attrs={"class": TW_INPUT}),
            "details": forms.Textarea(attrs={"rows": 4, "class": TW_TEXTAREA}),
        }


class GuestCommentForm(forms.ModelForm):
    class Meta:
        model = GuestComment
        fields = ("stay", "body")
        widgets = {
            "stay": forms.Select(attrs={"class": TW_SELECT}),
            "body": forms.Textarea(attrs={"rows": 5, "class": TW_TEXTAREA}),
        }


class GuestReceptionUpdateForm(forms.ModelForm):
    """Front-desk edits to guest contact profile (receptionist only in views)."""

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone")
        widgets = {
            "first_name": forms.TextInput(attrs={"class": TW_INPUT}),
            "last_name": forms.TextInput(attrs={"class": TW_INPUT}),
            "email": forms.EmailInput(attrs={"class": TW_INPUT}),
            "phone": forms.TextInput(attrs={"class": TW_INPUT}),
        }


class FoodReviewManagerForm(forms.ModelForm):
    class Meta:
        model = FoodReview
        fields = ("year", "month", "summary", "average_score")
        widgets = {
            "summary": forms.Textarea(attrs={"rows": 4, "class": TW_TEXTAREA}),
            "average_score": forms.NumberInput(attrs={"class": TW_INPUT}),
            "year": forms.NumberInput(attrs={"class": TW_INPUT}),
            "month": forms.Select(attrs={"class": TW_SELECT}),
        }


class ManagerConsumableForm(forms.ModelForm):
    class Meta:
        model = Consumable
        fields = ("name", "category", "quantity_on_hand", "low_stock_threshold", "unit_label", "unit_price")
        widgets = {
            "name": forms.TextInput(attrs={"class": TW_INPUT}),
            "category": forms.Select(attrs={"class": TW_SELECT}),
            "quantity_on_hand": forms.NumberInput(attrs={"class": TW_INPUT, "min": 0}),
            "low_stock_threshold": forms.NumberInput(
                attrs={"class": TW_INPUT, "min": 0, "title": "Alert when quantity is at or below this level"}
            ),
            "unit_label": forms.TextInput(attrs={"class": TW_INPUT, "placeholder": "e.g. rolls, bottles"}),
            "unit_price": forms.NumberInput(
                attrs={"class": TW_INPUT, "min": 0, "step": "0.01", "placeholder": "0.00"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = ConsumableCategory.objects.order_by("sort_order", "name")


class ManagerEquipmentForm(forms.ModelForm):
    class Meta:
        model = Equipment
        fields = ("name", "asset_tag", "category", "location", "status", "notes")
        widgets = {
            "name": forms.TextInput(attrs={"class": TW_INPUT}),
            "asset_tag": forms.TextInput(attrs={"class": TW_INPUT}),
            "category": forms.TextInput(attrs={"class": TW_INPUT, "placeholder": "e.g. HVAC, laundry"}),
            "location": forms.TextInput(attrs={"class": TW_INPUT}),
            "status": forms.Select(attrs={"class": TW_SELECT}),
            "notes": forms.Textarea(attrs={"rows": 2, "class": TW_TEXTAREA}),
        }


ConsumableInventoryFormSet = modelformset_factory(
    Consumable,
    form=ManagerConsumableForm,
    extra=1,
    can_delete=True,
)

EquipmentInventoryFormSet = modelformset_factory(
    Equipment,
    form=ManagerEquipmentForm,
    extra=1,
    can_delete=True,
)


class MealScheduleForm(forms.ModelForm):
    class Meta:
        model = MealSchedule
        fields = ("day_of_week", "meal_type", "start_time", "end_time", "active")
        widgets = {
            "day_of_week": forms.Select(attrs={"class": TW_SELECT}),
            "meal_type": forms.Select(attrs={"class": TW_SELECT}),
            "start_time": forms.TimeInput(attrs={"class": TW_INPUT, "type": "time"}),
            "end_time": forms.TimeInput(attrs={"class": TW_INPUT, "type": "time"}),
            "active": forms.CheckboxInput(attrs={"class": "h-4 w-4 rounded border-slate-600 bg-slate-900"}),
        }

    def clean(self):
        cleaned = super().clean()
        st = cleaned.get("start_time")
        et = cleaned.get("end_time")
        if st and et and et <= st:
            self.add_error("end_time", "End time must be after start time.")
        return cleaned

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Manager requested schedule control only for breakfast, lunch, and dinner.
        self.fields["meal_type"].choices = [
            (MealSchedule.MEAL_BREAKFAST, "Breakfast"),
            (MealSchedule.MEAL_LUNCH, "Lunch"),
            (MealSchedule.MEAL_DINNER, "Dinner"),
        ]


MealScheduleFormSet = modelformset_factory(
    MealSchedule,
    form=MealScheduleForm,
    extra=1,
    can_delete=True,
)


class GuestConsumableOrderForm(forms.ModelForm):
    class Meta:
        model = GuestConsumableOrder
        fields = ("item", "quantity", "notes")
        widgets = {
            "item": forms.Select(attrs={"class": TW_SELECT}),
            "quantity": forms.NumberInput(attrs={"class": TW_INPUT, "min": 1}),
            "notes": forms.Textarea(attrs={"class": TW_TEXTAREA, "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["item"].queryset = Consumable.objects.filter(
            quantity_on_hand__gt=0,
        ).select_related("category").order_by("category__sort_order", "category__name", "name")
