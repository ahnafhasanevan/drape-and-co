from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("orders", "0006_order_emails")]

    operations = [
        # Refunds recorded before this change were already made by hand, so they are done.
        migrations.AddField(
            model_name="refund", name="state",
            field=models.CharField(default="done", max_length=10, choices=[
                ("waiting", "Waiting to be sent"),
                ("sending", "Being sent"),
                ("processing", "On its way"),
                ("done", "Refunded"),
                ("failed", "Not sent"),
            ]),
        ),
        migrations.AddField(
            model_name="refund", name="note", field=models.CharField(blank=True, max_length=300),
        ),
        migrations.AddField(
            model_name="refund", name="checked_at", field=models.DateTimeField(blank=True, null=True),
        ),
    ]
