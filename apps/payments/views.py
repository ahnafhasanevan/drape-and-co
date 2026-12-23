from base64 import b32decode
from uuid import UUID

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from apps.orders.models import PaymentAttempt, PaymentState
from apps.orders.services import record_payment

from .gateway import GatewayUnavailable, configured, reconcile_attempt


def _callback_attempt(request):
    if settings.PAYMENT_MODE != PaymentAttempt.Mode.SANDBOX or not configured():
        raise Http404
    data = request.POST if request.method == "POST" else request.GET
    transaction_id = data.get("tran_id", "")
    if len(transaction_id) != 26:
        raise Http404
    try:
        reference = UUID(bytes=b32decode(transaction_id + "======"))
    except ValueError:
        raise Http404 from None
    return get_object_or_404(PaymentAttempt.objects.select_related("order"), pk=reference, mode=PaymentAttempt.Mode.SANDBOX)


def _validate(request, attempt):
    data = request.POST if request.method == "POST" else request.GET
    val_id = data.get("val_id", "")
    if len(val_id) > 50:
        raise Http404
    reconcile_attempt(attempt, val_id)


@csrf_exempt
@require_POST
def ipn(request):
    attempt = _callback_attempt(request)
    try:
        _validate(request, attempt)
    except GatewayUnavailable:
        return HttpResponse("Validation is temporarily unavailable.", status=503)
    return HttpResponse("OK", content_type="text/plain")


@csrf_exempt
@require_http_methods(["GET", "POST"])
@never_cache
def return_from_gateway(request):
    attempt = _callback_attempt(request)
    # Browser navigation only locates the order. A POST or separate reconciliation
    # checks the outcome with SSLCOMMERZ before recording payment.
    if request.method == "POST":
        try:
            _validate(request, attempt)
        except GatewayUnavailable:
            pass
    return HttpResponse(status=303, headers={"Location": "https://localhost" + attempt.order.get_absolute_url()})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def simulate(request, attempt_id):
    if (
        settings.PAYMENT_MODE != PaymentAttempt.Mode.SIMULATOR or not request.is_secure()
        or request.get_host().split(":")[0] not in {"localhost", "127.0.0.1", "testserver"}
    ):
        raise Http404
    attempt = get_object_or_404(
        PaymentAttempt.objects.select_related("order"),
        pk=attempt_id, mode=PaymentAttempt.Mode.SIMULATOR, order__customer=request.user,
    )
    if attempt.state != PaymentState.PENDING:
        return redirect(attempt.order)
    if request.method == "POST":
        result = {
            "success": PaymentState.PAID, "cancel": PaymentState.FAILED, "review": PaymentState.REVIEW,
        }.get(request.POST.get("outcome"))
        if result is None:
            return HttpResponse("Choose a simulated result.", status=400)
        paid = {} if result == PaymentState.FAILED else {"paid_amount": attempt.order.total}
        if result == PaymentState.REVIEW:
            paid["review_note"] = "Simulated risk flag."
        record_payment(attempt, result, paid)
        return redirect(attempt.order)
    return render(request, "orders/simulate.html", {"order": attempt.order, "attempt": attempt})
