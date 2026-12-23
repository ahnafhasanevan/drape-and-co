import json
import logging
from decimal import Decimal, InvalidOperation
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.conf import settings
from django.urls import reverse

from apps.orders.models import PaymentAttempt, PaymentState
from apps.orders.services import SETTLED, claim_gateway_start, record_payment


logger = logging.getLogger(__name__)
SANDBOX = "https://sandbox.sslcommerz.com"
VALID = {"VALID", "VALIDATED"}
TERMINAL_FAILURE = {"FAILED", "CANCELLED", "EXPIRED"}


class GatewayUnavailable(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def configured():
    if settings.PAYMENT_MODE == PaymentAttempt.Mode.SIMULATOR:
        return True
    if settings.PAYMENT_MODE != PaymentAttempt.Mode.SANDBOX:
        return False
    try:
        callback = urlsplit(settings.SSL_CALLBACK_ORIGIN)
        return bool(
            settings.SSL_STORE_ID and settings.SSL_STORE_PASSWORD
            and callback.scheme == "https" and callback.hostname and callback.netloc
            and not (callback.username or callback.password or callback.path or callback.query or callback.fragment)
        )
    except ValueError:
        return False


def _request(path, fields, *, post=False):
    parameters = urlencode({
        **fields,
        "store_id": settings.SSL_STORE_ID,
        "store_passwd": settings.SSL_STORE_PASSWORD,
        "format": "json",
    })
    req = Request(SANDBOX + path, data=parameters.encode()) if post else Request(f"{SANDBOX}{path}?{parameters}")
    try:
        with build_opener(NoRedirect).open(req, timeout=8) as response:
            payload = json.loads(response.read(512 * 1024))
    except (URLError, OSError, ValueError):
        raise GatewayUnavailable from None
    if not isinstance(payload, dict):
        raise GatewayUnavailable
    return payload


def start_sandbox(attempt):
    if not configured() or not claim_gateway_start(attempt):
        return
    order = attempt.order
    callback = settings.SSL_CALLBACK_ORIGIN
    return_url = callback + reverse("payments:return")
    fields = {
        "tran_id": attempt.transaction_id,
        "total_amount": str(order.total),
        "currency": order.currency,
        "success_url": return_url,
        "fail_url": return_url,
        "cancel_url": return_url,
        "ipn_url": callback + reverse("payments:ipn"),
        "cus_name": order.recipient[:50],
        "cus_email": order.customer.email,
        "cus_phone": order.phone,
        "cus_add1": order.address[:50],
        "cus_add2": order.address[50:100],
        "cus_city": order.city[:50],
        "cus_state": order.city[:50],
        "cus_postcode": order.postcode,
        "cus_country": "Bangladesh",
        # SSLCOMMERZ refuses a session with a shipping method and no delivery address.
        "shipping_method": "Courier",
        "ship_name": order.recipient[:50],
        "ship_add1": order.address[:50],
        "ship_add2": order.address[50:100],
        "ship_city": order.city[:50],
        "ship_state": order.city[:50],
        "ship_postcode": order.postcode,
        "ship_country": "Bangladesh",
        "num_of_item": order.lines.count(),
        "product_name": "Drape & Co. lungis",
        "product_category": "Clothing",
        "product_profile": "physical-goods",
    }
    try:
        response = _request("/gwprocess/v4/api.php", fields, post=True)
        if response.get("status") == "FAILED":
            # No payment page exists, so this is a shop problem and not a declined payment.
            reason = str(response.get("failedreason") or "no reason given")[:200]
            logger.error("SSLCOMMERZ refused to open a payment for %s: %s", order, reason)
            record_payment(attempt, PaymentState.FAILED, {
                "review_note": f"SSLCOMMERZ refused to open this payment: {reason}",
            })
            return
        url = response.get("GatewayPageURL", "")
        if not isinstance(url, str):
            raise GatewayUnavailable
        location = urlsplit(url)
        if response.get("status") != "SUCCESS" or location.scheme != "https" or location.netloc != "sandbox.sslcommerz.com":
            raise GatewayUnavailable
        if len(url) > 1000 or any(char.isspace() or ord(char) < 32 for char in url):
            raise GatewayUnavailable
        PaymentAttempt.objects.filter(pk=attempt.pk, state=PaymentState.PENDING).update(gateway_url=url)
    except (GatewayUnavailable, ValueError):
        logger.warning("SSLCOMMERZ session state is unknown for attempt %s", attempt.pk)


def _validated_result(attempt, val_id):
    details = _request("/validator/api/validationserverAPI.php", {"val_id": val_id, "v": 1})
    if details.get("tran_id") != attempt.transaction_id or details.get("status") not in VALID:
        return PaymentState.PENDING, {}
    order, notes = attempt.order, []
    reference = "".join(char for char in str(details.get("bank_tran_id") or "") if char.isprintable())
    evidence = {"gateway_reference": reference[:80], "paid_amount": None}
    if details.get("currency") != order.currency or details.get("currency_type") != order.currency:
        notes.append("SSLCOMMERZ reported another currency.")
    try:
        amount = Decimal(str(details["amount"]))
        matches = amount == order.total and Decimal(str(details["currency_amount"])) == order.total
        if not notes and 0 <= amount < 10 ** 15:
            evidence["paid_amount"] = amount.quantize(Decimal("0.01"))
        if not matches:
            notes.append("The amount SSLCOMMERZ reported does not match the order total.")
    except (KeyError, InvalidOperation):
        notes.append("SSLCOMMERZ did not report a usable amount.")
    if str(details.get("risk_level")) != "0":
        notes.append("SSLCOMMERZ marked the payment as risky.")
    evidence["review_note"] = " ".join(notes)
    return PaymentState.REVIEW if notes else PaymentState.PAID, evidence


def reconcile_attempt(attempt, val_id=""):
    """Record what SSLCOMMERZ knows. Returns whether it reports a payment for this attempt."""
    if attempt.mode != PaymentAttempt.Mode.SANDBOX or not configured():
        raise GatewayUnavailable
    if attempt.state in SETTLED:
        return True
    reported, evidence = bool(val_id), {}
    if val_id:
        result, evidence = _validated_result(attempt, val_id)
    else:
        details = _request(
            "/validator/api/merchantTransIDvalidationAPI.php", {"tran_id": attempt.transaction_id, "v": 1},
        )
        elements = details.get("element")
        if not elements and str(details.get("no_of_trans_found")) == "0":
            elements = []  # The customer never tried to pay.
        if details.get("APIConnect") != "DONE" or not isinstance(elements, list):
            raise GatewayUnavailable
        rows = [
            row for row in elements
            if isinstance(row, dict) and row.get("tran_id") == attempt.transaction_id
        ]
        validated_ids = {row.get("val_id") for row in rows if row.get("status") in VALID and isinstance(row.get("val_id"), str)}
        validated_ids.discard("")
        reported = any(row.get("status") in VALID for row in rows)
        if len(validated_ids) > 1:
            result = PaymentState.REVIEW
            evidence = {"review_note": f"SSLCOMMERZ reports {len(validated_ids)} payments for this transaction."}
        elif validated_ids:
            result, evidence = _validated_result(attempt, validated_ids.pop())
        elif rows and all(row.get("status") in TERMINAL_FAILURE for row in rows):
            result = PaymentState.FAILED
        else:
            result = PaymentState.PENDING
    record_payment(attempt, result, evidence)
    return reported


def request_refund(refund):
    """Returns (accepted, reference, reason). SSLCOMMERZ processes an accepted refund later."""
    if not configured():
        return False, "", "SSLCOMMERZ is not set up in this shop."
    attempt = refund.attempt
    details = _request("/validator/api/merchantTransIDvalidationAPI.php", {
        "bank_tran_id": attempt.gateway_reference, "refund_trans_id": f"R{attempt.transaction_id}",
        "refund_amount": f"{refund.amount:.2f}", "refund_remarks": refund.reason,
        "refe_id": attempt.order.reference, "v": 1,
    })
    reference = str(details.get("refund_ref_id") or "")[:50]
    if details.get("APIConnect") == "DONE" and details.get("status") in ("success", "processing") and reference:
        return True, reference, ""
    return False, "", str(details.get("errorReason") or details.get("APIConnect") or "no reason given")[:200]


def refund_status(reference):
    """Returns SSLCOMMERZ's word for a refund: processing, refunded or cancelled."""
    if not configured():
        raise GatewayUnavailable
    details = _request("/validator/api/merchantTransIDvalidationAPI.php", {"refund_ref_id": reference, "v": 1})
    if details.get("APIConnect") != "DONE" or details.get("refund_ref_id") != reference:
        raise GatewayUnavailable
    return details.get("status")
