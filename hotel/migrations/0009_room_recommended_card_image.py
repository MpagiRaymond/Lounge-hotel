from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0008_roomcategory_room_category"),
    ]

    operations = [
        migrations.AddField(
            model_name="recommendeditem",
            name="card_image_url",
            field=models.URLField(
                blank=True,
                help_text="Hero photo on the guest Recommended card; leave blank for a rotated default.",
                max_length=512,
            ),
        ),
        migrations.AddField(
            model_name="room",
            name="card_image_url",
            field=models.URLField(
                blank=True,
                help_text="Photo for guest room cards; leave blank to use the category default.",
                max_length=512,
            ),
        ),
    ]
