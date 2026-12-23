from uuid import uuid4

from django.conf import settings
from django.db import models
from django.urls import reverse


class Conversation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations")
    topic_key = models.CharField(max_length=50)
    subject = models.CharField(max_length=140)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)
    # The newest message the customer has had on screen. Later shop messages count as unread.
    customer_read_id = models.BigIntegerField(default=0, editable=False)

    class Meta:
        verbose_name = "customer conversation"
        verbose_name_plural = "customer messages"
        ordering = ["-updated_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["customer", "topic_key"], name="messaging_unique_topic")]
        indexes = [models.Index(fields=["customer", "-updated_at"])]

    def __str__(self):
        return self.subject

    def get_absolute_url(self):
        return reverse("messaging:thread", args=[self.pk])


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    # Set by the end that sent it. A staff account can also shop, so the sender alone cannot tell.
    from_shop = models.BooleanField(default=False)
    client_id = models.UUIDField()
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["conversation", "sender", "client_id"], name="messaging_unique_send"),
        ]
        indexes = [models.Index(fields=["conversation", "id"])]
