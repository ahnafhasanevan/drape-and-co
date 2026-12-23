import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("orders", "0005_refunds")]

    operations = [
        migrations.CreateModel(
            name="OrderEmail",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(max_length=20, choices=[
                    ("confirmed", "Order confirmed"),
                    ("packed", "Packed"),
                    ("out_for_delivery", "Out for delivery"),
                    ("delivered", "Delivered"),
                    ("unpaid", "Not paid"),
                    ("review", "Payment under review"),
                    ("refunded", "Refunded"),
                ])),
                ("state", models.CharField(default="waiting", max_length=8, choices=[
                    ("waiting", "Waiting to be sent"),
                    ("sent", "Sent"),
                    ("skipped", "Skipped, the order had moved on"),
                    ("failed", "Could not be sent"),
                ])),
                ("tries", models.PositiveSmallIntegerField(default=0)),
                ("retry_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("attempt", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to="orders.paymentattempt",
                )),
                ("order", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="emails", to="orders.order",
                )),
            ],
            options={
                "ordering": ["created_at", "pk"],
                "indexes": [models.Index(
                    condition=models.Q(state="waiting"), fields=["created_at"], name="orders_email_waiting",
                )],
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(attempt=None), fields=["order", "kind"], name="orders_one_shipping_email",
                    ),
                    models.UniqueConstraint(fields=["attempt", "kind"], name="orders_one_payment_email"),
                ],
            },
        ),
    ]
