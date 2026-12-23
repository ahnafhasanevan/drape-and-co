"""Return money through SSLCOMMERZ.

Staff decide first, and that decision is saved before anything is sent. SSLCOMMERZ does not
recognise a repeated request, so each step claims the refund and only one request can run.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.orders.emails import queue_email
from apps.orders.models import OrderEmail, Refund

from .gateway import GatewayUnavailable, refund_status, request_refund


logger = logging.getLogger(__name__)
State = Refund.State
STATUS_INTERVAL = timedelta(minutes=30)
UNCERTAIN = "SSLCOMMERZ did not answer. Look for this refund in the merchant panel before you try again."


def _finish(refund, state, reference="", note=""):
    with transaction.atomic():
        refund = Refund.objects.select_for_update().select_related("attempt__order").get(pk=refund.pk)
        refund.state, refund.note = state, note[:300]
        refund.reference = reference or refund.reference
        refund.save(update_fields=["state", "note", "reference"])
        if state in (State.PROCESSING, State.DONE):
            queue_email(refund.attempt.order, OrderEmail.Kind.REFUNDED, refund.attempt)
    return refund


def send_refund(refund):
    """Ask SSLCOMMERZ to return the money. Returns the refund as it now stands."""
    claimed = Refund.objects.filter(pk=refund.pk, state__in=(State.WAITING, State.FAILED)).update(
        state=State.SENDING, checked_at=timezone.now(),
    )
    refund = Refund.objects.select_related("attempt__order").get(pk=refund.pk)
    if not claimed:
        return refund
    try:
        accepted, reference, reason = request_refund(refund)
    except GatewayUnavailable:
        return _finish(refund, State.FAILED, note=UNCERTAIN)
    if accepted:
        return _finish(refund, State.PROCESSING, reference=reference)
    logger.error("SSLCOMMERZ refused the refund for %s: %s", refund.attempt.order, reason)
    return _finish(refund, State.FAILED, note=f"SSLCOMMERZ refused it: {reason}")


def record_reference(refund, reference):
    """Close a refund that staff made in the merchant panel."""
    if Refund.objects.filter(pk=refund.pk, state=State.FAILED).update(state=State.SENDING):
        return _finish(refund, State.DONE, reference=reference)
    return refund


def follow_refunds():
    """Send refunds that a stopped server left behind, and ask about those on their way."""
    now = timezone.now()
    for refund in Refund.objects.filter(state=State.WAITING, created_at__lt=now - timedelta(minutes=1)):
        send_refund(refund)
    for refund in Refund.objects.filter(state=State.SENDING, checked_at__lt=now - timedelta(minutes=2)):
        _finish(refund, State.FAILED, note=UNCERTAIN)
    due = Q(checked_at=None) | Q(checked_at__lt=now - STATUS_INTERVAL)
    for refund in Refund.objects.filter(due, state=State.PROCESSING).exclude(reference=""):
        Refund.objects.filter(pk=refund.pk).update(checked_at=now)
        try:
            status = refund_status(refund.reference)
        except GatewayUnavailable:
            continue
        if status == "refunded":
            _finish(refund, State.DONE)
        elif status == "cancelled":
            _finish(refund, State.FAILED, note="SSLCOMMERZ cancelled this refund.")
