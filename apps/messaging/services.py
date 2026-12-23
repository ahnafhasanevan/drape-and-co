from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, OuterRef, Subquery
from django.utils import timezone

from .models import Conversation, Message


def serves_inbox(user):
    return user.is_active and user.is_staff and user.has_perm("messaging.view_conversation")


def own_conversations(user):
    """The customer end. Staff see only what they asked as shoppers."""
    if not user.is_authenticated or not user.is_active:
        return Conversation.objects.none()
    return Conversation.objects.filter(customer=user)


def visible_conversations(user):
    """Every thread the user may follow live, from either end."""
    if user.is_authenticated and serves_inbox(user):
        return Conversation.objects.all()
    return own_conversations(user)


def with_latest_message(conversations):
    """Add a preview of the last message. Threads opened without a message stay out of both inboxes."""
    latest = Message.objects.filter(conversation=OuterRef("pk")).order_by("-pk")
    return conversations.annotate(
        latest_body=Subquery(latest.values("body")[:1]), latest_from_shop=Subquery(latest.values("from_shop")[:1]),
    ).filter(latest_from_shop__isnull=False)


def awaiting_reply(conversations):
    return with_latest_message(conversations).filter(latest_from_shop=False)


def with_unread(conversations):
    """Mark the threads where the shop wrote something the customer has not seen."""
    return conversations.annotate(unread=Exists(Message.objects.filter(
        conversation=OuterRef("pk"), from_shop=True, pk__gt=OuterRef("customer_read_id"),
    )))


def unread_by_customer(conversations):
    return with_unread(conversations).filter(unread=True)


def mark_read(conversation, message_id):
    # update() leaves updated_at alone, so reading a thread does not move it up the inbox.
    if message_id > conversation.customer_read_id:
        Conversation.objects.filter(pk=conversation.pk, customer_read_id__lt=message_id).update(customer_read_id=message_id)


def order_conversation(order):
    return Conversation.objects.get_or_create(
        customer=order.customer, topic_key=f"order:{order.pk.hex}", defaults={"subject": str(order)},
    )[0]


def thread_group(reference):
    return f"support.{reference.hex}"


class SendLimit(ValueError):
    pass


@transaction.atomic
def append_message(conversation, sender, client_id, body, *, from_shop=False):
    allowed = serves_inbox(sender) if from_shop else own_conversations(sender).filter(pk=conversation.pk).exists()
    if not allowed:
        raise PermissionDenied
    conversation = Conversation.objects.select_for_update().get(pk=conversation.pk)
    previous = conversation.messages.filter(sender=sender, client_id=client_id).first()
    if previous:
        return previous

    recent = timezone.now() - timedelta(seconds=10)
    if conversation.messages.filter(sender=sender, created_at__gte=recent).count() >= 10:
        raise SendLimit("Please wait a few seconds before sending another message.")

    message = Message.objects.create(
        conversation=conversation, sender=sender, client_id=client_id, body=body, from_shop=from_shop,
    )
    conversation.save(update_fields=["updated_at"])
    transaction.on_commit(
        lambda: async_to_sync(get_channel_layer().group_send)(
            thread_group(conversation.pk), {"type": "thread.updated"},
        ),
        robust=True,
    )
    return message
