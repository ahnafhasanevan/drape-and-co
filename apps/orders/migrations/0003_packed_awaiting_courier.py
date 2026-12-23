from django.db import migrations, models
from django.db.migrations.recorder import MigrationRecorder


STATES = [
    ("pending", "Awaiting payment"),
    ("confirmed", "Order Placed / Confirmed"),
    ("packed", "Packed, Awaiting Courier"),
    ("out_for_delivery", "Out for Delivery"),
    ("delivered", "Delivered"),
]


def split_shipped(apps, schema_editor):
    """Stage 2 now means that the parcel is packed and still waiting for the courier.

    Before 0002, "shipped" meant the courier already had the parcel, which is now stage 3.
    After 0002 it meant ready for pickup, which is stage 2. The date of 0002 tells them apart.
    """
    Order = apps.get_model("orders", "Order")
    DeliveryEvent = apps.get_model("orders", "DeliveryEvent")
    applied = MigrationRecorder(schema_editor.connection).applied_migrations()
    changeover = applied[("orders", "0002_four_shipping_stages")].applied

    # 0002 returned packed orders to stage 1. Their packed event places them in stage 2.
    Order.objects.filter(delivery_state="confirmed", delivery_events__state="packed").update(delivery_state="packed")

    for event in DeliveryEvent.objects.filter(state="shipped").select_related("order"):
        state = "out_for_delivery" if event.created_at < changeover else "packed"
        if event.order.delivery_state == "shipped":
            Order.objects.filter(pk=event.order_id).update(delivery_state=state)
        # An order has one event per stage. A second one keeps its old name in the admin history.
        if not DeliveryEvent.objects.filter(order_id=event.order_id, state=state).exists():
            DeliveryEvent.objects.filter(pk=event.pk).update(state=state)


def restore_shipped(apps, schema_editor):
    Order = apps.get_model("orders", "Order")
    DeliveryEvent = apps.get_model("orders", "DeliveryEvent")
    Order.objects.filter(delivery_state="packed").update(delivery_state="shipped")
    already_shipped = DeliveryEvent.objects.filter(state="shipped").values("order_id")
    DeliveryEvent.objects.filter(state="packed").exclude(order_id__in=already_shipped).update(state="shipped")


class Migration(migrations.Migration):
    dependencies = [("orders", "0002_four_shipping_stages")]

    operations = [
        migrations.AlterField(
            model_name="order", name="delivery_state",
            field=models.CharField(choices=STATES, default="pending", max_length=20),
        ),
        migrations.AlterField(
            model_name="deliveryevent", name="state",
            field=models.CharField(choices=STATES, max_length=20),
        ),
        migrations.RunPython(split_shipped, restore_shipped),
    ]
