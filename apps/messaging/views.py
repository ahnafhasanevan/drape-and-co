"""The customer end of messaging. Staff read and answer customers in the admin panel (admin.py)."""
from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.catalog.models import Product
from apps.orders.models import Order

from .models import Conversation
from .services import (
    order_conversation, own_conversations, serves_inbox, unread_by_customer, with_latest_message, with_unread,
)
from .threads import blank_form, submit_message, thread_context, updates_response


def _conversation(request, reference):
    return get_object_or_404(own_conversations(request.user).select_related("customer"), pk=reference)


def _render_thread(request, conversation, form):
    return render(request, "messaging/thread.html", thread_context(request, conversation, form, shop_side=False))


@login_required
@never_cache
@require_safe
def inbox(request):
    conversations = with_unread(with_latest_message(own_conversations(request.user)))
    page = Paginator(conversations, 20).get_page(request.GET.get("page"))
    return render(request, "messaging/inbox.html", {"page_obj": page, "serves_inbox": serves_inbox(request.user)})


@login_required
@never_cache
@require_safe
def unread(request):
    return JsonResponse({"count": unread_by_customer(own_conversations(request.user)).count()})


@login_required
@never_cache
@require_POST
def start(request):
    product_slug = request.POST.get("product")
    order_ref = request.POST.get("order")
    if product_slug and len(product_slug) <= 120:
        product = get_object_or_404(Product, active=True, slug=product_slug)
        key, subject = f"product:{product.pk}", product.name
    elif order_ref:
        try:
            reference = forms.UUIDField().clean(order_ref)
        except forms.ValidationError:
            raise Http404 from None
        return redirect(order_conversation(get_object_or_404(Order, customer=request.user, pk=reference)))
    elif not product_slug:
        key, subject = "general", "Shop support"
    else:
        raise Http404
    conversation, _ = Conversation.objects.get_or_create(
        customer=request.user, topic_key=key, defaults={"subject": subject}
    )
    return redirect(conversation)


@login_required
@never_cache
@require_safe
def thread(request, reference):
    if serves_inbox(request.user) and not own_conversations(request.user).filter(pk=reference).exists():
        # Older bookmarks opened customer threads here.
        return redirect("admin:messaging_conversation_change", reference)
    return _render_thread(request, _conversation(request, reference), blank_form())


@login_required
@never_cache
@require_safe
def updates(request, reference):
    return updates_response(request, _conversation(request, reference), shop_side=False)


@login_required
@never_cache
@require_POST
def send(request, reference):
    conversation = _conversation(request, reference)
    form, sent, response = submit_message(request, conversation, shop_side=False)
    if response:
        return response
    return redirect(conversation) if sent else _render_thread(request, conversation, form)
