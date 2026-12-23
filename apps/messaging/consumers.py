from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .models import Conversation
from .services import own_conversations, serves_inbox, thread_group


class ConversationConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        reference = self.scope["url_route"]["kwargs"]["reference"]
        if not await self.can_view(reference):
            await self.close(code=4404)
            return
        self.group = thread_group(reference)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None, **kwargs):
        # The socket carries updates. CSRF-protected HTTP handles message writes.
        await self.close(code=4405)

    async def thread_updated(self, event):
        await self.send_json({"updated": True})

    @database_sync_to_async
    def can_view(self, reference):
        user = self.scope["user"]
        if self.scope["url_route"]["kwargs"]["shop_side"]:
            return serves_inbox(user) and Conversation.objects.filter(pk=reference).exists()
        return own_conversations(user).filter(pk=reference).exists()
