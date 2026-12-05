from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST, require_safe

from .services import MAX_QUANTITY, CartError, change_item, current_cart, quote_cart


class QuantityForm(forms.Form):
    quantity = forms.IntegerField(min_value=1, max_value=MAX_QUANTITY)


@require_safe
def detail(request):
    return render(request, "cart/detail.html", {"quote": quote_cart(current_cart(request))})


@require_POST
def add(request):
    form = QuantityForm(request.POST)
    sku = request.POST.get("sku", "")
    if not form.is_valid() or not sku or len(sku) > 60:
        messages.error(request, "Choose a valid colour and quantity.")
        return redirect("cart:detail")
    try:
        change_item(current_cart(request, create=True), form.cleaned_data["quantity"], sku=sku)
    except CartError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Added to your cart.")
    return redirect("cart:detail")


@require_POST
def update(request, item_id):
    cart = current_cart(request)
    form = QuantityForm(request.POST)
    if cart and form.is_valid():
        try:
            change_item(cart, form.cleaned_data["quantity"], item_id=item_id)
        except CartError as error:
            messages.error(request, str(error))
    else:
        messages.error(request, "Choose a valid quantity for an item in your cart.")
    return redirect("cart:detail")


@require_POST
def remove(request, item_id):
    cart = current_cart(request)
    if cart:
        try:
            change_item(cart, 0, item_id=item_id)
        except CartError as error:
            messages.error(request, str(error))
    return redirect("cart:detail")
