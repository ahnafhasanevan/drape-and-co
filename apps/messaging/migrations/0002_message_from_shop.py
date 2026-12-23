from django.db import migrations, models
from django.db.models import F, Q


def mark_shop_replies(apps, schema_editor):
    apps.get_model("messaging", "Message").objects.filter(
        ~Q(sender_id=F("conversation__customer_id"))
    ).update(from_shop=True)


class Migration(migrations.Migration):
    dependencies = [("messaging", "0001_initial")]

    operations = [
        migrations.AlterModelOptions(
            name="conversation",
            options={
                "ordering": ["-updated_at", "-pk"],
                "verbose_name": "customer conversation", "verbose_name_plural": "customer messages",
            },
        ),
        migrations.AddField(
            model_name="message", name="from_shop", field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_shop_replies, migrations.RunPython.noop),
    ]
