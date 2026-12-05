from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.catalog.models import Product
from apps.orders.models import Order

from .models import Conversation
from .services import SendLimit, append_message, serves_inbox, visible_conversations


PAGE_SIZE = 40


class MessageForm(forms.Form):
    client_id = forms.UUIDField(widget=forms.HiddenInput)
    body = forms.CharField(
        label="Message", max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Write a message"}),
    )


def _cursor(request, name):
    field = forms.IntegerField(min_value=0, max_value=2 ** 63 - 1, required=False)
    try:
        return field.clean(request.GET.get(name))
    except forms.ValidationError:
        raise Http404 from None


def _conversation(request, reference):
    return get_object_or_404(visible_conversations(request.user).select_related("customer"), pk=reference)


def _render_thread(request, conversation, form):
    before = _cursor(request, "before")
    history = conversation.messages.order_by("-pk")
    if before is not None:
        history = history.filter(pk__lt=before)
    newest = list(history[:PAGE_SIZE + 1])
    entries = newest[:PAGE_SIZE][::-1]
    return render(request, "messaging/thread.html", {
        "conversation": conversation, "entries": entries, "form": form,
        "before": before, "older": entries[0].pk if len(newest) > PAGE_SIZE else None,
    })


@login_required
@never_cache
@require_safe
def inbox(request):
    conversations = visible_conversations(request.user).select_related("customer")
    page = Paginator(conversations, 20).get_page(request.GET.get("page"))
    return render(request, "messaging/inbox.html", {"page_obj": page, "staff_inbox": serves_inbox(request.user)})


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
        order = get_object_or_404(Order, customer=request.user, pk=reference)
        key, subject = f"order:{order.pk.hex}", str(order)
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
    conversation = _conversation(request, reference)
    return _render_thread(request, conversation, MessageForm(initial={"client_id": uuid4()}))


@login_required
@never_cache
@require_safe
def updates(request, reference):
    conversation = _conversation(request, reference)
    after = _cursor(request, "after") or 0
    entries = list(conversation.messages.filter(pk__gt=after)[:PAGE_SIZE + 1])
    return JsonResponse({
        "entries": [{
            "id": str(entry.pk), "body": entry.body,
            "side": "buyer" if entry.sender_id == conversation.customer_id else "support",
            "time": timezone.localtime(entry.created_at).strftime("%d %b %Y, %H:%M"),
        } for entry in entries[:PAGE_SIZE]],
        "more": len(entries) > PAGE_SIZE,
    })


@login_required
@never_cache
@require_POST
def send(request, reference):
    conversation = _conversation(request, reference)
    form = MessageForm(request.POST)
    if form.is_valid():
        try:
            append_message(conversation, request.user, **form.cleaned_data)
        except SendLimit as error:
            form.add_error("body", str(error))
        else:
            if request.headers.get("Accept") == "application/json":
                return JsonResponse({"sent": True})
            return redirect(conversation)
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"error": " ".join(str(error) for errors in form.errors.values() for error in errors)}, status=400)
    return _render_thread(request, conversation, form)
