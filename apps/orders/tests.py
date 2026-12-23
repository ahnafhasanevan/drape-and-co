from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from secrets import token_urlsafe
from smtplib import SMTPRecipientsRefused, SMTPServerDisconnected
from threading import Barrier
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.testing import force_admin_login
from apps.cart.models import Cart, CartItem
from apps.cart.services import CartError, quote_cart
from apps.catalog.models import Variant
from apps.payments.gateway import GatewayUnavailable, start_sandbox
from apps.payments.refunds import follow_refunds, send_refund
from apps.payments.release import release_overdue, release_unpaid_orders
from apps.shop_admin.reporting import confirmed_sales

from .emails import send_waiting_emails
from .models import DeliveryState, Order, OrderEmail, PaymentAttempt, PaymentState, Refund
from .services import (
    SettlementError, accept_payment, advance_delivery, claim_gateway_start, place_order, record_payment, refund_payment,
    retry_order,
)


SHIPPING = {
    "recipient": "Fictional Shopper", "phone": "01700000000",
    "address": "House 10, Demo Road", "city": "Dhaka", "postcode": "1205",
}


# The tests keep these times even when .env shortens the window for a demo.
HOLD_TIMES = {"UNPAID_ORDER_WINDOW": timedelta(minutes=30), "GATEWAY_GRACE": timedelta(minutes=15)}


def settle(browser, attempt, decision="refund", **fields):
    """Submit the settlement page as staff do. The page supplies the state they saw."""
    url = reverse("admin:orders_order_settlement", args=[attempt.order_id])
    values = {"seen": attempt.state, "amount": "1560.00", "reason": "Test reason", **fields}
    data = {f"{attempt.pk}-{name}": value for name, value in values.items()}
    return browser.post(url, {"attempt": attempt.pk, "decision": decision, **data}, secure=True, follow=True)


def age(attempt, minutes):
    PaymentAttempt.objects.filter(pk=attempt.pk).update(created_at=timezone.now() - timedelta(minutes=minutes))
    attempt.refresh_from_db()


@override_settings(PAYMENT_MODE="simulator", **HOLD_TIMES)
class ShoppingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        users = get_user_model().objects
        cls.customer = users.create_user("shopper", "shopper@example.test")
        cls.other = users.create_user("other", "other@example.test")
        cls.seller = users.create_user("seller", "seller@example.test")
        call_command("setup_shop_roles", seller="seller", stdout=StringIO())
        cls.seller.refresh_from_db()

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

    def test_admin_and_customer_can_use_two_tabs_with_independent_logins_and_forms(self):
        # One cookie jar and real login forms, with POSTs from both tabs interleaved.
        browser = Client(enforce_csrf_checks=True)
        password = token_urlsafe(24)
        for user in (self.seller, self.customer):
            user.set_password(password)
            user.save(update_fields=["password"])

        def token(page):
            return str(page.context["csrf_token"])

        def post(url, csrf, **fields):
            return browser.post(url, {"csrfmiddlewaretoken": csrf, **fields}, secure=True,
                                HTTP_ORIGIN="https://testserver")

        def sign_in(route, user):
            url = reverse(route)
            form = browser.get(url, secure=True)
            return post(url, token(form), username=user.username, password=password, next=form.context["next"])

        admin = reverse("admin:index")
        profile = reverse("accounts:profile")
        status = reverse("admin:session_status")
        welcome = browser.get(reverse("catalog:landing"), secure=True)
        self.assertContains(welcome, f'data-admin-status="{status}"')
        self.assertEqual(browser.get(status, secure=True).json(), {"signed_in": False})
        logged_in = sign_in("admin:login", self.seller)
        self.assertRedirects(logged_in, admin, fetch_redirect_response=False)
        cookie = logged_in.cookies[settings.ADMIN_SESSION_COOKIE_NAME]
        self.assertEqual(cookie["path"], "/admin/")
        self.assertTrue(cookie["secure"] and cookie["httponly"])
        self.assertNotIn(settings.SESSION_COOKIE_NAME, logged_in.cookies)
        dashboard = browser.get(admin, secure=True)
        self.assertContains(dashboard, f'href="{reverse("catalog:home")}" target="_blank"')
        self.assertEqual(browser.get(status, secure=True).json(), {"signed_in": True})
        self.assertEqual(dashboard.wsgi_request.user, self.seller)
        admin_token = token(dashboard)
        self.assertRedirects(browser.get(reverse("admin:login"), secure=True), admin, fetch_redirect_response=False)
        self.assertTrue(browser.get(reverse("catalog:home"), secure=True).wsgi_request.user.is_anonymous)
        product = browser.get(reverse("catalog:detail", args=["indigo-check"]), secure=True)
        self.assertEqual(post(reverse("cart:add"), token(product), sku="DRP-001-IND", quantity=1).status_code, 302)
        self.assertEqual(browser.get(reverse("checkout:shipping"), secure=True).status_code, 302)
        self.assertContains(sign_in("accounts:login", self.seller), "Staff accounts")
        self.assertFalse(Cart.objects.filter(customer=self.seller).exists())
        self.assertEqual(Cart.objects.get(customer__isnull=True).items.count(), 1)

        self.assertRedirects(sign_in("accounts:login", self.customer), profile, fetch_redirect_response=False)
        self.assertEqual(browser.get(admin, secure=True).wsgi_request.user, self.seller)
        shipping = browser.get(reverse("checkout:shipping"), secure=True)
        self.assertEqual(shipping.wsgi_request.user, self.customer)
        self.assertEqual(post(reverse("checkout:review"), admin_token, **SHIPPING).status_code, 403)
        review = post(reverse("checkout:review"), token(shipping), **SHIPPING)
        self.assertEqual(post(reverse("admin:logout"), admin_token).status_code, 200)
        self.assertEqual(browser.get(admin, secure=True).status_code, 302)
        self.assertEqual(browser.get(status, secure=True).json(), {"signed_in": False})
        self.assertEqual(sign_in("admin:login", self.seller).status_code, 302)
        # The review was rendered before admin logout and login. It is still valid.
        pay = post(reverse("checkout:pay"), token(review), key=review.context["draft"]["key"])
        self.assertEqual(post(pay.url, token(browser.get(pay.url, secure=True)), outcome="success").status_code, 302)
        order = Order.objects.get()
        self.assertEqual((order.customer, order.payment_state), (self.customer, PaymentState.PAID))
        self.assertEqual(post(reverse("accounts:logout"), token(browser.get(profile, secure=True))).status_code, 302)
        self.assertEqual(browser.get(profile, secure=True).status_code, 302)
        self.assertEqual(browser.get(admin, secure=True).wsgi_request.user, self.seller)

    def test_staff_cannot_place_orders_or_retry_payment_even_outside_the_views(self):
        owner = get_user_model().objects.create_superuser("owner", "owner@example.test")
        for user in (self.seller, owner):
            cart = Cart.objects.create(customer=user)
            CartItem.objects.create(cart=cart, variant=Variant.objects.get(sku="DRP-001-IND"), quantity=1)
            with self.assertRaises(PermissionDenied):
                place_order(user, cart, SHIPPING, uuid4(), quote_cart(cart).fingerprint, "simulator")
        self.assertFalse(Order.objects.exists())
        self.assertFalse(PaymentAttempt.objects.exists())
        self.assert_stock(12, 0)
        order, payment, _ = self.place()
        self.client.post(payment.url, {"outcome": "cancel"}, secure=True)
        get_user_model().objects.filter(pk=self.customer.pk).update(is_staff=True)
        with self.assertRaises(PermissionDenied):
            retry_order(order, "simulator")
        self.assertEqual(order.payment_attempts.count(), 1)
        self.assert_stock(12, 0)

    def test_promoting_a_customer_blocks_their_pending_checkout_and_payment(self):
        self.client.force_login(self.customer)
        review = self.review()
        get_user_model().objects.filter(pk=self.customer.pk).update(is_staff=True)
        pay = self.client.post(reverse("checkout:pay"), {"key": review.context["draft"]["key"]}, secure=True)
        self.assertEqual(pay.status_code, 403)
        self.assertFalse(Order.objects.exists())
        self.assert_stock(12, 0)
        get_user_model().objects.filter(pk=self.customer.pk).update(is_staff=False)
        order, payment, _ = self.place()
        get_user_model().objects.filter(pk=self.customer.pk).update(is_staff=True)
        attempt = self.client.post(payment.url, {"outcome": "success"}, secure=True)
        self.assertEqual(attempt.status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.payment_state, PaymentState.PENDING)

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
        for expected in (DeliveryState.PACKED, DeliveryState.OUT_FOR_DELIVERY, DeliveryState.DELIVERED):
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
        force_admin_login(staff, self.seller)
        unpaid = staff.post(stage_url, {"stage": "packed"}, secure=True, HTTP_ACCEPT="application/json").json()
        self.assertFalse(unpaid["ok"])
        self.assertNotIn('name="stage"', unpaid["cells"]["process"])
        self.client.post(payment.url, {"outcome": "success"}, secure=True)

        self.assertContains(staff.get(orders_url, secure=True), f'formaction="{stage_url}?next=')
        self.assertEqual(self.client.post(stage_url, {"stage": "packed"}, secure=True).status_code, 302)
        self.assertEqual(staff.get(stage_url, secure=True).status_code, 405)
        order.refresh_from_db()
        self.assertEqual(order.delivery_state, DeliveryState.CONFIRMED)

        for state, staff_text, customer_text in (
            ("packed", "Ready for Pickup / Manifested", "Packed, Awaiting Courier"),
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
        force_admin_login(staff, self.seller)
        stage_url = reverse("admin:orders_order_stage", args=[order.pk])
        filtered = reverse("admin:orders_order_changelist") + "?stage=confirmed"
        self.assertEqual(staff.get(filtered, secure=True).context["cl"].result_count, 1)
        moved = staff.post(f"{stage_url}?{urlencode({'next': filtered})}", {"stage": "packed"}, secure=True)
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

    def assert_stock(self, on_hand, reserved):
        variant = Variant.objects.get(sku="DRP-001-IND")
        self.assertEqual((variant.on_hand, variant.reserved), (on_hand, reserved))

    def test_unpaid_order_releases_its_stock_and_both_ends_say_so(self):
        order, payment, _ = self.place()
        attempt = order.payment_attempts.get()
        staff = Client()
        force_admin_login(staff, self.seller)
        orders_url = reverse("admin:orders_order_changelist")
        age(attempt, 29)
        self.assertEqual(release_unpaid_orders(), (0, 0))
        self.assert_stock(12, 2)
        self.assertContains(self.client.get(order.get_absolute_url(), secure=True), "Pay by")
        self.assertContains(self.client.get(reverse("orders:history"), secure=True), "Pay by")
        self.assertContains(staff.get(orders_url, secure=True), "Stock held until")

        age(attempt, 31)
        self.assertContains(staff.get(orders_url, secure=True), "Stock hold ended")
        output = StringIO()
        call_command("release_unpaid_orders", stdout=output)
        self.assertIn("Released 1 unpaid order(s). 0 still held.", output.getvalue())
        self.assert_stock(12, 0)
        self.assertEqual(release_unpaid_orders(), (0, 0))
        page = self.client.get(order.get_absolute_url(), secure=True)
        self.assertContains(page, "paid in time")
        self.assertContains(page, "Retry payment")
        released = staff.get(orders_url, secure=True)
        self.assertContains(released, "Stock back on sale")
        self.assertContains(released, '<span class="order-stage-label">Nothing to ship</span>', html=True)
        self.assertContains(staff.get(reverse("admin:index"), secure=True), "?payment_state__exact=expired")

        # A payment page left open must not sell stock that is back on the shelf.
        self.client.post(payment.url, {"outcome": "success"}, secure=True)
        order.refresh_from_db()
        self.assertEqual(order.payment_state, PaymentState.EXPIRED)
        self.assert_stock(12, 0)
        retry = self.client.post(reverse("orders:retry", args=[order.pk]), secure=True)
        self.assertEqual(release_unpaid_orders(), (0, 0))
        self.assert_stock(12, 2)
        self.client.post(retry.url, {"outcome": "success"}, secure=True)
        order.refresh_from_db()
        self.assertEqual(order.payment_state, PaymentState.PAID)
        self.assert_stock(10, 0)
        PaymentAttempt.objects.update(created_at=timezone.now() - timedelta(days=9))
        self.assertEqual(release_unpaid_orders(), (0, 0))
        self.assert_stock(10, 0)

    def test_flagged_payment_is_accepted_once_and_starts_delivery(self):
        order, payment, _ = self.place()
        attempt = order.payment_attempts.get()
        self.client.post(payment.url, {"outcome": "review"}, secure=True)
        attempt.refresh_from_db()
        self.assert_stock(12, 2)
        self.assertContains(self.client.get(order.get_absolute_url(), secure=True), "reviewing this payment")
        staff = Client()
        force_admin_login(staff, self.seller)
        settlement = reverse("admin:orders_order_settlement", args=[order.pk])
        orders = staff.get(reverse("admin:orders_order_changelist"), secure=True)
        self.assertContains(orders, settlement)
        self.assertContains(orders, '<span class="order-stage-label">On hold</span>', html=True)
        page = staff.get(settlement, secure=True)
        self.assertContains(page, "Simulated risk flag.")
        self.assertContains(page, "The items are still held for this customer.")

        self.assertContains(settle(staff, attempt, "accept"), "Payment accepted.")
        self.assertContains(settle(staff, attempt, "accept"), "This payment was already settled.")
        order.refresh_from_db()
        self.assertEqual((order.payment_state, order.delivery_state), (PaymentState.PAID, DeliveryState.CONFIRMED))
        self.assertEqual(order.delivery_events.get().actor, self.seller)
        self.assert_stock(10, 0)
        self.assertContains(self.client.get(order.get_absolute_url(), secure=True), "Order Placed / Confirmed")

    def test_refunding_a_flagged_payment_frees_its_stock_and_tells_the_customer_why(self):
        order, payment, _ = self.place()
        attempt = order.payment_attempts.get()
        self.client.post(payment.url, {"outcome": "review"}, secure=True)
        attempt.refresh_from_db()
        staff = Client()
        force_admin_login(staff, self.seller)
        self.assertContains(settle(staff, attempt, reason=""), "This field is required.")
        self.assertContains(settle(staff, attempt, amount="1560.01"), "less than or equal to 1560.00")
        self.assertFalse(Refund.objects.exists())
        self.assertContains(settle(staff, attempt, reason="We could not verify it"), "Refund of ৳1560.00 recorded.")
        order.refresh_from_db()
        self.assertEqual(order.payment_state, PaymentState.REFUNDED)
        self.assert_stock(12, 0)
        page = self.client.get(order.get_absolute_url(), secure=True)
        self.assertContains(page, "This order was cancelled and refunded.")
        self.assertContains(page, "We could not verify it")
        self.assertNotContains(page, "Simulated risk flag.")
        self.assertNotContains(page, "Retry payment")
        self.client.post(reverse("orders:retry", args=[order.pk]), secure=True)
        self.assertEqual(order.payment_attempts.count(), 1)

    def test_paid_order_can_be_cancelled_before_or_refunded_after_delivery(self):
        staff = Client()
        force_admin_login(staff, self.seller)
        for stages, restock, on_hand, customer_text in (
            (1, True, 12, "This order was cancelled and refunded."), (3, False, 10, "This order was refunded."),
        ):
            Order.objects.all().delete()
            order, payment, _ = self.place()
            self.client.post(payment.url, {"outcome": "success"}, secure=True)
            for _ in range(stages):
                advance_delivery(order, self.seller)
            order.refresh_from_db()
            attempt = order.payment_attempts.get()
            page = staff.get(reverse("admin:orders_order_settlement", args=[order.pk]), secure=True)
            self.assertEqual(page.context["cards"][0]["form"].initial["restock"], restock)
            self.assertEqual(confirmed_sales().count(), 1)
            settle(staff, attempt, **({"restock": "on"} if restock else {}))
            self.assert_stock(on_hand, 0)
            self.assertEqual(confirmed_sales().count(), 0)
            self.assertFalse(advance_delivery(order, self.seller))
            self.assertContains(self.client.get(order.get_absolute_url(), secure=True), customer_text)
            self.assertContains(self.client.get(reverse("orders:history"), secure=True), "Refunded")
            orders = staff.get(reverse("admin:orders_order_changelist"), secure=True)
            self.assertContains(orders, "View refund")
            self.assertNotContains(orders, "Upcoming")

    def test_stale_page_cannot_cancel_an_order_a_colleague_accepted(self):
        order, payment, _ = self.place()
        attempt = order.payment_attempts.get()
        self.client.post(payment.url, {"outcome": "review"}, secure=True)
        attempt.refresh_from_db()
        accept_payment(attempt, self.seller)
        staff = Client()
        force_admin_login(staff, self.seller)
        self.assertContains(settle(staff, attempt), "This payment changed after you opened the page.")
        order.refresh_from_db()
        self.assertEqual(order.payment_state, PaymentState.PAID)
        self.assertFalse(Refund.objects.exists())

    def test_settling_needs_its_own_permission(self):
        order, payment, _ = self.place()
        attempt = order.payment_attempts.get()
        self.client.post(payment.url, {"outcome": "review"}, secure=True)
        attempt.refresh_from_db()
        url = reverse("admin:orders_order_settlement", args=[order.pk])
        self.assertEqual(self.client.get(url, secure=True).status_code, 302)
        packer = get_user_model().objects.create_user("packer", "packer@example.test", is_staff=True)
        packer.user_permissions.set(Permission.objects.filter(codename__in=("view_order", "change_order")))
        staff = Client()
        force_admin_login(staff, packer)
        self.assertEqual(staff.get(url, secure=True).status_code, 403)
        self.assertNotContains(staff.get(reverse("admin:orders_order_changelist"), secure=True), url)
        packer.user_permissions.add(Permission.objects.get(codename="view_paymentattempt"))
        viewed = staff.get(url, secure=True)
        self.assertContains(viewed, "Simulated risk flag.")
        self.assertNotContains(viewed, 'name="decision"')
        self.assertEqual(settle(staff, attempt).status_code, 403)
        self.assertEqual(settle(staff, attempt, "accept").status_code, 403)
        attempt.refresh_from_db()
        self.assertEqual(attempt.state, PaymentState.REVIEW)

    def email_states(self, order):
        return dict(OrderEmail.objects.filter(order=order).values_list("kind", "state"))

    def test_customer_gets_a_receipt_and_the_latest_stage_by_email(self):
        order, payment, _ = self.place()
        for _ in range(2):
            self.client.post(payment.url, {"outcome": "success"}, secure=True)
        self.assertEqual(mail.outbox, [])  # Paying does not wait for the mail server.
        advance_delivery(order, self.seller)
        advance_delivery(order, self.seller)
        self.assertEqual(send_waiting_emails(), 2)
        self.assertEqual(send_waiting_emails(), 0)
        self.assertEqual(self.email_states(order), {
            "confirmed": "sent", "packed": "skipped", "out_for_delivery": "sent",
        })
        receipt, stage = mail.outbox
        self.assertEqual((receipt.to, receipt.subject), (
            ["shopper@example.test"], f"Order {order.reference} is confirmed",
        ))
        self.assertEqual(stage.subject, f"Order {order.reference} is out for delivery")
        html, kind = receipt.alternatives[0]
        self.assertEqual(kind, "text/html")
        for body in (receipt.body, html):
            self.assertIn("৳1560.00", body)
            self.assertIn(f"https://localhost{order.get_absolute_url()}", body)
            self.assertIn("No money was charged.", body)
        self.assertContains(self.client.get(order.get_absolute_url(), secure=True), "shopper@example.test")
        staff = Client()
        force_admin_login(staff, self.seller)
        page = staff.get(reverse("admin:orders_order_change", args=[order.pk]), secure=True)
        self.assertContains(page, "Emails to the customer")
        self.assertContains(page, order.payment_attempts.get().transaction_id)
        self.assertContains(page, "Skipped, the order had moved on")

    def test_emails_wait_while_the_mail_server_is_down(self):
        order, payment, _ = self.place()
        self.client.post(payment.url, {"outcome": "success"}, secure=True)
        with patch("django.core.mail.backends.locmem.EmailBackend.open", side_effect=ConnectionRefusedError):
            with self.assertLogs("apps.orders.emails", "WARNING"):
                self.assertEqual(send_waiting_emails(), 0)
        email = OrderEmail.objects.get(order=order)
        self.assertEqual((email.state, email.tries), ("waiting", 0))
        self.assertEqual(send_waiting_emails(), 1)

    def test_failing_email_is_retried_later_and_does_not_block_the_others(self):
        order, payment, _ = self.place()
        self.client.post(payment.url, {"outcome": "review"}, secure=True)
        attempt = order.payment_attempts.get()
        accept_payment(attempt, self.seller)
        PaymentAttempt.objects.filter(pk=attempt.pk).update(state=PaymentState.REVIEW)  # Keeps both emails current.
        real_send = mail.EmailMultiAlternatives.send
        refused = SMTPRecipientsRefused({})

        def send(message, *args):
            if "checking" in message.subject:
                raise refused
            return real_send(message, *args)

        with patch("django.core.mail.EmailMultiAlternatives.send", autospec=True, side_effect=send):
            for sent in (1, 0, 0, 0, 0):
                with self.assertLogs("apps.orders.emails", "ERROR"):
                    self.assertEqual(send_waiting_emails(), sent)
                self.assertEqual(send_waiting_emails(), 0)  # It is not due yet.
                OrderEmail.objects.update(retry_at=timezone.now())
        self.assertEqual(self.email_states(order), {"review": "failed", "confirmed": "sent"})

    def test_lost_connection_stops_the_pass_and_the_rest_go_out_next_time(self):
        order, payment, _ = self.place()
        self.client.post(payment.url, {"outcome": "review"}, secure=True)
        accept_payment(order.payment_attempts.get(), self.seller)
        PaymentAttempt.objects.update(state=PaymentState.REVIEW)
        with patch("django.core.mail.EmailMultiAlternatives.send", side_effect=SMTPServerDisconnected) as send:
            with self.assertLogs("apps.orders.emails", "ERROR"):
                self.assertEqual(send_waiting_emails(), 0)
            send.assert_called_once()
        self.assertEqual(send_waiting_emails(), 1)
        self.assertEqual(self.email_states(order), {"review": "waiting", "confirmed": "sent"})

    def test_unpaid_email_is_sent_only_while_it_is_news(self):
        order, _, _ = self.place()
        age(order.payment_attempts.get(), 31)
        call_command("shop_worker", "--once", stdout=StringIO())
        self.assertIn("wasn’t paid in time", mail.outbox[0].body)
        self.client.post(reverse("orders:retry", args=[order.pk]), secure=True)
        age(order.payment_attempts.first(), 31)
        self.client.post(reverse("orders:retry", args=[order.pk]), secure=True)
        self.assertEqual(send_waiting_emails(), 0)  # The customer is already paying again.
        self.assertEqual(OrderEmail.objects.filter(order=order, state="skipped").count(), 1)
        age(order.payment_attempts.first(), 60 * 24 * 3)
        self.assertEqual(release_unpaid_orders(), (1, 0))
        self.assertFalse(OrderEmail.objects.filter(state="waiting").exists())

    def test_refund_email_gives_the_reason_but_not_the_staff_note(self):
        order, payment, _ = self.place()
        self.client.post(payment.url, {"outcome": "review"}, secure=True)
        self.assertEqual(send_waiting_emails(), 1)
        attempt = order.payment_attempts.get()
        refund_payment(attempt, self.seller, seen="review", amount=Decimal("1560.00"), reason="Colour <b>& size</b>")
        self.assertEqual(send_waiting_emails(), 1)
        for message in mail.outbox:
            self.assertNotIn("risk", message.body + message.alternatives[0][0])
        refund = mail.outbox[1]
        self.assertIn("৳1560.00 refunded", refund.body)
        self.assertIn("Reason: Colour <b>& size</b>", refund.body)
        self.assertIn("Colour &lt;b&gt;&amp; size&lt;/b&gt;", refund.alternatives[0][0])

    def test_late_customer_is_served_before_the_worker_runs(self):
        order, _, _ = self.place()
        age(order.payment_attempts.get(), 31)
        late = self.client.get(order.get_absolute_url(), secure=True)
        self.assertContains(late, "The time to pay has ended.")
        self.assertNotContains(late, "Continue to payment")
        continued = self.client.post(reverse("orders:payment", args=[order.pk]), secure=True)
        self.assertRedirects(continued, order.get_absolute_url(), fetch_redirect_response=False)
        self.assert_stock(12, 0)
        self.client.post(reverse("orders:retry", args=[order.pk]), secure=True)
        age(order.payment_attempts.first(), 31)
        # One click releases the old hold and starts a new one.
        retry = self.client.post(reverse("orders:retry", args=[order.pk]), secure=True)
        self.assertIn("/payments/simulate/", retry.url)
        self.assert_stock(12, 2)
        self.assertEqual(order.payment_attempts.count(), 3)


@override_settings(
    PAYMENT_MODE="sandbox", SSL_STORE_ID="sandbox-fixture", SSL_STORE_PASSWORD="fixture-only",
    SSL_CALLBACK_ORIGIN="https://callback.example.test", **HOLD_TIMES,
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
        # The real sandbox refuses a courier order without these: "The ship name field is required."
        for field in ("name", "add1", "city", "postcode", "country"):
            self.assertEqual(session_request[f"ship_{field}"], session_request[f"cus_{field}"])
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
        force_admin_login(staff, get_user_model().objects.get(username="gateway-seller"))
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
        self.assertIn('value="packed"', checked["cells"]["process"])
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

    def assert_order(self, state, on_hand, reserved):
        self.order.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(self.order.payment_state, state)
        self.assertEqual((self.variant.on_hand, self.variant.reserved), (on_hand, reserved))

    def report(self, *rows):
        return {"APIConnect": "DONE", "no_of_trans_found": len(rows), "element": [
            {"tran_id": self.attempt.transaction_id, **row} for row in rows
        ]}

    @patch("apps.payments.gateway._request")
    def test_opened_payment_is_checked_before_its_stock_is_released(self, provider):
        claim_gateway_start(self.attempt)
        age(self.attempt, 44)  # The customer may still be on the SSLCOMMERZ page.
        self.assertEqual(release_unpaid_orders(), (0, 1))
        provider.assert_not_called()
        self.assertNotContains(self.client.get(self.order.get_absolute_url(), secure=True), "Retry payment")

        age(self.attempt, 46)
        provider.side_effect = GatewayUnavailable
        with self.assertLogs("apps.payments.release", "WARNING"):
            self.assertEqual(release_unpaid_orders(), (0, 1))
        self.assert_order(PaymentState.PENDING, 12, 2)

        # The gateway lists a payment that its validator does not confirm yet.
        provider.side_effect = [self.report({"status": "VALID", "val_id": "x"}), {"status": "INVALID_TRANSACTION"}]
        self.assertEqual(release_unpaid_orders(), (0, 1))
        self.assert_order(PaymentState.PENDING, 12, 2)

        provider.side_effect = [{"APIConnect": "DONE", "no_of_trans_found": 0, "element": ""}]
        self.assertEqual(release_unpaid_orders(), (1, 0))
        self.assert_order(PaymentState.EXPIRED, 12, 0)

        provider.side_effect = [self.validation()]
        self.client.post(
            reverse("payments:ipn"), {"tran_id": self.attempt.transaction_id, "val_id": "late"}, secure=True,
        )
        self.assert_order(PaymentState.REVIEW, 12, 0)

    @patch("apps.payments.gateway._request")
    def test_payment_found_during_the_check_confirms_the_order(self, provider):
        claim_gateway_start(self.attempt)
        age(self.attempt, 46)
        provider.side_effect = [self.report({"status": "VALID", "val_id": "x"}), self.validation()]
        self.assertEqual(release_unpaid_orders(), (0, 0))
        self.assert_order(PaymentState.PAID, 10, 0)

    @patch("apps.payments.gateway._request")
    def test_unopened_payment_is_released_without_the_gateway_and_cannot_open_later(self, provider):
        age(self.attempt, 31)
        self.assertEqual(release_unpaid_orders(), (1, 0))
        self.assert_order(PaymentState.EXPIRED, 12, 0)
        self.attempt.refresh_from_db()
        start_sandbox(self.attempt)
        provider.assert_not_called()

    @patch("apps.payments.gateway._request")
    def test_payment_under_review_keeps_its_stock(self, provider):
        record_payment(self.attempt, PaymentState.REVIEW)
        age(self.attempt, 600)
        self.assertEqual(release_unpaid_orders(), (0, 0))
        record_payment(self.attempt, PaymentState.EXPIRED)
        self.assert_order(PaymentState.REVIEW, 12, 2)
        provider.assert_not_called()

    def seller(self):
        user = get_user_model().objects.create_user("gateway-seller", "seller@example.test")
        call_command("setup_shop_roles", seller="gateway-seller", stdout=StringIO())
        user.refresh_from_db()
        return user

    def pay(self, provider, attempt, **changes):
        provider.side_effect = [self.validation(tran_id=attempt.transaction_id, **changes)]
        self.client.post(
            reverse("payments:ipn"), {"tran_id": attempt.transaction_id, "val_id": "fixture"}, secure=True,
        )
        attempt.refresh_from_db()

    @patch("apps.payments.gateway._request")
    def test_late_payment_is_accepted_only_while_the_stock_lasts(self, provider):
        staff = Client()
        force_admin_login(staff, self.seller())
        record_payment(self.attempt, PaymentState.EXPIRED)
        Variant.objects.filter(pk=self.variant.pk).update(on_hand=1)
        self.pay(provider, self.attempt, bank_tran_id="BANK-7")
        self.assertEqual((self.attempt.paid_amount, self.attempt.gateway_reference), (Decimal("1560.00"), "BANK-7"))
        page = settle(staff, self.attempt, "accept")
        self.assertContains(page, "has 1 left and this order needs 2.")
        self.assertContains(page, "It arrived after the payment had closed.")
        self.assertContains(page, "BANK-7")
        self.assert_order(PaymentState.REVIEW, 1, 0)
        Variant.objects.filter(pk=self.variant.pk).update(on_hand=5)
        settle(staff, self.attempt, "accept")
        self.assert_order(PaymentState.PAID, 3, 0)

    @patch("apps.payments.gateway._request")
    def test_underpaid_order_can_only_be_refunded_with_a_gateway_reference(self, provider):
        staff = Client()
        force_admin_login(staff, self.seller())
        self.pay(provider, self.attempt, amount="1.00", currency_amount="1.00")
        self.assertContains(settle(staff, self.attempt, "accept"), "The customer paid ৳1.00 of ৳1560.00.")
        self.assertContains(settle(staff, self.attempt, amount="1.00"), "This payment has no bank reference")
        self.assert_order(PaymentState.REVIEW, 12, 2)
        settle(staff, self.attempt, amount="1.00", reference="REF-1")
        self.assert_order(PaymentState.REFUNDED, 12, 0)
        self.assertEqual(Refund.objects.get().reference, "REF-1")
        # A repeated notification for the refunded payment changes nothing.
        self.pay(provider, self.attempt)
        self.assert_order(PaymentState.REFUNDED, 12, 0)

    @patch("apps.payments.gateway._request")
    def test_shop_setup_problem_is_shown_to_staff_and_not_to_the_customer(self, provider):
        staff = Client()
        force_admin_login(staff, self.seller())
        provider.return_value = {"status": "FAILED", "failedreason": "Invalid Store ID or Store is inactive."}
        with self.assertLogs("apps.payments.gateway", "ERROR"):
            start_sandbox(self.attempt)
        self.assert_order(PaymentState.FAILED, 12, 0)
        page = staff.get(reverse("admin:orders_order_settlement", args=[self.order.pk]), secure=True)
        self.assertContains(page, "Invalid Store ID or Store is inactive.")
        self.assertNotContains(self.client.get(self.order.get_absolute_url(), secure=True), "Store ID")

    @patch("apps.payments.gateway._request")
    def test_real_replies_for_an_abandoned_payment_release_its_stock(self, provider):
        claim_gateway_start(self.attempt)
        for state, count in (("INVALID", 0), ("PROCESSING", 1)):  # Neither status is in their documentation.
            with self.subTest(state):
                PaymentAttempt.objects.filter(pk=self.attempt.pk).update(state=PaymentState.PENDING)
                Order.objects.filter(pk=self.order.pk).update(payment_state=PaymentState.PENDING)
                age(self.attempt, 46)
                provider.side_effect = [{"APIConnect": "DONE", "no_of_trans_found": count, "element": [
                    {"tran_id": self.attempt.transaction_id, "status": state, "val_id": "", "bank_tran_id": None},
                ]}]
                self.assertEqual(release_unpaid_orders(), (1, 0))
                self.assertEqual(PaymentAttempt.objects.get(pk=self.attempt.pk).state, PaymentState.EXPIRED)

    @patch("apps.payments.gateway._request")
    def test_refund_goes_through_sslcommerz_once_and_is_followed_to_the_end(self, provider):
        staff = Client()
        force_admin_login(staff, self.seller())
        self.pay(provider, self.attempt, bank_tran_id="BANK-1")
        send_waiting_emails()
        provider.reset_mock(side_effect=True)
        provider.return_value = {"APIConnect": "DONE", "status": "success", "refund_ref_id": "4045d0ab9979b"}
        self.assertContains(settle(staff, self.attempt, amount="500", restock="on"), "SSLCOMMERZ accepted the refund")
        settle(staff, self.attempt, amount="500")
        refund = Refund.objects.get()
        send_refund(refund)
        provider.assert_called_once()
        sent = provider.call_args.args[1]
        self.assertEqual((sent["bank_tran_id"], sent["refund_amount"]), ("BANK-1", "500.00"))
        self.assertLessEqual(len(sent["refund_trans_id"]), 30)
        self.assertEqual((refund.state, refund.reference), ("processing", "4045d0ab9979b"))
        self.assert_order(PaymentState.REFUNDED, 12, 0)
        page = self.client.get(self.order.get_absolute_url(), secure=True)
        self.assertContains(page, "is on its way back")
        self.assertContains(page, "Refund pending")
        self.assertEqual(send_waiting_emails(), 1)
        self.assertIn("৳500.00 is on its way back", mail.outbox[-1].body)

        for status, state in (("processing", "processing"), ("refunded", "done")):
            Refund.objects.update(checked_at=None)
            provider.return_value = {"APIConnect": "DONE", "refund_ref_id": "4045d0ab9979b", "status": status}
            follow_refunds()
            self.assertEqual(Refund.objects.get().state, state)
        self.assertContains(self.client.get(self.order.get_absolute_url(), secure=True), "This order was cancelled and refunded.")

    @patch("apps.payments.gateway._request")
    def test_refused_refund_is_flagged_and_the_customer_is_not_told_it_is_back(self, provider):
        staff = Client()
        force_admin_login(staff, self.seller())
        self.pay(provider, self.attempt, bank_tran_id="BANK-1")
        send_waiting_emails()
        provider.side_effect = [{"APIConnect": "DONE", "status": "failed", "errorReason": "Invalid Request"}]
        with self.assertLogs("apps.payments.refunds", "ERROR"):
            self.assertContains(settle(staff, self.attempt), "was not sent. SSLCOMMERZ refused it: Invalid Request")
        self.assertEqual(send_waiting_emails(), 0)
        page = self.client.get(self.order.get_absolute_url(), secure=True)
        self.assertContains(page, "will be refunded")
        self.assertNotContains(page, "cancelled and refunded")
        self.assertNotContains(page, "Invalid Request")
        flagged = staff.get(reverse("admin:orders_order_changelist") + "?needs_review=yes", secure=True)
        self.assertContains(flagged, "Refund not sent")
        self.assertContains(flagged, "Finish the refund")

        provider.side_effect = GatewayUnavailable  # The answer was lost, so the money may be on its way.
        self.assertContains(settle(staff, self.attempt, "resend"), "Look for this refund in the merchant panel")
        url = reverse("admin:orders_order_settlement", args=[self.order.pk])
        fields = {"attempt": self.attempt.pk, "decision": "reference", "reference": "PANEL-9"}
        staff.post(url, fields, secure=True)
        self.assertEqual((Refund.objects.get().state, Refund.objects.get().reference), ("done", "PANEL-9"))
        self.assertContains(staff.post(url, fields, secure=True, follow=True), "This refund changed after you opened the page.")
        self.assertEqual(send_waiting_emails(), 1)

    @patch("apps.payments.gateway._request")
    def test_worker_finishes_refunds_that_a_stopped_server_left_behind(self, provider):
        seller = self.seller()
        self.pay(provider, self.attempt, bank_tran_id="BANK-1")
        refund = refund_payment(self.attempt, seller, seen="paid", amount=Decimal("1560"), reason="Test")
        provider.reset_mock(side_effect=True)
        follow_refunds()
        provider.assert_not_called()  # The page that made it may still be sending it.
        long_ago = timezone.now() - timedelta(minutes=5)
        Refund.objects.update(created_at=long_ago)
        provider.return_value = {"APIConnect": "DONE", "status": "success", "refund_ref_id": "ref"}
        follow_refunds()
        refund.refresh_from_db()
        self.assertEqual(refund.state, "processing")
        Refund.objects.update(state="sending", checked_at=long_ago)
        provider.reset_mock()
        follow_refunds()
        refund.refresh_from_db()
        self.assertEqual(refund.state, "failed")  # Sending it again could pay twice, so staff look first.
        provider.assert_not_called()

    @patch("apps.payments.gateway._request")
    def test_unusable_gateway_details_go_to_review_without_an_amount(self, provider):
        for changes in ({"amount": "NaN"}, {"amount": "sNaN"}, {"amount": "Infinity"}, {"currency": "USD"}, {"amount": None}):
            with self.subTest(**changes):
                PaymentAttempt.objects.filter(pk=self.attempt.pk).update(state=PaymentState.PENDING, review_note="")
                Order.objects.filter(pk=self.order.pk).update(payment_state=PaymentState.PENDING)
                self.pay(provider, self.attempt, **changes)
                self.assertEqual((self.attempt.state, self.attempt.paid_amount), (PaymentState.REVIEW, None))
                self.assertIn("SSLCOMMERZ reported another" if "currency" in changes else "amount", self.attempt.review_note)

    @patch("apps.payments.gateway._request")
    def test_customer_who_pays_twice_gets_the_extra_payment_back_and_keeps_the_order(self, provider):
        staff = Client()
        force_admin_login(staff, self.seller())
        record_payment(self.attempt, PaymentState.EXPIRED)
        retry_order(self.order, "sandbox")
        second = self.order.payment_attempts.first()
        self.pay(provider, second)
        self.pay(provider, self.attempt)
        self.assert_order(PaymentState.PAID, 10, 0)
        self.assertEqual(self.attempt.state, PaymentState.REVIEW)
        self.assertContains(staff.get(reverse("admin:orders_order_changelist"), secure=True), "Extra payment to settle")
        self.assertContains(settle(staff, self.attempt, "accept"), "this extra payment can only be refunded")
        settle(staff, self.attempt, reference="REF-2", reason="You paid twice")
        self.assert_order(PaymentState.PAID, 10, 0)
        page = self.client.get(self.order.get_absolute_url(), secure=True)
        self.assertContains(page, "You paid twice")
        self.assertContains(page, "Order Placed / Confirmed")
        send_waiting_emails()
        self.assertEqual(mail.outbox[-1].subject, f"Refund for order {self.order.reference}")
        self.assertIn("This refund does not change the order itself.", mail.outbox[-1].body)
        self.assertNotIn("demo order", mail.outbox[-1].body)

    @patch("apps.payments.gateway._request")
    def test_settling_one_payment_accounts_for_another_that_is_still_open(self, provider):
        seller = self.seller()
        record_payment(self.attempt, PaymentState.EXPIRED)
        retry_order(self.order, "sandbox")
        second = self.order.payment_attempts.first()
        self.pay(provider, self.attempt)
        # The gateway repeats notifications. That must not confirm a late payment with the retry's stock.
        self.pay(provider, self.attempt)
        self.assert_order(PaymentState.REVIEW, 12, 2)

        refund_payment(self.attempt, seller, seen="review", amount=1560, reason="Late", reference="REF-3")
        self.assert_order(PaymentState.PENDING, 12, 2)  # The retry is still waiting for payment.
        PaymentAttempt.objects.filter(pk=self.attempt.pk).update(state=PaymentState.REVIEW)
        Order.objects.filter(pk=self.order.pk).update(payment_state=PaymentState.REVIEW)
        accept_payment(self.attempt, seller)
        self.assert_order(PaymentState.PAID, 10, 0)
        self.pay(provider, second)
        self.assertEqual(second.state, PaymentState.REVIEW)
        self.assert_order(PaymentState.PAID, 10, 0)

    @patch("apps.payments.gateway._request")
    def test_failed_retry_leaves_the_payment_under_review_and_its_stock(self, provider):
        record_payment(self.attempt, PaymentState.EXPIRED)
        retry_order(self.order, "sandbox")
        second = self.order.payment_attempts.first()
        self.pay(provider, self.attempt)
        record_payment(second, PaymentState.FAILED)
        second.refresh_from_db()
        self.assertEqual(second.state, PaymentState.FAILED)
        self.assert_order(PaymentState.REVIEW, 12, 2)

    @patch("apps.payments.release.record_payment")
    def test_one_faulty_order_does_not_block_the_others(self, record):
        cart = Cart.objects.get(customer=self.customer)
        CartItem.objects.create(cart=cart, variant=self.variant, quantity=1)
        second = place_order(self.customer, cart, SHIPPING, uuid4(), quote_cart(cart).fingerprint, "sandbox")
        age(self.attempt, 40)
        age(second.payment_attempts.get(), 31)

        def fail_first(attempt, result):
            if attempt.order_id == self.order.pk:
                raise RuntimeError("fixture")
            record_payment(attempt, result)

        record.side_effect = fail_first
        with self.assertLogs("apps.payments.release", "ERROR"):
            self.assertEqual(release_unpaid_orders(), (1, 1))
        self.assert_order(PaymentState.PENDING, 12, 2)


@override_settings(**HOLD_TIMES)
class StockCompetitionTests(TransactionTestCase):
    def test_payment_and_release_at_the_same_moment_settle_the_stock_once(self):
        call_command("seed_demo", stdout=StringIO())
        variant = Variant.objects.get(sku="DRP-001-IND")
        user = get_user_model().objects.create_user("racer", "racer@example.test")
        cart = Cart.objects.create(customer=user)

        def run(task):
            close_old_connections()
            try:
                start.wait()
                task()
            finally:
                close_old_connections()

        for _ in range(8):
            Variant.objects.filter(pk=variant.pk).update(on_hand=5, reserved=0)
            CartItem.objects.create(cart=cart, variant=variant, quantity=1)
            order = place_order(user, cart, SHIPPING, uuid4(), quote_cart(cart).fingerprint, "simulator")
            attempt = order.payment_attempts.get()
            age(attempt, 31)
            start = Barrier(2, timeout=5)
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(run, (
                    lambda: record_payment(attempt, PaymentState.PAID),
                    lambda: release_overdue(PaymentAttempt.objects.get(pk=attempt.pk)),
                )))
            order.refresh_from_db()
            variant.refresh_from_db()
            self.assertIn((order.payment_state, variant.on_hand, variant.reserved), (
                (PaymentState.PAID, 4, 0), (PaymentState.EXPIRED, 5, 0),
            ))
            self.assertFalse(order.stock_holds.exists())

    def test_two_staff_settling_the_same_payment_count_it_once(self):
        call_command("seed_demo", stdout=StringIO())
        variant = Variant.objects.get(sku="DRP-001-IND")
        user = get_user_model().objects.create_user("payer", "payer@example.test")
        staff = get_user_model().objects.create_superuser("settler", "settler@example.test")
        cart = Cart.objects.create(customer=user)

        def refund(attempt):
            refund_payment(attempt, staff, seen="review", amount=attempt.order.total, reason="Race")

        def run(task):
            close_old_connections()
            try:
                start.wait()
                task(PaymentAttempt.objects.select_related("order").get(pk=attempt.pk))
                return True
            except SettlementError:
                return False
            finally:
                close_old_connections()

        for tasks in [(lambda attempt: accept_payment(attempt, staff), refund), (refund, refund)] * 4:
            Variant.objects.filter(pk=variant.pk).update(on_hand=5, reserved=0)
            CartItem.objects.create(cart=cart, variant=variant, quantity=1)
            order = place_order(user, cart, SHIPPING, uuid4(), quote_cart(cart).fingerprint, "simulator")
            attempt = order.payment_attempts.get()
            record_payment(attempt, PaymentState.REVIEW)
            start = Barrier(2, timeout=5)
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sum(pool.map(run, tasks)), 1)
            order.refresh_from_db()
            variant.refresh_from_db()
            sold = order.payment_state == PaymentState.PAID
            self.assertEqual((variant.on_hand, variant.reserved), (4 if sold else 5, 0))
            self.assertEqual(Refund.objects.filter(attempt=attempt).count(), 0 if sold else 1)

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
