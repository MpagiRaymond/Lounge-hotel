from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0003_consumable_category_refactor"),
    ]

    operations = [
        migrations.AddField(
            model_name="consumable",
            name="card_image_url",
            field=models.URLField(blank=True, max_length=512),
        ),
    ]
