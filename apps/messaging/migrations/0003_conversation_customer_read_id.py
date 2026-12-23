from django.db import migrations, models
from django.db.models import Max, OuterRef, Subquery
from django.db.models.functions import Coalesce


def treat_old_messages_as_read(apps, schema_editor):
    # Nobody recorded what customers had read, and old replies must not all appear as new.
    latest = apps.get_model("messaging", "Message").objects.filter(
        conversation=OuterRef("pk"),
    ).order_by().values("conversation").annotate(last=Max("pk")).values("last")
    apps.get_model("messaging", "Conversation").objects.update(customer_read_id=Coalesce(Subquery(latest), 0))


class Migration(migrations.Migration):
    dependencies = [("messaging", "0002_message_from_shop")]

    operations = [
        migrations.AddField(
            model_name="conversation", name="customer_read_id", field=models.BigIntegerField(default=0, editable=False),
        ),
        migrations.RunPython(treat_old_messages_as_read, migrations.RunPython.noop),
    ]
