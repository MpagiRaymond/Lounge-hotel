import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("hotel", "0011_housekeeping_schedule"),
    ]

    operations = [
        migrations.CreateModel(
            name="DiningIntelligenceBriefing",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("generated_at", models.DateTimeField(auto_now_add=True)),
                ("payload_html", models.TextField(blank=True)),
                ("payload_json", models.JSONField(blank=True, default=dict)),
                ("summary_text", models.TextField(blank=True)),
            ],
            options={
                "ordering": ("-generated_at",),
            },
        ),
        migrations.CreateModel(
            name="HousekeepingRoomBoardEntry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("cleaning", "Cleaning in progress"),
                            ("maintenance", "Under maintenance"),
                            ("issue_reported", "Issue reported"),
                            ("ready", "Ready for booking / use"),
                        ],
                        default="ready",
                        max_length=24,
                    ),
                ),
                (
                    "issue_detail",
                    models.CharField(
                        blank=True,
                        help_text="Optional note when status is issue reported.",
                        max_length=500,
                    ),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "room",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="housekeeping_board_entry",
                        to="hotel.room",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="housekeeping_board_updates",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("room__sort_order", "room__room_number"),
            },
        ),
    ]
