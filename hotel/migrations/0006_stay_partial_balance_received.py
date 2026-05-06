# Generated migration

from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0005_experience_reservation"),
    ]

    operations = [
        migrations.AddField(
            model_name="stay",
            name="partial_balance_received",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("0"),
                help_text="Simulated partial room payments taken at reception before final settlement.",
                max_digits=10,
            ),
        ),
    ]
