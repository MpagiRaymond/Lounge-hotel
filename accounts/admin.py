from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import LoginLog, User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "role", "is_staff")
    list_filter = ("role", "is_staff", "is_superuser")
    ordering = ("username",)
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("LOUNGE HOTEL profile", {"fields": ("role", "phone")}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("Role", {"fields": ("role", "phone")}),
    )


@admin.register(LoginLog)
class LoginLogAdmin(admin.ModelAdmin):
    list_display = ("user", "login_timestamp", "ip_address")
    readonly_fields = ("user", "login_timestamp", "ip_address", "browser_agent")
    list_filter = ("login_timestamp",)
