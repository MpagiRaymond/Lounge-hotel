from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user; reception-created guests get a fixed initial password until they change it."""

    ROLE_GUEST = "guest"
    ROLE_MANAGER = "manager"
    ROLE_RECEPTIONIST = "receptionist"
    ROLE_HOUSEKEEPER = "housekeeper"

    ROLE_CHOICES = (
        (ROLE_GUEST, "Guest"),
        (ROLE_MANAGER, "Manager"),
        (ROLE_RECEPTIONIST, "Receptionist"),
        (ROLE_HOUSEKEEPER, "Housekeeper"),
    )

    #: Default sign-in password for accounts created by reception (digits 1–9); must change on first use.
    RECEPTION_DESK_INITIAL_PASSWORD = "123456789"

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_GUEST)
    phone = models.CharField(max_length=32, blank=True)
    password_change_required = models.BooleanField(
        default=False,
        help_text="If True (guest only), block portal use until password is changed.",
    )

    def __str__(self):
        return self.get_full_name() or self.username


class LoginLog(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="login_logs"
    )
    login_timestamp = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    browser_agent = models.CharField(max_length=512, blank=True)

    class Meta:
        ordering = ("-login_timestamp",)

    def __str__(self):
        return f"{self.user} @ {self.login_timestamp}"
