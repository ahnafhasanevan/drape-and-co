import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


STATES = [
    ("pending", "Awaiting payment"),
    ("paid", "Paid"),
    ("failed", "Payment unsuccessful"),
    ("expired", "Not paid in time"),
    ("review", "Payment under review"),
    ("refunded", "Refunded"),
]


def refunded_to_failed(apps, schema_editor):
    # Before refunds existed, "failed" was the only state for an order without a sale.
    apps.get_model("orders", "Order").objects.filter(payment_state="refunded").update(payment_state="failed")
    apps.get_model("orders", "PaymentAttempt").objects.filter(state="refunded").update(state="failed")


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0004_payment_not_in_time"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="order",
            options={
                "ordering": ["-created_at", "-pk"],
                "permissions": [("settle_payment", "Can accept and refund payments")],
            },
        ),
        migrations.AlterField(
            model_name="order", name="payment_state",
            field=models.CharField(choices=STATES, default="pending", max_length=12),
        ),
        migrations.AlterField(
            model_name="paymentattempt", name="state",
            field=models.CharField(choices=STATES, default="pending", max_length=12),
        ),
        migrations.AddField(
            model_name="paymentattempt", name="paid_amount",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=18, null=True),
        ),
        migrations.AddField(
            model_name="paymentattempt", name="gateway_reference",
            field=models.CharField(blank=True, max_length=80),
        ),
        migrations.AddField(
            model_name="paymentattempt", name="review_note",
            field=models.CharField(blank=True, max_length=300),
        ),
        migrations.CreateModel(
            name="Refund",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=18)),
                ("reason", models.CharField(max_length=200)),
                ("reference", models.CharField(blank=True, max_length=80)),
                ("restocked", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL,
                )),
                ("attempt", models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE, related_name="refund", to="orders.paymentattempt",
                )),
            ],
            options={"ordering": ["created_at", "pk"]},
        ),
        migrations.RunPython(migrations.RunPython.noop, refunded_to_failed),
    ]
