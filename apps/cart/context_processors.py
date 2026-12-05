from django.db.models import Sum

from .services import current_cart


def cart_badge(request):
    cart = current_cart(request)
    return {"cart_quantity": cart.items.aggregate(total=Sum("quantity", default=0))["total"] if cart else 0}
