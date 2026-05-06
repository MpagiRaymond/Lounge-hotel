import django.db.models.deletion
from django.db import migrations, models


def forwards(apps, schema_editor):
    Consumable = apps.get_model("inventory", "Consumable")
    ConsumableCategory = apps.get_model("inventory", "ConsumableCategory")

    value_to_name = {
        "toilet_paper": "Toilet paper",
        "cleaning": "Cleaning products",
        "food": "Food",
        "beverage": "Beverages",
        "other": "Other consumables",
    }
    for row in Consumable.objects.all():
        raw = (row.category or "").strip()
        category_name = value_to_name.get(raw, raw.title() if raw else "Uncategorized")
        cat_obj, _ = ConsumableCategory.objects.get_or_create(name=category_name)
        row.category_fk_id = cat_obj.pk
        row.save(update_fields=["category_fk"])


def backwards(apps, schema_editor):
    Consumable = apps.get_model("inventory", "Consumable")
    for row in Consumable.objects.select_related("category"):
        name = (row.category.name if row.category_id else "").strip().lower()
        if name == "toilet paper":
            row.category = "toilet_paper"
        elif name == "cleaning products":
            row.category = "cleaning"
        elif name == "food":
            row.category = "food"
        elif name == "beverages":
            row.category = "beverage"
        elif name == "other consumables":
            row.category = "other"
        else:
            row.category = "other"
        row.save(update_fields=["category"])


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0002_consumable_unit_price_mealschedule_guestorder"),
    ]

    operations = [
        migrations.CreateModel(
            name="ConsumableCategory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80, unique=True)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("active", models.BooleanField(default=True)),
            ],
            options={"ordering": ("sort_order", "name")},
        ),
        migrations.AddField(
            model_name="consumable",
            name="category_fk",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="items",
                to="inventory.consumablecategory",
            ),
        ),
        migrations.RunPython(forwards, backwards),
        migrations.RemoveField(model_name="consumable", name="category"),
        migrations.RenameField(
            model_name="consumable",
            old_name="category_fk",
            new_name="category",
        ),
        migrations.AlterField(
            model_name="consumable",
            name="category",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="items",
                to="inventory.consumablecategory",
            ),
        ),
    ]
