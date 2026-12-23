from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import StringIO
from threading import Barrier
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from apps.cart.models import Cart, CartItem
from apps.cart.services import CartError, quote_cart
from apps.catalog.models import Variant
from apps.payments.gateway import GatewayUnavailable, start_sandbox

from .models import DeliveryState, Order, PaymentAttempt, PaymentState
from .services import advance_delivery, place_order


SHIPPING = {
    "recipient": "Fictional Shopper", "phone": "01700000000",
    "address": "House 10, Demo Road", "city": "Dhaka", "postcode": "1205",
}


@override_settings(PAYMENT_MODE="simulator")
class ShoppingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        users = get_user_model().objects
        cls.customer = users.create_user("shopper", "shopper@example.test")
        cls.other = users.create_user("other", "other@example.test")
        cls.seller = users.create_user("seller", "seller@example.test")
        call_command("setup_shop_roles", seller="seller", stdout=StringIO())

    def add(self, quantity=2):
        return self.client.post(reverse("cart:add"), {"sku": "DRP-001-IND", "quantity": quantity}, secure=True)

    def review(self):
        self.add()
        return self.client.post(reverse("checkout:review"), SHIPPING, secure=True)

    def place(self):
        self.client.force_login(self.customer)
        review = self.review()
        key = review.context["draft"]["key"]
        payment = self.client.post(reverse("checkout:pay"), {"key": key}, secure=True)
        return Order.objects.get(customer=self.customer), payment, key

    def test_guest_quantity_totals_remove_and_login_merge(self):
        self.assertEqual(self.add().status_code, 302)
        cart_page = self.client.get(reverse("cart:detail"), secure=True)
        quote = cart_page.context["quote"]
        self.assertEqual(cart_page.context["cart_quantity"], 2)
        self.assertEqual(quote.total, Decimal("1560.00"))
        item_id = quote.lines[0].item_id
        self.client.post(reverse("cart:update", args=[item_id]), {"quantity": 3}, secure=True)
        self.assertEqual(
            self.client.get(reverse("cart:detail"), secure=True).context["quote"].total,
            Decimal("2310.00"),
        )

        self.client.force_login(self.customer)
        self.assertEqual(Cart.objects.get(customer=self.customer).items.get().quantity, 3)
        self.assertFalse(Cart.objects.filter(customer__isnull=True).exists())
        signed_in_item = CartItem.objects.get(cart__customer=self.customer)
        self.client.post(reverse("cart:remove", args=[signed_in_item.pk]), secure=True)
        self.assertFalse(CartItem.objects.filter(cart__customer=self.customer).exists())
        self.assertEqual(self.client.get(reverse("catalog:home"), secure=True).context["cart_quantity"], 0)

    def test_cart_can_only_update_owned_items(self):
        self.client.force_login(self.other)
        self.add()
        item = CartItem.objects.get(cart__customer=self.other)
        self.client.force_login(self.customer)
        self.add()
        self.client.post(reverse("cart:update", args=[item.pk]), {"quantity": 1}, secure=True)
        self.client.post(reverse("cart:remove", args=[item.pk]), secure=True)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 2)

    def test_changed_quote_requires_review(self):
        self.client.force_login(self.customer)
        review = self.review()
        Variant.objects.filter(sku="DRP-001-IND").update(price=800)
        response = self.client.post(reverse("checkout:pay"), {"key": review.context["draft"]["key"]}, secure=True)
        self.assertRedirects(response, reverse("cart:detail"))
        self.assertFalse(Order.objects.exists())
        self.assertTrue(CartItem.objects.filter(cart__customer=self.customer).exists())

    def test_success_deducts_stock_once_and_tracks_delivery(self):
        order, payment, key = self.place()
        self.assertEqual(order.total, Decimal("1560.00"))
        self.assertContains(self.client.get(payment.url, secure=True), "Simulated payment")
        variant = Variant.objects.get(sku="DRP-001-IND")
        self.assertEqual((variant.on_hand, variant.reserved), (12, 2))

        repeated = self.client.post(reverse("checkout:pay"), {"key": key}, secure=True)
        self.assertEqual(repeated.url, payment.url)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(PaymentAttempt.objects.count(), 1)
        for _ in range(2):
            self.client.post(payment.url, {"outcome": "success"}, secure=True)
        order.refresh_from_db()
        variant.refresh_from_db()
        self.assertEqual((variant.on_hand, variant.reserved), (10, 0))
        self.assertEqual(order.payment_state, PaymentState.PAID)
        self.assertEqual(order.delivery_state, DeliveryState.CONFIRMED)

        self.seller.refresh_from_db()
        for expected in (DeliveryState.SHIPPED, DeliveryState.OUT_FOR_DELIVERY, DeliveryState.DELIVERED):
            self.assertTrue(advance_delivery(order, self.seller))
            order.refresh_from_db()
            self.assertEqual(order.delivery_state, expected)
        self.assertFalse(advance_delivery(order, self.seller))
        self.assertContains(self.client.get(order.get_absolute_url(), secure=True), "Delivered")

        self.client.force_login(self.other)
        self.assertEqual(self.client.get(order.get_absolute_url(), secure=True).status_code, 404)
        self.assertEqual(self.client.post(payment.url, {"outcome": "success"}, secure=True).status_code, 404)
        self.assertNotContains(self.client.get(reverse("orders:history"), secure=True), order.reference)

    def test_seller_processes_an_order_from_its_row_and_each_side_reads_its_own_wording(self):
        order, payment, _ = self.place()
        stage_url = reverse("admin:orders_order_stage", args=[order.pk])
        orders_url = reverse("admin:orders_order_changelist")
        staff = Client()
        staff.force_login(self.seller)
        unpaid = staff.post(stage_url, {"stage": "shipped"}, secure=True, HTTP_ACCEPT="application/json").json()
        self.assertFalse(unpaid["ok"])
        self.assertNotIn('name="stage"', unpaid["cells"]["process"])
        self.client.post(payment.url, {"outcome": "success"}, secure=True)

        self.assertContains(staff.get(orders_url, secure=True), f'formaction="{stage_url}?next=')
        self.assertEqual(self.client.post(stage_url, {"stage": "shipped"}, secure=True).status_code, 302)
        self.assertEqual(staff.get(stage_url, secure=True).status_code, 405)
        order.refresh_from_db()
        self.assertEqual(order.delivery_state, DeliveryState.CONFIRMED)

        for state, staff_text, customer_text in (
            ("shipped", "Ready for Pickup / Manifested", "Shipped / Dispatched"),
            ("out_for_delivery", "Last-Mile Dispatch", "Out for Delivery"),
            ("delivered", "Proof of Delivery (POD) &amp; Settlement", "Delivered"),
        ):
            result = staff.post(stage_url, {"stage": state}, secure=True, HTTP_ACCEPT="application/json").json()
            self.assertTrue(result["ok"])
            self.assertIn(f'<span class="order-stage-label">{staff_text}</span>', result["cells"]["stage"])
            # A second click on the same menu must not skip ahead.
            repeated = staff.post(stage_url, {"stage": state}, secure=True, HTTP_ACCEPT="application/json").json()
            self.assertFalse(repeated["ok"])
            order.refresh_from_db()
            self.assertEqual(order.delivery_state, state)
            page = self.client.get(order.get_absolute_url(), secure=True)
            self.assertContains(page, f"<strong>{customer_text}</strong>", html=True)
            self.assertNotContains(page, staff_text)
            self.assertContains(self.client.get(reverse("orders:history"), secure=True), customer_text)
        self.assertEqual(order.delivery_events.count(), 4)
        self.assertEqual(order.delivery_events.filter(actor=self.seller).count(), 3)
        detail = staff.get(reverse("admin:orders_order_change", args=[order.pk]), secure=True)
        self.assertContains(detail, "Customer sees “Out for Delivery”")
        self.assertNotContains(detail, "View on site")
        # Sellers cannot open accounts, so names are plain text for them.
        self.assertContains(detail, self.customer.username)
        self.assertNotContains(detail, "/admin/accounts/user/")

    def test_order_menu_without_javascript_returns_to_the_filtered_list(self):
        order, payment, _ = self.place()
        self.client.post(payment.url, {"outcome": "success"}, secure=True)
        staff = Client()
        staff.force_login(self.seller)
        stage_url = reverse("admin:orders_order_stage", args=[order.pk])
        filtered = reverse("admin:orders_order_changelist") + "?stage=confirmed"
        self.assertEqual(staff.get(filtered, secure=True).context["cl"].result_count, 1)
        moved = staff.post(f"{stage_url}?{urlencode({'next': filtered})}", {"stage": "shipped"}, secure=True)
        self.assertRedirects(moved, filtered, fetch_redirect_response=False)
        self.assertEqual(staff.get(filtered, secure=True).context["cl"].result_count, 0)
        outside = staff.post(f"{stage_url}?next=https://example.test/", {"stage": "out_for_delivery"}, secure=True)
        self.assertRedirects(outside, reverse("admin:orders_order_changelist"), fetch_redirect_response=False)

    def test_cancel_releases_stock_and_allows_repayment(self):
        order, payment, _ = self.place()
        self.assertFalse(advance_delivery(order, get_user_model().objects.get(username="seller")))
        self.client.post(payment.url, {"outcome": "cancel"}, secure=True)
        variant = Variant.objects.get(sku="DRP-001-IND")
        self.assertEqual((variant.on_hand, variant.reserved), (12, 0))
        order.refresh_from_db()
        self.assertEqual(order.payment_state, PaymentState.FAILED)
        retry = self.client.post(reverse("orders:retry", args=[order.pk]), secure=True)
        self.assertNotEqual(retry.url, payment.url)
        self.client.post(retry.url, {"outcome": "success"}, secure=True)
        order.refresh_from_db()
        self.assertEqual(order.payment_state, PaymentState.PAID)
        self.assertEqual(Order.objects.count(), 1)


@override_settings(
    PAYMENT_MODE="sandbox", SSL_STORE_ID="sandbox-fixture", SSL_STORE_PASSWORD="fixture-only",
    SSL_CALLBACK_ORIGIN="https://callback.example.test",
)
class SandboxContractTests(TestCase):
    def setUp(self):
        call_command("seed_demo", stdout=StringIO())
        self.customer = get_user_model().objects.create_user("gateway-shopper", "buyer@example.test")
        self.variant = Variant.objects.get(sku="DRP-001-IND")
        cart = Cart.objects.create(customer=self.customer)
        CartItem.objects.create(cart=cart, variant=self.variant, quantity=2)
        self.order = place_order(self.customer, cart, SHIPPING, uuid4(), quote_cart(cart).fingerprint, "sandbox")
        self.attempt = self.order.payment_attempts.get()
        self.client.force_login(self.customer)

    def validation(self, **changes):
        return {
            "status": "VALID", "tran_id": self.attempt.transaction_id, "amount": "1560.00",
            "currency_amount": "1560.00", "currency": "BDT", "currency_type": "BDT",
            "risk_level": "0", **changes,
        }

    @patch("apps.payments.gateway._request")
    def test_session_uses_stored_total_and_duplicate_ipn_is_idempotent(self, provider):
        provider.return_value = {
            "status": "SUCCESS", "GatewayPageURL": "https://sandbox.sslcommerz.com/test-checkout",
        }
        start_sandbox(self.attempt)
        start_sandbox(self.attempt)
        provider.assert_called_once()
        session_request = provider.call_args.args[1]
        self.assertEqual(session_request["total_amount"], "1560.00")
        self.assertEqual(session_request["ipn_url"], "https://callback.example.test/payments/ssl/ipn/")
        self.assertRegex(session_request["tran_id"], r"^[A-Z2-7]{26}$")
        self.assertEqual(
            self.client.get(reverse("payments:simulate", args=[self.attempt.pk]), secure=True).status_code, 404
        )

        callback = {"tran_id": self.attempt.transaction_id, "val_id": "fixture", "amount": "0.01"}
        provider.return_value = self.validation()
        for _ in range(2):
            self.assertEqual(self.client.post(reverse("payments:ipn"), callback, secure=True).status_code, 200)
        self.order.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(self.order.payment_state, PaymentState.PAID)
        self.assertEqual((self.variant.on_hand, self.variant.reserved), (10, 0))
        self.assertEqual(provider.call_count, 2)

    @patch("apps.payments.gateway._request")
    def test_timeout_stays_pending_and_amount_mismatch_holds_stock_for_review(self, provider):
        provider.side_effect = GatewayUnavailable
        start_sandbox(self.attempt)
        callback = {"tran_id": self.attempt.transaction_id, "val_id": "fixture", "status": "VALID"}
        self.assertEqual(self.client.post(reverse("payments:ipn"), callback, secure=True).status_code, 503)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_state, PaymentState.PENDING)
        provider.side_effect = None
        provider.return_value = self.validation(amount="1.00")
        self.client.post(reverse("payments:ipn"), callback, secure=True)
        self.order.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(self.order.payment_state, PaymentState.REVIEW)
        self.assertEqual((self.variant.on_hand, self.variant.reserved), (12, 2))

    @patch("apps.payments.gateway._request")
    def test_seller_checks_one_payment_from_the_order_menu(self, provider):
        get_user_model().objects.create_user("gateway-seller", "seller@example.test")
        call_command("setup_shop_roles", seller="gateway-seller", stdout=StringIO())
        staff = Client()
        staff.force_login(get_user_model().objects.get(username="gateway-seller"))
        url = reverse("admin:orders_order_payment", args=[self.order.pk])
        self.assertContains(staff.get(reverse("admin:orders_order_changelist"), secure=True), url)
        provider.side_effect = GatewayUnavailable
        unavailable = staff.post(url, secure=True, HTTP_ACCEPT="application/json").json()
        self.assertFalse(unavailable["ok"])
        provider.side_effect = [
            {"APIConnect": "DONE", "element": [
                {"tran_id": self.attempt.transaction_id, "status": "VALID", "val_id": "fixture"},
            ]},
            self.validation(),
        ]
        checked = staff.post(url, secure=True, HTTP_ACCEPT="application/json").json()
        self.assertTrue(checked["ok"])
        self.assertIn("is-paid", checked["cells"]["payment"])
        self.assertIn('value="shipped"', checked["cells"]["process"])
        self.assertNotIn(url, checked["cells"]["process"])

    @patch("apps.payments.gateway._request")
    def test_failed_query_releases_stock_and_late_success_requires_review(self, provider):
        provider.return_value = {
            "APIConnect": "DONE", "element": [{"tran_id": self.attempt.transaction_id, "status": "FAILED"}],
        }
        self.client.post(reverse("orders:reconcile", args=[self.order.pk]), secure=True)
        self.order.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(self.order.payment_state, PaymentState.FAILED)
        self.assertEqual((self.variant.on_hand, self.variant.reserved), (12, 0))
        provider.return_value = self.validation()
        self.client.post(
            reverse("payments:ipn"), {"tran_id": self.attempt.transaction_id, "val_id": "late"}, secure=True,
        )
        self.order.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(self.order.payment_state, PaymentState.REVIEW)
        self.assertEqual((self.variant.on_hand, self.variant.reserved), (12, 0))


class StockCompetitionTests(TransactionTestCase):
    def test_two_checkout_requests_cannot_both_reserve_last_unit(self):
        call_command("seed_demo", stdout=StringIO())
        variant = Variant.objects.get(sku="DRP-001-IND")
        Variant.objects.filter(pk=variant.pk).update(on_hand=1)
        carts = []
        for index in range(2):
            user = get_user_model().objects.create_user(f"buyer{index}", f"buyer{index}@example.test")
            cart = Cart.objects.create(customer=user)
            CartItem.objects.create(cart=cart, variant=variant, quantity=1)
            carts.append((user, cart, quote_cart(cart).fingerprint))
        start = Barrier(2, timeout=5)

        def submit(args):
            close_old_connections()
            user, cart, fingerprint = args
            try:
                start.wait()
                place_order(user, cart, SHIPPING, uuid4(), fingerprint, "simulator")
                return True
            except CartError:
                return False
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(submit, carts)), 1)
        variant.refresh_from_db()
        self.assertEqual((variant.on_hand, variant.reserved), (1, 1))
        self.assertEqual(Order.objects.count(), 1)
