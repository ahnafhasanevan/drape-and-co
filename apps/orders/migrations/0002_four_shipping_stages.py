from django.db import migrations, models


STATES = [
    ("pending", "Awaiting payment"),
    ("confirmed", "Order Placed / Confirmed"),
    ("shipped", "Shipped / Dispatched"),
    ("out_for_delivery", "Out for Delivery"),
    ("delivered", "Delivered"),
]


def retire_packed(apps, schema_editor):
    # A packed parcel is still in the shop, so its buyer must not be told that it shipped.
    # The order returns to the first stage and its dated "packed" event stays as history.
    apps.get_model("orders", "Order").objects.filter(delivery_state="packed").update(delivery_state="confirmed")


def restore_three_steps(apps, schema_editor):
    # The earlier flow has no final-mile step. Those orders were already with the carrier.
    apps.get_model("orders", "Order").objects.filter(delivery_state="out_for_delivery").update(delivery_state="shipped")
    apps.get_model("orders", "DeliveryEvent").objects.filter(state="out_for_delivery").delete()


class Migration(migrations.Migration):
    dependencies = [("orders", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="order", name="delivery_state",
            field=models.CharField(choices=STATES, default="pending", max_length=20),
        ),
        migrations.AlterField(
            model_name="deliveryevent", name="state",
            field=models.CharField(choices=STATES, max_length=20),
        ),
        migrations.RunPython(retire_packed, restore_three_steps),
    ]
