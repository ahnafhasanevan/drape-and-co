from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.cart.models import Cart
from apps.cart.services import CartError, Quote, QuoteLine, lock_variants, validate_quantity
from apps.catalog.models import Variant

from .models import DeliveryEvent, DeliveryState, Order, OrderLine, PaymentAttempt, PaymentState, StockHold
from .stages import next_stage


# These outcomes returned the stock, so the customer may try again while it lasts.
RETRYABLE = (PaymentState.FAILED, PaymentState.EXPIRED)


def payment_review_orders(orders):
    flagged_attempts = PaymentAttempt.objects.filter(order_id=OuterRef("pk"), state=PaymentState.REVIEW)
    return orders.filter(Q(payment_state=PaymentState.REVIEW) | Exists(flagged_attempts))


def _reserve_stock(order, variants_and_quantities):
    holds = []
    for variant, quantity in variants_and_quantities:
        validate_quantity(variant, quantity)
        variant.reserved += quantity
        holds.append(StockHold(order=order, variant=variant, quantity=quantity))
    Variant.objects.bulk_update([hold.variant for hold in holds], ["reserved"])
    StockHold.objects.bulk_create(holds)


@transaction.atomic
def place_order(customer, cart, shipping, checkout_key, fingerprint, mode):
    cart = Cart.objects.select_for_update().get(pk=cart.pk, customer=customer)
    existing = Order.objects.filter(customer=customer, checkout_key=checkout_key).first()
    if existing:
        return existing
    items = list(cart.items.order_by("variant_id"))
    variants = lock_variants(item.variant_id for item in items)
    if len(variants) != len(items):
        raise CartError("An item is no longer available. Review your cart.")
    quote = Quote([QuoteLine(item.pk, variants[item.variant_id], item.quantity) for item in items])
    if quote.fingerprint != fingerprint or not quote.ready:
        raise CartError("The price or stock changed. Review your cart before paying.")
    if mode == PaymentAttempt.Mode.SANDBOX and quote.total > Decimal("500000.00"):
        raise CartError("The total exceeds the sandbox payment limit. Reduce your cart and try again.")
    order = Order.objects.create(
        customer=customer, checkout_key=checkout_key, subtotal=quote.subtotal,
        delivery_fee=quote.delivery_fee, total=quote.total, **shipping,
    )
    OrderLine.objects.bulk_create([
        OrderLine(
            order=order, variant=line.variant, sku=line.variant.sku,
            product_name=line.variant.product.name, variant_label=line.variant.label,
            quantity=line.quantity, price=line.variant.price,
        )
        for line in quote.lines
    ])
    _reserve_stock(order, [(line.variant, line.quantity) for line in quote.lines])
    PaymentAttempt.objects.create(order=order, mode=mode)
    cart.items.all().delete()
    return order


@transaction.atomic
def retry_order(order, mode):
    order = Order.objects.select_for_update().get(pk=order.pk)
    previous = order.payment_attempts.first()
    if order.payment_state not in RETRYABLE or previous.mode != mode:
        return
    lines = list(order.lines.order_by("variant_id"))
    variants = lock_variants(line.variant_id for line in lines)
    if len(variants) != len(lines):
        raise CartError("An item from this order is no longer available.")
    _reserve_stock(order, [(variants[line.variant_id], line.quantity) for line in lines])
    PaymentAttempt.objects.create(order=order, mode=mode)
    order.payment_state = PaymentState.PENDING
    order.save(update_fields=["payment_state"])


@transaction.atomic
def record_payment(attempt, result):
    order = Order.objects.select_for_update().get(pk=attempt.order_id)
    attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
    if attempt.state == PaymentState.PAID or result == PaymentState.PENDING:
        return
    if attempt.state in RETRYABLE:
        # A late genuine gateway payment requires review after stock was released.
        if result in (PaymentState.PAID, PaymentState.REVIEW) and attempt.mode == PaymentAttempt.Mode.SANDBOX:
            attempt.state = PaymentState.REVIEW
            attempt.save(update_fields=["state"])
            if order.payment_state != PaymentState.PAID:
                order.payment_state = PaymentState.REVIEW
                order.save(update_fields=["payment_state"])
        return
    if order.payment_state == PaymentState.PAID:
        return
    if result == PaymentState.EXPIRED and order.payment_state != PaymentState.PENDING:
        return  # A payment under review keeps its stock until staff settle it.

    other_review = order.payment_attempts.exclude(pk=attempt.pk).filter(state=PaymentState.REVIEW).exists()
    holds = list(order.stock_holds.order_by("variant_id"))
    if other_review or (result == PaymentState.PAID and not holds):
        result = PaymentState.REVIEW
    if result == PaymentState.PAID or result in RETRYABLE:
        variants = lock_variants(hold.variant_id for hold in holds)
        for hold in holds:
            variant = variants[hold.variant_id]
            variant.reserved -= hold.quantity
            if result == PaymentState.PAID:
                variant.on_hand -= hold.quantity
        Variant.objects.bulk_update(list(variants.values()), ["on_hand", "reserved"])
        order.stock_holds.all().delete()
    if result == PaymentState.PAID:
        order.delivery_state = DeliveryState.CONFIRMED
        DeliveryEvent.objects.create(order=order, state=DeliveryState.CONFIRMED)

    order.payment_state = attempt.state = result
    attempt.save(update_fields=["state"])
    order.save(update_fields=["payment_state", "delivery_state"])


@transaction.atomic
def advance_delivery(order, actor, to=None):
    """Move a paid order one stage. Passing `to` rejects a stale page or a repeated click."""
    if not actor.is_staff or not actor.has_perm("orders.change_order"):
        raise PermissionDenied
    order = Order.objects.select_for_update().get(pk=order.pk)
    stage = next_stage(order)
    if stage is None or (to is not None and to != stage.state):
        return False
    order.delivery_state = stage.state
    order.save(update_fields=["delivery_state"])
    DeliveryEvent.objects.create(order=order, state=stage.state, actor=actor)
    return True


def claim_gateway_start(attempt):
    return PaymentAttempt.objects.filter(
        pk=attempt.pk, started_at__isnull=True, state=PaymentState.PENDING,
    ).update(started_at=timezone.now()) == 1
