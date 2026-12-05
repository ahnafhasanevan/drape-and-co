from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from .models import Conversation, Message


def serves_inbox(user):
    return user.is_staff and user.has_perm("messaging.view_conversation")


def visible_conversations(user):
    if not user.is_authenticated or not user.is_active:
        return Conversation.objects.none()
    if serves_inbox(user):
        return Conversation.objects.all()
    return Conversation.objects.filter(customer=user)


def thread_group(reference):
    return f"support.{reference.hex}"


class SendLimit(ValueError):
    pass


@transaction.atomic
def append_message(conversation, sender, client_id, body):
    if not visible_conversations(sender).filter(pk=conversation.pk).exists():
        raise PermissionDenied
    conversation = Conversation.objects.select_for_update().get(pk=conversation.pk)
    previous = conversation.messages.filter(sender=sender, client_id=client_id).first()
    if previous:
        return previous

    recent = timezone.now() - timedelta(seconds=10)
    if conversation.messages.filter(sender=sender, created_at__gte=recent).count() >= 10:
        raise SendLimit("Please wait a few seconds before sending another message.")

    message = Message.objects.create(conversation=conversation, sender=sender, client_id=client_id, body=body)
    conversation.save(update_fields=["updated_at"])
    transaction.on_commit(
        lambda: async_to_sync(get_channel_layer().group_send)(
            thread_group(conversation.pk), {"type": "thread.updated"},
        ),
        robust=True,
    )
    return message
