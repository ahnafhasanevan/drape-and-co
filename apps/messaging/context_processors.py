from functools import cache

from .services import awaiting_reply, own_conversations, serves_inbox, unread_by_customer
from .models import Conversation


def message_counters(request):
    """Counters for the menus at both ends. Templates that show neither run no query."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {
        "unread_messages": cache(lambda: unread_by_customer(own_conversations(user)).count()),
        "answers_messages": cache(lambda: serves_inbox(user)),
        "messages_to_answer": cache(lambda: awaiting_reply(Conversation.objects.all()).count() if serves_inbox(user) else 0),
    }
