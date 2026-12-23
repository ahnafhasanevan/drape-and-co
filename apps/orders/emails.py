"""Emails that tell customers what happened to an order.

An email is queued in the same transaction as the change it describes. The worker sends it
later, so a slow mail server cannot delay a payment, and a cancelled change sends nothing.
"""
import logging
from datetime import timedelta
from smtplib import SMTPException, SMTPServerDisconnected

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from .models import OrderEmail, PaymentAttempt, PaymentState, Refund
from .stages import STAGES, stage_number, stage_steps


logger = logging.getLogger(__name__)
Kind, State = OrderEmail.Kind, OrderEmail.State
# A failed email is tried again after 1, 5, 25 and 125 minutes, then given up.
MAX_TRIES = 5
# A message about an order abandoned long ago would only confuse its customer.
UNPAID_NEWS_AGE = timedelta(days=1)
STAGE_SUBJECTS = {
    Kind.CONFIRMED: "is confirmed", Kind.PACKED: "is packed",
    Kind.OUT_FOR_DELIVERY: "is out for delivery", Kind.DELIVERED: "was delivered",
}


def queue_email(order, kind, attempt=None):
    """Call this inside the transaction that changed the order. Repeats are ignored."""
    if kind == Kind.UNPAID and attempt.held_until < timezone.now() - UNPAID_NEWS_AGE:
        return
    OrderEmail.objects.get_or_create(order=order, kind=kind, attempt=attempt)


def _is_current(email):
    """Whether the news still holds. An order can move on while mail is waiting."""
    order = email.order
    if email.kind == Kind.REFUNDED:
        return True
    if email.kind == Kind.REVIEW:
        return email.attempt.state == PaymentState.REVIEW
    if email.kind == Kind.UNPAID:
        return order.payment_state == email.attempt.state
    if order.payment_state != PaymentState.PAID:
        return False
    # The confirmation is also the receipt, so it is sent even if the parcel is already packed.
    return email.kind == Kind.CONFIRMED or email.kind == order.delivery_state


def _content(email):
    order, attempt = email.order, email.attempt
    name = f"Order {order.reference}"
    content = {"order": order, "steps": [], "action": "View your order", "url": settings.SHOP_ORIGIN + order.get_absolute_url()}
    if email.kind in STAGE_SUBJECTS:
        stage = next(stage for stage in STAGES if stage.state == email.kind)
        content |= {
            "subject": f"{name} {STAGE_SUBJECTS[email.kind]}", "heading": stage.customer_label,
            "text": stage.customer_note, "steps": stage_steps(order), "reached": stage_number(order),
        }
    elif email.kind == Kind.UNPAID:
        expired = attempt.state == PaymentState.EXPIRED
        content |= {
            "subject": f"{name} was not paid", "heading": "Your items are back on sale",
            "text": ("This order wasn’t paid in time." if expired else "The payment for this order didn’t go through.")
            + " You can try again from your order page while the items are available.",
            "action": "Try again",
        }
    elif email.kind == Kind.REVIEW:
        extra = order.payment_state in (PaymentState.PAID, PaymentState.REFUNDED)
        content |= {
            "subject": f"We are checking a payment for order {order.reference}", "heading": "We are checking your payment",
            "text": "We received an extra payment for this order and will refund it. The order itself does not change."
            if extra else
            "We received your payment and need to check it. We will confirm the order or refund you. Please don’t pay again.",
        }
    else:
        refund = attempt.refund
        cancelled = order.payment_state == PaymentState.REFUNDED
        content |= {
            "subject": f"Refund for order {order.reference}",
            "heading": f"৳{refund.amount:.2f} " + ("refunded" if refund.state == Refund.State.DONE else "is on its way back"),
            "text": ("" if refund.state == Refund.State.DONE else "SSLCOMMERZ is processing your refund. ")
            + ("This order is now closed." if cancelled else "This refund does not change the order itself."),
            "reason": refund.reason,
        }
    content["simulated"] = order.payment_attempts.filter(mode=PaymentAttempt.Mode.SIMULATOR).exists()
    return content


def _send(email, connection):
    content = _content(email)
    message = EmailMultiAlternatives(
        content["subject"], render_to_string("emails/order.txt", content), to=[email.order.customer.email],
        connection=connection,
    )
    message.attach_alternative(render_to_string("emails/order.html", content), "text/html")
    message.send()


def _deliver(email, connection):
    """Send one email and note the outcome. Returns whether the connection still works."""
    try:
        _send(email, connection)
    except Exception as error:
        logger.exception("The %s email for %s was not sent", email.kind, email.order)
        email.tries += 1
        email.retry_at = timezone.now() + timedelta(minutes=5 ** (email.tries - 1))
        if email.tries >= MAX_TRIES:
            email.state = State.FAILED
        # Every SMTPException is an OSError, and most of them concern this one email only.
        lost = isinstance(error, OSError) and not isinstance(error, SMTPException)
        return not (lost or isinstance(error, SMTPServerDisconnected))
    email.state, email.sent_at = State.SENT, timezone.now()
    return True


def send_waiting_emails():
    """Send every queued email. Returns how many were sent."""
    waiting = list(OrderEmail.objects.filter(
        Q(retry_at=None) | Q(retry_at__lte=timezone.now()), state=State.WAITING,
    ).values_list("pk", flat=True))
    if not waiting:
        return 0
    connection = get_connection()
    try:
        connection.open()
    except (OSError, SMTPException) as error:
        logger.warning("The mail server is unavailable, so %s order email(s) are waiting: %s", len(waiting), error)
        return 0
    sent = 0
    try:
        for pk in waiting:
            with transaction.atomic():
                email = OrderEmail.objects.select_for_update(skip_locked=True, of=("self",)).select_related(
                    "order__customer", "attempt__refund",
                ).filter(pk=pk, state=State.WAITING).first()
                if email is None:
                    continue  # Another worker has it.
                connected = True
                if _is_current(email):
                    connected = _deliver(email, connection)
                else:
                    email.state = State.SKIPPED
                email.save(update_fields=["state", "tries", "retry_at", "sent_at"])
            sent += email.state == State.SENT
            if not connected:
                break  # The rest go out on the next pass.
    finally:
        connection.close()
    return sent
