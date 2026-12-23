from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from django.db import transaction
from django.utils.crypto import salted_hmac
from django.utils.encoding import force_str

from apps.catalog.models import Product, Variant

from .models import Cart, CartItem


DELIVERY_FEE = Decimal("60.00")
MAX_QUANTITY = 999
GUEST_CART_KEY = "guest_cart"


class CartError(ValueError):
    pass


@dataclass(frozen=True)
class QuoteLine:
    item_id: int
    variant: Variant
    quantity: int

    @property
    def total(self):
        return self.variant.price * self.quantity

    @property
    def available(self):
        return self.variant.product.active and self.variant.available >= self.quantity


@dataclass(frozen=True)
class Quote:
    lines: list[QuoteLine]

    @property
    def ready(self):
        return bool(self.lines) and all(line.available for line in self.lines)

    @property
    def subtotal(self):
        return sum((line.total for line in self.lines), Decimal("0.00"))

    @property
    def delivery_fee(self):
        return DELIVERY_FEE if self.lines else Decimal("0.00")

    @property
    def total(self):
        return self.subtotal + self.delivery_fee

    @property
    def fingerprint(self):
        values = [(line.variant.pk, line.quantity, str(line.variant.price)) for line in self.lines]
        return salted_hmac("shop.quote", force_str((self.delivery_fee, values))).hexdigest()


def current_cart(request, create=False):
    if request.user.is_authenticated:
        if not request.user.is_customer:
            return None
        if create:
            return Cart.objects.get_or_create(customer=request.user)[0]
        return Cart.objects.filter(customer=request.user).first()

    reference = request.session.get(GUEST_CART_KEY)
    if reference:
        cart = Cart.objects.filter(pk=UUID(reference), customer__isnull=True).first()
        if cart is not None:
            return cart
    if create:
        cart = Cart.objects.create()
        request.session[GUEST_CART_KEY] = str(cart.pk)
        return cart
    return None


def quote_cart(cart):
    items = cart.items.select_related("variant__product").order_by("variant_id") if cart else []
    return Quote([QuoteLine(item.pk, item.variant, item.quantity) for item in items])


def lock_variants(ids):
    # Read current catalog visibility after taking the stock locks.
    variants = list(Variant.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    products = Product.objects.in_bulk({variant.product_id for variant in variants})
    for variant in variants:
        variant.product = products[variant.product_id]
    return {variant.pk: variant for variant in variants}


def validate_quantity(variant, quantity):
    if not variant.product.active or variant.available < 1:
        raise CartError("This colour is no longer available. Remove it or choose another one.")
    if not 1 <= quantity <= min(MAX_QUANTITY, variant.available):
        raise CartError(f"Choose between 1 and {min(MAX_QUANTITY, variant.available)} units for {variant.label}.")


@transaction.atomic
def change_item(cart, quantity, *, sku=None, item_id=None):
    cart = Cart.objects.select_for_update().filter(pk=cart.pk).first()
    if cart is None:
        raise CartError("Your cart changed. Open it and try again.")
    if item_id is not None:
        item = CartItem.objects.filter(cart=cart, pk=item_id).select_related("variant__product").first()
        if item is None:
            raise CartError("This item is no longer in your cart.")
        if quantity == 0:
            item.delete()
            return
        variant = item.variant
    else:
        variant = Variant.objects.select_related("product").filter(sku=sku).first()
        if variant is None:
            raise CartError("This colour is no longer available.")
        item = CartItem.objects.filter(cart=cart, variant=variant).first()
        quantity += item.quantity if item else 0
    validate_quantity(variant, quantity)
    CartItem.objects.update_or_create(cart=cart, variant=variant, defaults={"quantity": quantity})


@transaction.atomic
def merge_guest_cart(customer, reference):
    if not reference:
        return False
    cart, _ = Cart.objects.get_or_create(customer=customer)
    guest_id = UUID(reference)
    carts = Cart.objects.select_for_update().filter(pk__in=[cart.pk, guest_id]).order_by("pk")
    guest = next((candidate for candidate in carts if candidate.pk == guest_id and candidate.customer_id is None), None)
    if guest is None:
        return False
    adjusted = False
    quantities = dict(cart.items.values_list("variant_id", "quantity"))
    for item in guest.items.select_related("variant__product"):
        existing = quantities.get(item.variant_id, 0)
        combined = existing + item.quantity
        capacity = min(MAX_QUANTITY, item.variant.available) if item.variant.product.active else 0
        quantity = max(existing, min(combined, capacity))
        adjusted |= quantity != combined
        if quantity > existing:
            CartItem.objects.update_or_create(
                cart=cart, variant=item.variant, defaults={"quantity": quantity}
            )
    guest.delete()
    return adjusted
