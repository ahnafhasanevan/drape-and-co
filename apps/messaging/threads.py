"""One chat thread, shown to the customer in the storefront and to staff in the admin panel."""
from uuid import uuid4

from django import forms
from django.http import Http404, JsonResponse
from django.utils import timezone

from .services import SendLimit, append_message, mark_read


PAGE_SIZE = 40


class MessageForm(forms.Form):
    client_id = forms.UUIDField(widget=forms.HiddenInput)
    body = forms.CharField(
        label="Message", max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Write a message"}),
    )


def blank_form():
    return MessageForm(initial={"client_id": uuid4()})


def _cursor(request, name):
    field = forms.IntegerField(min_value=0, max_value=2 ** 63 - 1, required=False)
    try:
        return field.clean(request.GET.get(name))
    except forms.ValidationError:
        raise Http404 from None


def _entry(message, conversation, viewer, shop_side):
    """Describe a message from the viewer's end, so each side reads its own messages as “You”."""
    if message.from_shop:
        author = "Shop support" if not shop_side else "You" if message.sender_id == viewer.pk else message.sender.username
    else:
        author = conversation.customer.username if shop_side else "You"
    sent = timezone.localtime(message.created_at)
    return {
        "id": str(message.pk), "body": message.body, "own": message.from_shop == shop_side,
        "author": author, "time": sent.strftime("%d %b %Y, %H:%M"), "sent": sent.isoformat(),
    }


def thread_context(request, conversation, form, *, shop_side):
    before = _cursor(request, "before")
    history = conversation.messages.select_related("sender").order_by("-pk")
    if before is not None:
        history = history.filter(pk__lt=before)
    newest = list(history[:PAGE_SIZE + 1])
    entries = [_entry(message, conversation, request.user, shop_side) for message in newest[:PAGE_SIZE][::-1]]
    if entries and before is None and not shop_side:
        mark_read(conversation, newest[0].pk)
    return {
        "conversation": conversation, "entries": entries, "form": form,
        "before": before, "older": entries[0]["id"] if len(newest) > PAGE_SIZE else None,
    }


def updates_response(request, conversation, *, shop_side):
    after = _cursor(request, "after") or 0
    messages = list(conversation.messages.select_related("sender").filter(pk__gt=after)[:PAGE_SIZE + 1])
    # A chat left open in a background tab receives messages that nobody has read yet.
    if not shop_side and request.GET.get("seen") == "1":
        if messages:
            mark_read(conversation, messages[:PAGE_SIZE][-1].pk)
        elif after > conversation.customer_read_id:
            # The cursor comes from the browser, so only a message that exists counts.
            shown = conversation.messages.filter(pk__lte=after).order_by("-pk").first()
            mark_read(conversation, shown.pk if shown else 0)
    return JsonResponse({
        "entries": [_entry(message, conversation, request.user, shop_side) for message in messages[:PAGE_SIZE]],
        "more": len(messages) > PAGE_SIZE,
    })


def submit_message(request, conversation, *, shop_side):
    """Save a posted message. Returns the form, whether it was sent, and a JSON response when asked for one."""
    form = MessageForm(request.POST)
    sent = False
    if form.is_valid():
        try:
            append_message(conversation, request.user, **form.cleaned_data, from_shop=shop_side)
        except SendLimit as error:
            form.add_error("body", str(error))
        else:
            sent = True
    response = None
    if request.headers.get("Accept") == "application/json":
        if sent:
            response = JsonResponse({"sent": True})
        else:
            errors = " ".join(str(error) for errors in form.errors.values() for error in errors)
            response = JsonResponse({"error": errors}, status=400)
    return form, sent, response
