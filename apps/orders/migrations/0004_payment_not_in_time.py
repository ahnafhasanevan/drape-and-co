from django.db import migrations, models


STATES = [
    ("pending", "Awaiting payment"),
    ("paid", "Paid"),
    ("failed", "Payment unsuccessful"),
    ("expired", "Not paid in time"),
    ("review", "Payment under review"),
]


def expired_to_failed(apps, schema_editor):
    # Before this state existed, "failed" was the only outcome that returned stock.
    apps.get_model("orders", "Order").objects.filter(payment_state="expired").update(payment_state="failed")
    apps.get_model("orders", "PaymentAttempt").objects.filter(state="expired").update(state="failed")


class Migration(migrations.Migration):
    dependencies = [("orders", "0003_packed_awaiting_courier")]

    operations = [
        migrations.AlterField(
            model_name="order", name="payment_state",
            field=models.CharField(choices=STATES, default="pending", max_length=12),
        ),
        migrations.AlterField(
            model_name="paymentattempt", name="state",
            field=models.CharField(choices=STATES, default="pending", max_length=12),
        ),
        migrations.RunPython(migrations.RunPython.noop, expired_to_failed),
    ]
