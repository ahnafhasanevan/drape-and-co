from io import StringIO
from uuid import uuid4

from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse

from config.asgi import application

from .models import Conversation


@override_settings(CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}})
class ConversationTests(TransactionTestCase):
    def test_two_browsers_receive_saved_messages_and_third_user_is_denied(self):
        call_command("seed_demo", stdout=StringIO())
        users = get_user_model().objects
        buyer = users.create_user("buyer", "buyer@example.test")
        seller = users.create_user("support", "support@example.test")
        stranger = users.create_user("stranger", "stranger@example.test")
        call_command("setup_shop_roles", seller=seller.username, stdout=StringIO())
        buyer_browser, staff_browser, stranger_browser = Client(), Client(), Client()
        for browser, user in zip((buyer_browser, staff_browser, stranger_browser), (buyer, seller, stranger), strict=True):
            browser.force_login(user)

        start = reverse("messaging:start")
        for _ in range(2):
            reply = buyer_browser.post(start, {"product": "indigo-check"}, secure=True)
            self.assertEqual(reply.status_code, 302)
        conversation = Conversation.objects.get()
        self.assertContains(staff_browser.get(reverse("messaging:inbox"), secure=True), conversation.subject)
        self.assertEqual(stranger_browser.get(conversation.get_absolute_url(), secure=True).status_code, 404)
        send = reverse("messaging:send", args=[conversation.pk])
        updates = reverse("messaging:updates", args=[conversation.pk])
        self.assertEqual(stranger_browser.post(send, {"body": "spam"}, secure=True).status_code, 404)
        self.assertEqual(stranger_browser.get(updates, secure=True).status_code, 404)

        def socket(browser, origin=b"https://localhost"):
            session = browser.cookies["sessionid"].value.encode()
            return WebsocketCommunicator(
                application,
                f"/ws/messages/{conversation.pk}/",
                headers=[(b"origin", origin), (b"cookie", b"sessionid=" + session)],
            )

        async def exercise():
            buyer_socket, staff_socket = socket(buyer_browser), socket(staff_browser)
            outside_socket = socket(stranger_browser)
            invalid_origin = socket(buyer_browser, b"https://example.test")
            self.assertFalse((await outside_socket.connect())[0])
            await outside_socket.disconnect()
            self.assertFalse((await invalid_origin.connect())[0])
            await invalid_origin.disconnect()
            self.assertTrue((await buyer_socket.connect())[0])
            self.assertTrue((await staff_socket.connect())[0])
            try:
                for browser, text in ((buyer_browser, "Is the indigo in stock?"), (staff_browser, "Yes, it is.")):
                    identifier = uuid4()
                    result = await sync_to_async(browser.post)(
                        send, {"client_id": identifier, "body": text}, secure=True, HTTP_ACCEPT="application/json",
                    )
                    self.assertEqual(result.status_code, 200)
                    for subscriber in (buyer_socket, staff_socket):
                        self.assertEqual(await subscriber.receive_json_from(timeout=2), {"updated": True})
                    repeated = await sync_to_async(browser.post)(
                        send, {"client_id": identifier, "body": text}, secure=True, HTTP_ACCEPT="application/json",
                    )
                    self.assertEqual(repeated.status_code, 200)
            finally:
                await buyer_socket.disconnect()
                await staff_socket.disconnect()

        async_to_sync(exercise)()
        last_seen = conversation.messages.first()
        buyer_payload = buyer_browser.get(updates, {"after": last_seen.pk}, secure=True).json()
        self.assertEqual([entry["body"] for entry in buyer_payload["entries"]], ["Yes, it is."])
        self.assertEqual(conversation.messages.count(), 2)
