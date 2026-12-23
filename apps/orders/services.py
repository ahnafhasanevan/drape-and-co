from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.cart.models import Cart
from apps.cart.services import CartError, Quote, QuoteLine, lock_variants, validate_quantity
from apps.catalog.models import Variant

from .emails import queue_email
from .models import (
    DeliveryEvent, DeliveryState, Order, OrderEmail, OrderLine, PaymentAttempt, PaymentState, Refund, StockHold,
)
from .stages import next_stage


# These outcomes returned the stock, so the customer may try again while it lasts.
RETRYABLE = (PaymentState.FAILED, PaymentState.EXPIRED)
SETTLED = (PaymentState.PAID, PaymentState.REFUNDED)


def payment_review_orders(orders):
    flagged_attempts = PaymentAttempt.objects.filter(order_id=OuterRef("pk"), state=PaymentState.REVIEW)
    unsent_refunds = Refund.objects.filter(attempt__order_id=OuterRef("pk"), state=Refund.State.FAILED)
    return orders.filter(Q(payment_state=PaymentState.REVIEW) | Exists(flagged_attempts) | Exists(unsent_refunds))


def _reserve_stock(order, variants_and_quantities):
    holds = []
    for variant, quantity in variants_and_quantities:
        validate_quantity(variant, quantity)
        variant.reserved += quantity
        holds.append(StockHold(order=order, variant=variant, quantity=quantity))
    Variant.objects.bulk_update([hold.variant for hold in holds], ["reserved"])
    StockHold.objects.bulk_create(holds)


def _require_customer(customer_id):
    # Check the current role inside the reservation transaction. A promotion
    # may have happened since the checkout page (or the request) was opened.
    customer = get_user_model().objects.select_for_update().get(pk=customer_id)
    if not customer.is_customer:
        raise PermissionDenied("Only customer accounts can place orders.")


@transaction.atomic
def place_order(customer, cart, shipping, checkout_key, fingerprint, mode):
    _require_customer(customer.pk)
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
    _require_customer(order.customer_id)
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


def _lock_payment(attempt):
    # Every payment change locks the order first, then the attempt, then the variants.
    order = Order.objects.select_for_update().get(pk=attempt.order_id)
    return order, PaymentAttempt.objects.select_for_update().get(pk=attempt.pk)


def _close_holds(order, sold):
    holds = list(order.stock_holds.all())
    variants = lock_variants(hold.variant_id for hold in holds)
    for hold in holds:
        variant = variants[hold.variant_id]
        variant.reserved -= hold.quantity
        if sold:
            variant.on_hand -= hold.quantity
    Variant.objects.bulk_update(list(variants.values()), ["on_hand", "reserved"])
    order.stock_holds.all().delete()


def _flag(attempt, *notes):
    attempt.state = PaymentState.REVIEW
    for note in notes:
        if note and note not in attempt.review_note:
            attempt.review_note = f"{attempt.review_note} {note}".strip()[:300]
    attempt.save()
    queue_email(attempt.order, OrderEmail.Kind.REVIEW, attempt)


def _confirm(order, attempt, actor=None):
    """Sell the held stock and start delivery."""
    _close_holds(order, sold=True)
    attempt.state = order.payment_state = PaymentState.PAID
    attempt.save()
    # Closing the other attempts makes a second payment show up for review instead of passing unseen.
    order.payment_attempts.filter(state=PaymentState.PENDING).update(state=PaymentState.EXPIRED)
    order.delivery_state = DeliveryState.CONFIRMED
    order.save(update_fields=["payment_state", "delivery_state"])
    DeliveryEvent.objects.create(order=order, state=DeliveryState.CONFIRMED, actor=actor)
    queue_email(order, OrderEmail.Kind.CONFIRMED)


def _settle_unsold(order, outcome):
    """After one attempt ends without a sale, follow the attempts still open or free the stock."""
    still_open = set(order.payment_attempts.filter(
        state__in=(PaymentState.REVIEW, PaymentState.PENDING),
    ).values_list("state", flat=True))
    if PaymentState.REVIEW in still_open:
        order.payment_state = PaymentState.REVIEW
    elif still_open:
        order.payment_state = PaymentState.PENDING
    else:
        order.payment_state = outcome
        _close_holds(order, sold=False)
    order.save(update_fields=["payment_state"])


@transaction.atomic
def record_payment(attempt, result, evidence=None):
    """Save one payment outcome. `evidence` holds what the gateway reported about it."""
    order, attempt = _lock_payment(attempt)
    if result == PaymentState.PENDING or attempt.state in SETTLED:
        return
    evidence = dict(evidence or {})
    note = evidence.pop("review_note", "")
    for field, value in evidence.items():
        setattr(attempt, field, value)

    if attempt.state in RETRYABLE or order.payment_state in SETTLED:
        # Money for a payment that had closed. Its stock may be gone, so staff decide.
        if result in (PaymentState.PAID, PaymentState.REVIEW) and attempt.mode == PaymentAttempt.Mode.SANDBOX:
            settled = order.payment_state in SETTLED
            _flag(attempt, note, "The order was already settled." if settled else "It arrived after the payment had closed.")
            if not settled:
                order.payment_state = PaymentState.REVIEW
                order.save(update_fields=["payment_state"])
        return

    if result in RETRYABLE:
        if result == PaymentState.EXPIRED and attempt.state != PaymentState.PENDING:
            return
        attempt.state = result
        attempt.review_note = note or attempt.review_note
        attempt.save()
        _settle_unsold(order, result)
        if order.payment_state == result:
            queue_email(order, OrderEmail.Kind.UNPAID, attempt)
        return

    contested = order.payment_attempts.exclude(pk=attempt.pk).filter(
        state__in=(PaymentState.PENDING, PaymentState.REVIEW),
    ).exists()
    if result == PaymentState.PAID and not contested and order.stock_holds.exists():
        _confirm(order, attempt)
        return
    _flag(attempt, note, "The customer has another open payment for this order." if contested else "")
    order.payment_state = PaymentState.REVIEW
    order.save(update_fields=["payment_state"])


class SettlementError(ValueError):
    pass


def acceptance_problem(order, attempt, variants=None):
    """Why staff cannot accept a payment under review. Empty when they can."""
    if attempt.state != PaymentState.REVIEW:
        return "This payment was already settled."
    if order.payment_state != PaymentState.REVIEW:
        return "The order was already settled, so this extra payment can only be refunded."
    if attempt.paid_amount is not None and attempt.paid_amount < order.total:
        return f"The customer paid ৳{attempt.paid_amount} of ৳{order.total}. Refund it and ask them to order again."
    if order.stock_holds.exists():
        return ""
    lines = list(order.lines.all())
    if variants is None:
        variants = Variant.objects.in_bulk([line.variant_id for line in lines if line.variant_id])
    for line in lines:
        variant = variants.get(line.variant_id)
        left = variant.available if variant else 0
        if left < line.quantity:
            return f"{line} has {left} left and this order needs {line.quantity}. Add stock first, or refund the payment."
    return ""


def _require_settlement(actor):
    if not actor.is_staff or not actor.has_perm("orders.settle_payment"):
        raise PermissionDenied


@transaction.atomic
def accept_payment(attempt, actor):
    """Confirm an order whose payment was under review."""
    _require_settlement(actor)
    order, attempt = _lock_payment(attempt)
    held = order.stock_holds.exists()
    lines = list(order.lines.all())
    variants = {} if held else lock_variants(line.variant_id for line in lines if line.variant_id)
    if problem := acceptance_problem(order, attempt, variants):
        raise SettlementError(problem)
    if not held:
        for line in lines:
            variants[line.variant_id].on_hand -= line.quantity
        Variant.objects.bulk_update(list(variants.values()), ["on_hand"])
    _confirm(order, attempt, actor)


@transaction.atomic
def refund_payment(attempt, actor, *, seen, amount, reason, reference="", restock=False):
    """Decide to return a payment. Refunding a paid order also cancels it.

    With a `reference`, or for a simulated payment, the money is already back. Otherwise the
    refund waits, and payments.refunds.send_refund asks SSLCOMMERZ for it after this commits.

    `seen` is the state on the page that staff acted on. It stops a stale page from
    cancelling an order that a colleague has just accepted.
    """
    _require_settlement(actor)
    order, attempt = _lock_payment(attempt)
    if attempt.state not in (PaymentState.REVIEW, PaymentState.PAID) or attempt.state != seen:
        raise SettlementError("This payment changed after you opened the page. Check it again.")
    done = bool(reference) or attempt.mode != PaymentAttempt.Mode.SANDBOX
    if not done and not attempt.gateway_reference:
        raise SettlementError(
            "This payment has no bank reference, so SSLCOMMERZ cannot refund it from here. "
            "Refund it in the merchant panel, then enter the refund reference."
        )
    sold = attempt.state == PaymentState.PAID
    attempt.state = PaymentState.REFUNDED
    attempt.save(update_fields=["state"])
    refund = Refund.objects.create(
        attempt=attempt, actor=actor, amount=amount, reason=reason, reference=reference, restocked=sold and restock,
        state=Refund.State.DONE if done else Refund.State.WAITING,
    )
    if sold:
        if restock:
            lines = [line for line in order.lines.all() if line.variant_id]
            variants = lock_variants(line.variant_id for line in lines)
            for line in lines:
                variants[line.variant_id].on_hand += line.quantity
            Variant.objects.bulk_update(list(variants.values()), ["on_hand"])
        order.payment_state = PaymentState.REFUNDED
        order.save(update_fields=["payment_state"])
    elif order.payment_state == PaymentState.REVIEW:
        _settle_unsold(order, PaymentState.REFUNDED)
    if done:
        queue_email(order, OrderEmail.Kind.REFUNDED, attempt)
    return refund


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
    queue_email(order, stage.state)
    return True


def claim_gateway_start(attempt):
    return PaymentAttempt.objects.filter(
        pk=attempt.pk, started_at__isnull=True, state=PaymentState.PENDING,
    ).update(started_at=timezone.now()) == 1
