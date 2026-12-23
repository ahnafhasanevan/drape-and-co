from decimal import Decimal

from django import forms

from .models import DeliveryState, PaymentAttempt, PaymentState


class ShippingForm(forms.Form):
    recipient = forms.CharField(max_length=80, widget=forms.TextInput(attrs={"autocomplete": "shipping name"}))
    phone = forms.RegexField(
        regex=r"\A(?:\+880|880|0)1[3-9][0-9]{8}\Z", label="Bangladesh mobile number", max_length=18,
        widget=forms.TextInput(attrs={"autocomplete": "shipping tel", "inputmode": "tel"}),
        error_messages={"invalid": "Enter a Bangladesh mobile number such as 01700000000."},
    )
    address = forms.CharField(
        label="Street address", max_length=150,
        widget=forms.Textarea(attrs={"rows": 3, "autocomplete": "shipping street-address"}),
    )
    city = forms.CharField(
        label="City or district", max_length=60,
        widget=forms.TextInput(attrs={"autocomplete": "shipping address-level2"}),
    )
    postcode = forms.RegexField(
        regex=r"\A[0-9]{4}\Z", label="Postcode", max_length=4,
        widget=forms.TextInput(attrs={"autocomplete": "shipping postal-code", "inputmode": "numeric"}),
        error_messages={"invalid": "Enter a four-digit Bangladesh postcode."},
    )


class RefundForm(forms.Form):
    seen = forms.CharField(widget=forms.HiddenInput)
    amount = forms.DecimalField(label="Amount refunded (৳)", min_value=Decimal("0.01"), max_digits=18, decimal_places=2)
    reference = forms.CharField(
        label="Refund reference", max_length=80, required=False,
        help_text="Leave this empty to refund through SSLCOMMERZ now. "
                  "Fill it in only if you already made the refund in the merchant panel.",
    )
    restock = forms.BooleanField(label="Put the items back on sale", required=False)
    reason = forms.CharField(max_length=200, help_text="The customer sees this on their order and in an email.")

    def __init__(self, *args, attempt, order, **kwargs):
        received = order.total if attempt.paid_amount is None else attempt.paid_amount
        in_shop = order.delivery_state in (DeliveryState.CONFIRMED, DeliveryState.PACKED)
        super().__init__(*args, prefix=str(attempt.pk), initial={
            "seen": attempt.state, "amount": received, "restock": in_shop,
        }, **kwargs)
        if attempt.paid_amount is not None:
            self.fields["amount"] = forms.DecimalField(
                label="Amount refunded (৳)", min_value=Decimal("0.01"), max_value=received,
                max_digits=18, decimal_places=2,
            )
        if attempt.mode != PaymentAttempt.Mode.SANDBOX:
            del self.fields["reference"]
        if attempt.state != PaymentState.PAID:
            del self.fields["restock"]
        elif not in_shop:
            self.fields["restock"].help_text = "The parcel has left the shop. Tick this only once it is back."
