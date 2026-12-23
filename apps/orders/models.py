from base64 import b32encode
from math import ceil
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class PaymentState(models.TextChoices):
    PENDING = "pending", "Awaiting payment"
    PAID = "paid", "Paid"
    FAILED = "failed", "Payment unsuccessful"
    EXPIRED = "expired", "Not paid in time"
    REVIEW = "review", "Payment under review"
    REFUNDED = "refunded", "Refunded"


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
        permissions = [("settle_payment", "Can accept and refund payments")]

    @property
    def reference(self):
        return str(self.pk).split("-")[0].upper()

    @property
    def payment_label(self):
        """The payment state in words. A refund counts as done only when the money is back."""
        refunds = [getattr(attempt, "refund", None) for attempt in self.payment_attempts.all()]
        if self.payment_state == PaymentState.REFUNDED and any(
            refund and refund.state != Refund.State.DONE for refund in refunds
        ):
            return "Refund pending"
        return self.get_payment_state_display()

    @property
    def unsent_refund(self):
        """A refund the customer is owed that SSLCOMMERZ has not accepted."""
        for attempt in self.payment_attempts.all():
            refund = getattr(attempt, "refund", None)
            if refund and refund.state == Refund.State.FAILED:
                return refund
        return None

    @property
    def open_attempt(self):
        """The payment this order is waiting for. Its stock is held until the attempt ends."""
        attempt = self.payment_attempts.first()
        if self.payment_state == PaymentState.PENDING and attempt and attempt.state == PaymentState.PENDING:
            return attempt
        return None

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
    # What the gateway reported, so staff can judge the payment and find it there.
    paid_amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    gateway_reference = models.CharField(max_length=80, blank=True)
    review_note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["state", "created_at"])]

    @property
    def pay_by(self):
        return self.created_at + settings.UNPAID_ORDER_WINDOW

    @property
    def seconds_left(self):
        return max(0, ceil((self.pay_by - timezone.now()).total_seconds()))

    @property
    def held_until(self):
        opened_at_gateway = self.mode == self.Mode.SANDBOX and self.started_at
        return self.pay_by + settings.GATEWAY_GRACE if opened_at_gateway else self.pay_by

    @property
    def release_due(self):
        return self.state == PaymentState.PENDING and self.held_until <= timezone.now()

    @property
    def transaction_id(self):
        return b32encode(self.pk.bytes).decode("ascii").rstrip("=")


class Refund(models.Model):
    """Money returned for one payment. The decision is final. Only its progress changes."""
    class State(models.TextChoices):
        WAITING = "waiting", "Waiting to be sent"
        SENDING = "sending", "Being sent"
        PROCESSING = "processing", "On its way"
        DONE = "done", "Refunded"
        FAILED = "failed", "Not sent"

    attempt = models.OneToOneField(PaymentAttempt, on_delete=models.CASCADE, related_name="refund")
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    reason = models.CharField(max_length=200)
    reference = models.CharField(max_length=80, blank=True)
    restocked = models.BooleanField(default=False)
    state = models.CharField(max_length=10, choices=State.choices, default=State.DONE)
    note = models.CharField(max_length=300, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]


class OrderEmail(models.Model):
    """One update for the customer. The worker sends it."""
    class Kind(models.TextChoices):
        CONFIRMED = DeliveryState.CONFIRMED.value, "Order confirmed"
        PACKED = DeliveryState.PACKED.value, "Packed"
        OUT_FOR_DELIVERY = DeliveryState.OUT_FOR_DELIVERY.value, "Out for delivery"
        DELIVERED = DeliveryState.DELIVERED.value, "Delivered"
        UNPAID = "unpaid", "Not paid"
        REVIEW = "review", "Payment under review"
        REFUNDED = "refunded", "Refunded"

    class State(models.TextChoices):
        WAITING = "waiting", "Waiting to be sent"
        SENT = "sent", "Sent"
        SKIPPED = "skipped", "Skipped, the order had moved on"
        FAILED = "failed", "Could not be sent"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="emails")
    # Payment news belongs to one attempt. Shipping news belongs to the order alone.
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.CASCADE, null=True, blank=True)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    state = models.CharField(max_length=8, choices=State.choices, default=State.WAITING)
    tries = models.PositiveSmallIntegerField(default=0)
    retry_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "kind"], condition=models.Q(attempt=None), name="orders_one_shipping_email",
            ),
            models.UniqueConstraint(fields=["attempt", "kind"], name="orders_one_payment_email"),
        ]
        indexes = [models.Index(fields=["created_at"], condition=models.Q(state="waiting"), name="orders_email_waiting")]

    def __str__(self):
        return self.get_kind_display()


class SamplePurchase(models.Model):
    """A fictional past purchase, read only by the sales reports and the forecast. See samples.py."""
    number = models.CharField(max_length=20, unique=True)
    bought_at = models.DateTimeField(db_index=True)
    delivery_fee = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["-bought_at", "-pk"]

    def __str__(self):
        return self.number


class SamplePurchaseLine(models.Model):
    purchase = models.ForeignKey(SamplePurchase, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()

    def __str__(self):
        return str(self.variant or "Removed product")
