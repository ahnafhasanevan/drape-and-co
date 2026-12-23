"""Put stock back on sale when an order was not paid in time."""
import logging

from django.conf import settings
from django.utils import timezone

from apps.orders.models import PaymentAttempt, PaymentState
from apps.orders.services import claim_gateway_start, record_payment

from .gateway import GatewayUnavailable, reconcile_attempt


logger = logging.getLogger(__name__)


def release_overdue(attempt):
    """Release one order's stock if its time is over. Returns whether it was released.

    Raises GatewayUnavailable when SSLCOMMERZ cannot say whether the customer paid. The
    stock then stays held, because selling it twice is worse than selling it late.
    """
    if not attempt.release_due:
        return False
    # Claiming an unopened payment stops it from opening now. An opened one may have been paid.
    opened = attempt.mode == PaymentAttempt.Mode.SANDBOX and not claim_gateway_start(attempt)
    if not (opened and reconcile_attempt(attempt)):
        record_payment(attempt, PaymentState.EXPIRED)
    attempt.refresh_from_db(fields=["state"])
    return attempt.state == PaymentState.EXPIRED


def release_unpaid_orders():
    """Release every overdue order. Returns (released, still held)."""
    overdue = PaymentAttempt.objects.filter(
        state=PaymentState.PENDING, order__payment_state=PaymentState.PENDING,
        created_at__lte=timezone.now() - settings.UNPAID_ORDER_WINDOW,
    ).select_related("order").order_by("created_at")
    released = held = 0
    for attempt in overdue:
        try:
            if release_overdue(attempt):
                released += 1
                continue
        except GatewayUnavailable:
            logger.warning("SSLCOMMERZ could not confirm that %s is unpaid. Its stock stays held.", attempt.order)
        except Exception:
            # One faulty order must not keep every later order's stock.
            logger.exception("Stock for %s was not released", attempt.order)
        held += attempt.state == PaymentState.PENDING
    return released, held
