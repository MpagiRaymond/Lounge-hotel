from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0004_consumable_card_image_url"),
    ]

    operations = [
        migrations.AddField(
            model_name="consumable",
            name="show_on_guest_menu",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="consumablecategory",
            name="show_on_guest_menu",
            field=models.BooleanField(default=True),
        ),
    ]
