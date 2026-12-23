from django.contrib import messages
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .services import GUEST_CART_KEY, merge_guest_cart


@receiver(user_logged_in)
def import_guest_cart(sender, request, user, **kwargs):
    if not user.is_customer:
        return
    reference = request.session.get(GUEST_CART_KEY)
    if reference:
        adjusted = merge_guest_cart(user, reference)
        request.session.pop(GUEST_CART_KEY, None)
        if adjusted:
            messages.info(request, "Some guest cart quantities changed to reflect current stock.")
