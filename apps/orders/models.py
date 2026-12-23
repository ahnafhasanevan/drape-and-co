from base64 import b32encode
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.urls import reverse


class PaymentState(models.TextChoices):
    PENDING = "pending", "Awaiting payment"
    PAID = "paid", "Paid"
    FAILED = "failed", "Payment unsuccessful"
    REVIEW = "review", "Payment under review"


class DeliveryState(models.TextChoices):
    PENDING = "pending", "Awaiting payment"
    # These labels are what customers read. Staff wording lives beside them in stages.py.
    CONFIRMED = "confirmed", "Order Placed / Confirmed"
    PACKED = "packed", "Packed, Awaiting Courier"
    OUT_FOR_DELIVERY = "out_for_delivery", "Out for Delivery"
    DELIVERED = "delivered", "Delivered"


class Order(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    checkout_key = models.UUIDField(unique=True, editable=False)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    recipient = models.CharField(max_length=80)
    phone = models.CharField(max_length=18)
    address = models.CharField(max_length=150)
    city = models.CharField(max_length=60)
    postcode = models.CharField(max_length=4)
    subtotal = models.DecimalField(max_digits=18, decimal_places=2)
    delivery_fee = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3, default="BDT")
    payment_state = models.CharField(max_length=12, choices=PaymentState.choices, default=PaymentState.PENDING)
    delivery_state = models.CharField(max_length=20, choices=DeliveryState.choices, default=DeliveryState.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["customer", "-created_at"])]

    @property
    def reference(self):
        return str(self.pk).split("-")[0].upper()

    def __str__(self):
        return f"Order {self.reference}"

    def get_absolute_url(self):
        return reverse("orders:detail", args=[self.pk])


class OrderLine(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.SET_NULL, null=True, blank=True)
    product_name = models.CharField(max_length=120)
    variant_label = models.CharField(max_length=70)
    sku = models.CharField(max_length=60)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()

    @property
    def total(self):
        return self.price * self.quantity

    def __str__(self):
        return f"{self.product_name} · {self.variant_label}"


class StockHold(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="stock_holds")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "variant"], name="orders_unique_stock_hold")]


class DeliveryEvent(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="delivery_events")
    state = models.CharField(max_length=20, choices=DeliveryState.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [models.UniqueConstraint(fields=["order", "state"], name="orders_unique_delivery_state")]


class PaymentAttempt(models.Model):
    class Mode(models.TextChoices):
        SIMULATOR = "simulator", "Simulated payment"
        SANDBOX = "sandbox", "SSLCOMMERZ sandbox"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payment_attempts")
    mode = models.CharField(max_length=12, choices=Mode.choices)
    state = models.CharField(max_length=12, choices=PaymentState.choices, default=PaymentState.PENDING)
    gateway_url = models.URLField(max_length=1000, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["state", "created_at"])]

    @property
    def transaction_id(self):
        return b32encode(self.pk.bytes).decode("ascii").rstrip("=")
