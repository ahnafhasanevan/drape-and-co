from io import StringIO
from uuid import uuid4

from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse

from apps.orders.models import Order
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
        admin_inbox = reverse("admin:messaging_conversation_changelist")
        admin_thread = reverse("admin:messaging_conversation_change", args=[conversation.pk])
        # A thread without a message has nothing for the shop to answer.
        self.assertEqual(staff_browser.get(admin_inbox, secure=True).context["cl"].result_count, 0)
        self.assertEqual(stranger_browser.get(conversation.get_absolute_url(), secure=True).status_code, 404)
        send = reverse("messaging:send", args=[conversation.pk])
        updates = reverse("messaging:updates", args=[conversation.pk])
        self.assertEqual(stranger_browser.post(send, {"body": "spam"}, secure=True).status_code, 404)
        self.assertEqual(stranger_browser.get(updates, secure=True).status_code, 404)
        # Staff answer in the admin panel. The storefront accepts messages from the customer alone.
        self.assertRedirects(
            staff_browser.get(conversation.get_absolute_url(), secure=True), admin_thread, fetch_redirect_response=False,
        )
        self.assertEqual(staff_browser.post(send, {"body": "wrong end"}, secure=True).status_code, 404)
        for browser in (buyer_browser, stranger_browser):
            self.assertEqual(browser.get(admin_thread, secure=True).status_code, 302)
            self.assertEqual(browser.post(admin_thread, {"body": "spam"}, secure=True).status_code, 302)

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
                for browser, url, text in (
                    (buyer_browser, send, "Is the indigo in stock?"), (staff_browser, admin_thread, "Yes, it is."),
                ):
                    identifier = uuid4()
                    result = await sync_to_async(browser.post)(
                        url, {"client_id": identifier, "body": text}, secure=True, HTTP_ACCEPT="application/json",
                    )
                    self.assertEqual(result.status_code, 200)
                    for subscriber in (buyer_socket, staff_socket):
                        self.assertEqual(await subscriber.receive_json_from(timeout=2), {"updated": True})
                    repeated = await sync_to_async(browser.post)(
                        url, {"client_id": identifier, "body": text}, secure=True, HTTP_ACCEPT="application/json",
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
        staff_updates = reverse("admin:messaging_conversation_updates", args=[conversation.pk])
        for browser, url, authors in (
            (buyer_browser, updates, [("You", True), ("Shop support", False)]),
            (staff_browser, staff_updates, [("buyer", False), ("You", True)]),
        ):
            entries = browser.get(url, secure=True).json()["entries"]
            self.assertEqual([(entry["author"], entry["own"]) for entry in entries], authors)
        self.assertEqual(stranger_browser.get(staff_updates, secure=True).status_code, 302)
        self.assertContains(buyer_browser.get(reverse("messaging:inbox"), secure=True), "Yes, it is.")
        self.assertNotContains(staff_browser.get(reverse("messaging:inbox"), secure=True), conversation.subject)

    def test_one_account_can_ask_as_a_shopper_and_answer_as_the_shop(self):
        owner = get_user_model().objects.create_superuser("owner", "owner@example.test")
        browser = Client()
        browser.force_login(owner)
        browser.post(reverse("messaging:start"), secure=True)
        conversation = Conversation.objects.get()
        admin_inbox = reverse("admin:messaging_conversation_changelist")
        admin_thread = reverse("admin:messaging_conversation_change", args=[conversation.pk])
        send = reverse("messaging:send", args=[conversation.pk])
        browser.post(send, {"client_id": uuid4(), "body": "Question"}, secure=True)
        self.assertContains(browser.get(admin_inbox, {"reply": "needed"}, secure=True), "Question")
        self.assertEqual(browser.get(reverse("admin:index"), secure=True).context["waiting_messages"], 1)
        replied = browser.post(admin_thread, {"client_id": uuid4(), "body": "Answer"}, secure=True)
        self.assertRedirects(replied, admin_thread, fetch_redirect_response=False)
        self.assertEqual(list(conversation.messages.values_list("body", "from_shop")), [("Question", False), ("Answer", True)])
        self.assertEqual(browser.get(admin_inbox, {"reply": "needed"}, secure=True).context["cl"].result_count, 0)
        self.assertEqual(browser.get(reverse("admin:index"), secure=True).context["waiting_messages"], 0)

    def test_shop_can_write_first_about_an_order(self):
        users = get_user_model().objects
        buyer = users.create_user("buyer", "buyer@example.test")
        seller = users.create_user("support", "support@example.test")
        call_command("setup_shop_roles", seller=seller.username, stdout=StringIO())
        order = Order.objects.create(
            customer=buyer, checkout_key=uuid4(), recipient="Buyer", phone="01700000000", address="Road 1",
            city="Dhaka", postcode="1205", subtotal=750, delivery_fee=60, total=810,
        )
        opened = reverse("admin:messaging_conversation_order", args=[order.pk])
        buyer_browser, staff_browser = Client(), Client()
        buyer_browser.force_login(buyer)
        staff_browser.force_login(seller)
        self.assertEqual(buyer_browser.post(opened, secure=True).status_code, 302)
        self.assertFalse(Conversation.objects.exists())
        thread = staff_browser.post(opened, secure=True)
        conversation = Conversation.objects.get()
        self.assertEqual((conversation.customer, conversation.subject), (buyer, str(order)))
        self.assertContains(
            staff_browser.get(thread.url, secure=True), reverse("admin:orders_order_change", args=[order.pk]),
        )
        staff_browser.post(thread.url, {"client_id": uuid4(), "body": "Your parcel is packed."}, secure=True)
        self.assertContains(buyer_browser.get(reverse("messaging:inbox"), secure=True), "Your parcel is packed.")
        # The buyer's own button continues the same thread.
        buyer_browser.post(reverse("messaging:start"), {"order": order.pk}, secure=True)
        self.assertEqual(Conversation.objects.count(), 1)
