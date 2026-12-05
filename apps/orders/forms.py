from django import forms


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
