from datetime import timedelta
from uuid import UUID, uuid4

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.cart.services import CartError, current_cart, quote_cart
from apps.messaging.services import own_conversations, unread_by_customer
from apps.payments.gateway import GatewayUnavailable, configured, reconcile_attempt, start_sandbox
from apps.payments.release import release_overdue

from .forms import ShippingForm
from .models import Order, PaymentAttempt, PaymentState, Refund
from .services import place_order, retry_order
from .stages import STAGES, stage_number, stage_steps


REVIEW_KEY = "checkout_review"


def _shipping_page(request, form, quote):
    return render(request, "orders/shipping.html", {"form": form, "quote": quote})


@login_required
@never_cache
@require_safe
def checkout(request):
    quote = quote_cart(current_cart(request))
    if not quote.ready:
        messages.info(request, "Review the items and quantities in your cart before checkout.")
        return redirect("cart:detail")
    initial = request.session.get(REVIEW_KEY, {}).get("shipping", {})
    form = ShippingForm(initial=initial or {"recipient": request.user.get_full_name()})
    return _shipping_page(request, form, quote)


@login_required
@never_cache
@require_POST
def review(request):
    cart = current_cart(request)
    quote = quote_cart(cart)
    if not quote.ready:
        messages.info(request, "Review the items and quantities in your cart before checkout.")
        return redirect("cart:detail")
    form = ShippingForm(request.POST)
    if not form.is_valid():
        return _shipping_page(request, form, quote)
    if not configured():
        form.add_error(None, "Payment is unavailable. The shop has not configured its payment service.")
        return _shipping_page(request, form, quote)

    draft = {
        "key": str(uuid4()), "cart": str(cart.pk), "fingerprint": quote.fingerprint,
        "shipping": form.cleaned_data, "created_at": timezone.now().timestamp(),
    }
    request.session[REVIEW_KEY] = draft
    return render(request, "orders/review.html", {
        "quote": quote, "draft": draft, "payment_mode": settings.PAYMENT_MODE,
        "hold_minutes": settings.UNPAID_ORDER_WINDOW // timedelta(minutes=1),
    })


def _release_if_due(attempt):
    """Settle a late visit now, so the customer need not wait for the worker's next check."""
    try:
        release_overdue(attempt)
    except GatewayUnavailable:
        pass  # The order page offers a payment check.


def _payment_response(order):
    attempt = order.payment_attempts.first()
    if not attempt or attempt.state != PaymentState.PENDING or order.payment_state != PaymentState.PENDING:
        return redirect(order)
    if attempt.mode != settings.PAYMENT_MODE or not configured():
        return redirect(order)
    if not attempt.seconds_left:
        _release_if_due(attempt)
        return redirect(order)
    if attempt.mode == PaymentAttempt.Mode.SIMULATOR:
        return redirect("payments:simulate", attempt_id=attempt.pk)
    if not attempt.started_at:
        start_sandbox(attempt)
        attempt.refresh_from_db(fields=["state", "gateway_url"])
    if attempt.state == PaymentState.PENDING and attempt.gateway_url:
        return redirect(attempt.gateway_url)
    return redirect(order)


@login_required
@never_cache
@require_POST
def pay(request):
    try:
        key = UUID(request.POST.get("key", ""))
    except ValueError:
        return redirect("checkout:shipping")
    existing = Order.objects.filter(customer=request.user, checkout_key=key).first()
    if existing:
        return _payment_response(existing)
    cart = current_cart(request)
    draft = request.session.get(REVIEW_KEY, {})
    if (
        cart is None or draft.get("key") != str(key) or draft.get("cart") != str(cart.pk)
        or timezone.now().timestamp() - draft["created_at"] > 1800
    ):
        messages.info(request, "Review your delivery details again before paying.")
        return redirect("checkout:shipping")
    if not configured():
        messages.error(request, "Payment is temporarily unavailable.")
        return redirect("checkout:shipping")
    try:
        order = place_order(
            request.user, cart, draft["shipping"], key, draft["fingerprint"], settings.PAYMENT_MODE,
        )
    except CartError as error:
        messages.error(request, str(error))
        return redirect("cart:detail")
    request.session.pop(REVIEW_KEY, None)
    return _payment_response(order)


def _owned_order(request, reference):
    return get_object_or_404(Order, customer=request.user, pk=reference)


@login_required
@never_cache
@require_safe
def history(request):
    page = Paginator(request.user.orders.prefetch_related("payment_attempts__refund"), 15).get_page(request.GET.get("page"))
    for order in page:
        order.steps, order.stage_number = stage_steps(order), stage_number(order)
    return render(request, "orders/history.html", {"page_obj": page})


@login_required
@never_cache
@require_safe
def detail(request, reference):
    order = _owned_order(request, reference)
    attempt = order.payment_attempts.first()
    reached = stage_number(order)
    refunds = list(Refund.objects.filter(attempt__order=order).select_related("attempt"))
    return render(request, "orders/detail.html", {
        "order": order, "attempt": attempt, "payment_enabled": bool(
            configured() and attempt and attempt.mode == settings.PAYMENT_MODE
        ),
        "steps": stage_steps(order, order.delivery_events.all()),
        "new_reply": unread_by_customer(
            own_conversations(request.user).filter(topic_key=f"order:{order.pk.hex}"),
        ).exists(),
        "refunds": refunds, "refunds_done": all(refund.state == Refund.State.DONE for refund in refunds),
        "stage_note": STAGES[reached - 1].customer_note if reached else "",
    })


@login_required
@never_cache
@require_POST
def payment(request, reference):
    return _payment_response(_owned_order(request, reference))


@login_required
@never_cache
@require_POST
def retry(request, reference):
    order = _owned_order(request, reference)
    if not configured():
        messages.error(request, "Payment is temporarily unavailable.")
        return redirect(order)
    if order.open_attempt:
        _release_if_due(order.open_attempt)
    try:
        retry_order(order, settings.PAYMENT_MODE)
    except CartError as error:
        messages.error(request, str(error))
        return redirect(order)
    order.refresh_from_db(fields=["payment_state"])
    return _payment_response(order)


@login_required
@never_cache
@require_POST
def reconcile(request, reference):
    order = _owned_order(request, reference)
    attempt = order.payment_attempts.first()
    if attempt and attempt.mode == PaymentAttempt.Mode.SANDBOX:
        try:
            reconcile_attempt(attempt)
        except GatewayUnavailable:
            messages.info(request, "Payment status is temporarily unavailable. Try again shortly.")
    return redirect(order)
