# Generated manually for room categories and FK on Room.

import django.db.models.deletion
from django.db import migrations, models


def seed_categories_and_room_fk(apps, schema_editor):
    RoomCategory = apps.get_model("hotel", "RoomCategory")
    Room = apps.get_model("hotel", "Room")

    rows = [
        {"slug": "deluxe", "name": "Deluxe", "sort_order": 1},
        {"slug": "family", "name": "Family", "sort_order": 2},
        {"slug": "suite", "name": "Suite", "sort_order": 3},
        {"slug": "studio", "name": "Studio & accessible", "sort_order": 4},
    ]
    slug_to_id = {}
    for row in rows:
        obj, _ = RoomCategory.objects.get_or_create(
            slug=row["slug"],
            defaults={"name": row["name"], "sort_order": row["sort_order"]},
        )
        slug_to_id[row["slug"]] = obj.pk

    by_room = {
        "201": "deluxe",
        "220": "deluxe",
        "312": "family",
        "505": "family",
        "415": "suite",
        "902": "suite",
        "075": "studio",
        "108": "studio",
    }
    default_id = slug_to_id["deluxe"]
    for room_number, cslug in by_room.items():
        Room.objects.filter(room_number=room_number).update(category_id=slug_to_id[cslug])
    Room.objects.filter(category__isnull=True).update(category_id=default_id)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0007_staffdirectmessage"),
    ]

    operations = [
        migrations.CreateModel(
            name="RoomCategory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80)),
                ("slug", models.SlugField(max_length=80, unique=True)),
                ("sort_order", models.PositiveIntegerField(default=0)),
            ],
            options={
                "ordering": ("sort_order", "name"),
            },
        ),
        migrations.AddField(
            model_name="room",
            name="category",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="rooms",
                to="hotel.roomcategory",
            ),
        ),
        migrations.RunPython(seed_categories_and_room_fk, noop_reverse),
        migrations.AlterField(
            model_name="room",
            name="category",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="rooms",
                to="hotel.roomcategory",
            ),
        ),
    ]
