from django.urls import path

from . import views

app_name = "hotel"

urlpatterns = [
    path("guest/dashboard/", views.guest_dashboard, name="guest_dashboard"),
    path("guest/stays/", views.guest_stays, name="guest_stays"),
    path("guest/recommended/", views.guest_recommended, name="guest_recommended"),
    path("guest/notifications/", views.guest_notifications, name="guest_notifications"),
    path("guest/complaints/", views.guest_complaints, name="guest_complaints"),
    path("guest/service/", views.guest_service_request, name="guest_service"),
    path("guest/orders/", views.guest_orders, name="guest_orders"),
    path("guest/feedback/", views.guest_feedback, name="guest_feedback"),
    path("manager/dashboard/", views.manager_dashboard, name="manager_dashboard"),
    path("manager/room-rates/", views.manager_room_rates, name="manager_room_rates"),
    path(
        "manager/housekeeping-schedule/",
        views.manager_housekeeping_schedule,
        name="manager_housekeeping_schedule",
    ),
    path(
        "manager/room-management/",
        views.manager_room_management,
        name="manager_room_management",
    ),
    path("manager/guest-images/", views.manager_guest_images, name="manager_guest_images"),
    path("manager/guest-images/new/", views.manager_guest_image_create, name="manager_guest_image_create"),
    path(
        "manager/guest-images/<int:pk>/edit/",
        views.manager_guest_image_edit,
        name="manager_guest_image_edit",
    ),
    path(
        "manager/guest-images/<int:pk>/delete/",
        views.manager_guest_image_delete,
        name="manager_guest_image_delete",
    ),
    path("manager/fnb-snapshot/", views.manager_fnb_snapshot, name="manager_fnb_snapshot"),
    path(
        "manager/guest-reflections/",
        views.manager_guest_reflections,
        name="manager_guest_reflections",
    ),
    path("manager/inventory/", views.manager_inventory, name="manager_inventory"),
    path("manager/reports/export/pdf/", views.manager_reports_pdf, name="manager_reports_pdf"),
    path("manager/reports/export/xlsx/", views.manager_reports_excel, name="manager_reports_excel"),
    path("manager/food-reviews/", views.manager_food_review, name="manager_food_review"),
    path(
        "manager/food-reviews/dining-intelligence.pdf",
        views.manager_dining_intelligence_pdf,
        name="manager_dining_intelligence_pdf",
    ),
    path("manager/feedback/", views.manager_feedback_audit, name="manager_feedback_audit"),
    path(
        "manager/export/guest-comments/",
        views.manager_export_guest_comments_xlsx,
        name="manager_export_guest_comments_xlsx",
    ),
    path(
        "manager/export/complaints/",
        views.manager_export_complaints_xlsx,
        name="manager_export_complaints_xlsx",
    ),
    path(
        "manager/export/service-requests/",
        views.manager_export_service_requests_xlsx,
        name="manager_export_service_requests_xlsx",
    ),
    path(
        "manager/export/booking-payments/",
        views.manager_export_booking_payments_xlsx,
        name="manager_export_booking_payments_xlsx",
    ),
    path(
        "manager/export/consumables/",
        views.manager_export_consumables_xlsx,
        name="manager_export_consumables_xlsx",
    ),
    path(
        "manager/export/equipment/",
        views.manager_export_equipment_xlsx,
        name="manager_export_equipment_xlsx",
    ),
    path(
        "manager/export/fnb-consumables/",
        views.manager_export_fnb_xlsx,
        name="manager_export_fnb_xlsx",
    ),
    path(
        "manager/export/food-reviews/",
        views.manager_export_food_reviews_xlsx,
        name="manager_export_food_reviews_xlsx",
    ),
    path(
        "staff/reception/book-for-guest/",
        views.receptionist_desk_book_room,
        name="receptionist_desk_book_room",
    ),
    path(
        "staff/reception/bookings/",
        views.receptionist_bookings,
        name="receptionist_bookings",
    ),
    path(
        "staff/reception/orders/",
        views.receptionist_orders,
        name="receptionist_orders",
    ),
    path(
        "staff/reception/billing/",
        views.receptionist_billing,
        name="receptionist_billing",
    ),
    path(
        "staff/reception/complaints/",
        views.receptionist_open_complaints,
        name="receptionist_complaints",
    ),
    path(
        "staff/reception/open-complaints/",
        views.receptionist_legacy_open_complaints,
        name="receptionist_open_complaints",
    ),
    path(
        "staff/reception/housekeeping/",
        views.receptionist_housekeeping_coordination,
        name="receptionist_housekeeping",
    ),
    path(
        "staff/reception/guest-records/",
        views.receptionist_guest_records,
        name="receptionist_guest_records",
    ),
    path(
        "staff/reception/add-guest/",
        views.receptionist_add_guest,
        name="receptionist_add_guest",
    ),
    path(
        "staff/reception/export/stays/",
        views.receptionist_export_stays_xlsx,
        name="receptionist_export_stays_xlsx",
    ),
    path(
        "staff/reception/export/concierge/",
        views.receptionist_export_concierge_xlsx,
        name="receptionist_export_concierge_xlsx",
    ),
    path(
        "staff/reception/export/complaints/",
        views.receptionist_export_complaints_xlsx,
        name="receptionist_export_complaints_xlsx",
    ),
    path(
        "staff/reception/export/housekeeping/",
        views.receptionist_export_housekeeping_xlsx,
        name="receptionist_export_housekeeping_xlsx",
    ),
    path(
        "staff/reception/export/guests/",
        views.receptionist_export_guests_xlsx,
        name="receptionist_export_guests_xlsx",
    ),
    path(
        "staff/reception/export/experience/",
        views.receptionist_export_experience_xlsx,
        name="receptionist_export_experience_xlsx",
    ),
    path(
        "staff/reception/export/booking-payments/",
        views.receptionist_export_booking_payments_xlsx,
        name="receptionist_export_booking_payments_xlsx",
    ),
    path(
        "staff/reception/",
        views.receptionist_dashboard,
        name="receptionist_dashboard",
    ),
    path("staff/messages/", views.staff_messages, name="staff_messages"),
    path("staff/housekeeping/", views.housekeeper_dashboard, name="housekeeper_dashboard"),
    path("staff/housekeeping/board/", views.housekeeper_board, name="housekeeper_board"),
    path("api/inventory/low-stock/", views.low_stock_pulse, name="low_stock_pulse"),
    path("api/notify-pulse/", views.notify_pulse, name="notify_pulse"),
]
