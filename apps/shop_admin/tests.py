from datetime import date, datetime, timedelta, timezone as utc_timezone
from decimal import Decimal
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from apps.accounts.roles import setup_seller_group
from apps.accounts.testing import force_admin_login
from apps.catalog.models import Category, Product, Variant
from apps.orders.models import (
    DeliveryEvent, DeliveryState, Order, OrderLine, PaymentAttempt, PaymentState, SamplePurchase, SamplePurchaseLine,
)

from .forecasting import estimate_demand, restock_quantity
from .reporting import recorded_history


class ForecastTests(SimpleTestCase):
    def test_forecast_needs_sales_history_and_compares_completed_weeks(self):
        self.assertIsNone(estimate_demand([0] * 12 + [1, 2, 3, 4]))
        self.assertIsNone(estimate_demand([1, 0, 0, 0, 0, 0, 0, 1]))
        stable = estimate_demand([2] * 16)
        self.assertEqual(stable.weekly_units, 2)
        self.assertEqual(stable.backtest_mae, 0)
        self.assertEqual(restock_quantity(stable.weekly_units, 3, 14, 7), (6, 3))
        self.assertEqual(restock_quantity(stable.weekly_units, 10, 14, 7), (6, 0))
        growth = estimate_demand([1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8])
        self.assertEqual(growth.method, "Recency-weighted average")


class DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        users = get_user_model().objects
        cls.seller = users.create_user(username="test-seller", email="seller@example.test", is_staff=True)
        cls.seller.groups.add(setup_seller_group())
        cls.customer = users.create_user(username="test-customer", email="customer@example.test")
        cls.limited = users.create_user(username="test-limited", email="limited@example.test", is_staff=True)

    def test_welcome_login_and_dashboard_are_staff_only(self):
        index = reverse("admin:index")
        login = reverse("admin:login")
        self.assertContains(self.client.get(reverse("catalog:landing")), f'href="{login}">Admin sign in</a>')
        self.assertContains(self.client.get(login), "Admin sign in")
        self.assertRedirects(self.client.get(index), f"{login}?next={index}", fetch_redirect_response=False)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(index).status_code, 302)
        force_admin_login(self.client, self.limited)
        restricted = self.client.get(index, {"source": "demo"})
        self.assertIsNone(restricted.context["stock"])
        self.assertIsNone(restricted.context["sales"])
        self.assertIsNone(restricted.context["payments"])
        self.assertEqual(self.client.get(reverse("admin:sales_csv")).status_code, 403)

    def test_branded_login_accepts_staff_credentials_and_requires_csrf(self):
        index = reverse("admin:index")
        login = reverse("admin:login")
        browser = Client(enforce_csrf_checks=True)
        token = str(browser.get(login, secure=True).context["csrf_token"])
        password = "Dashboard-Test-Only-474!"
        self.customer.set_password(password)
        self.customer.save(update_fields=["password"])
        self.seller.set_password(password)
        self.seller.save(update_fields=["password"])
        form = {"password": password, "next": index, "csrfmiddlewaretoken": token}

        nonstaff = browser.post(
            login, {**form, "username": self.customer.username}, secure=True, HTTP_ORIGIN="https://testserver",
        )
        self.assertContains(nonstaff, "for a staff account")
        rejected = browser.post(
            login, {"username": self.seller.username, "password": password}, secure=True,
            HTTP_ORIGIN="https://testserver",
        )
        self.assertEqual(rejected.status_code, 403)
        signed_in = browser.post(
            login, {**form, "username": self.seller.username}, secure=True, HTTP_ORIGIN="https://testserver",
        )
        self.assertRedirects(signed_in, index, fetch_redirect_response=False)
        self.assertContains(browser.get(index, secure=True), "Admin dashboard")

    def test_demo_is_separate_from_orders_and_restock_filters_change_the_result(self):
        force_admin_login(self.client, self.seller)
        url = reverse("admin:index")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filters"]["source"], "demo")
        self.assertContains(response, "Fictional sales history")
        self.assertContains(response, '<option value="demo" selected>Sales</option>', html=True)
        self.assertNotContains(response, "Demo sales")
        self.assertEqual(response.context["stock"]["products"], 52)
        self.assertEqual(response.context["stock"]["skus"], 53)
        stock = response.context["stock"]
        self.assertEqual(sum(row["segment"].skus for row in stock["segments"]), stock["skus"])
        self.assertEqual(sum(row["segment"].available for row in stock["segments"]), stock["available"])
        segments = {row["segment"].key: row["segment"].skus for row in stock["segments"]}
        self.assertEqual(segments["deep-colours"], 9)
        self.assertEqual(segments["hand-painted"], 7)
        self.assertNotIn("hand-printed", segments)
        self.assertGreater(response.context["sales"]["month"].gross, 0)
        self.assertGreater(response.context["plan"]["eligible"], 0)
        short = self.client.get(url, {"source": "demo", "period": "day", "lead_days": 1, "buffer_days": 0})
        long = self.client.get(url, {"source": "demo", "period": "month", "lead_days": 90, "buffer_days": 14})
        self.assertEqual(len(short.context["sales"]["chart"]), 14)
        self.assertEqual(len(long.context["sales"]["chart"]), 6)
        self.assertTrue(long.context["sales"]["chart"][-1]["partial"])
        self.assertFalse(long.context["sales"]["chart"][-2]["partial"])
        self.assertGreater(long.context["plan"]["reorder_units"], short.context["plan"]["reorder_units"])
        self.assertContains(long, 'data-restock-segment="Hand Painted"')
        self.assertContains(long, "data-restock-filters")
        self.assertFalse(Order.objects.exists())
        self.assertFalse(PaymentAttempt.objects.exists())

        recorded = self.client.get(url, {"source": "recorded"})
        self.assertEqual(recorded.context["sales"]["month"].gross, 0)
        self.assertEqual(recorded.context["plan"]["eligible"], 0)
        self.assertContains(recorded, "No variants have enough recorded demand")

    def make_order(self, state, total="860.00"):
        amount = Decimal(total)
        return Order.objects.create(
            customer=self.customer, checkout_key=uuid4(), recipient="Test recipient", phone="01700000000",
            address="Test address", city="Dhaka", postcode="1000", subtotal=amount - 60, delivery_fee=60,
            total=amount, payment_state=state,
        )

    def test_financial_rows_use_payment_confirmation_and_count_each_order_once(self):
        today = date(2026, 12, 4)
        confirmed_at = datetime(2026, 12, 3, 19, 30, tzinfo=utc_timezone.utc)
        old_checkout = datetime(2026, 11, 30, 9, tzinfo=utc_timezone.utc)
        first = Variant.objects.get(sku="DRP-001-IND")
        second = Variant.objects.get(sku="DRP-002-RIV")
        for _ in range(2):
            order = self.make_order(PaymentState.PAID)
            Order.objects.filter(pk=order.pk).update(created_at=old_checkout)
            event = DeliveryEvent.objects.create(order=order, state=DeliveryState.CONFIRMED)
            DeliveryEvent.objects.filter(pk=event.pk).update(created_at=confirmed_at)
            for variant, quantity, price in ((first, 1, 200), (second, 2, 300)):
                OrderLine.objects.create(order=order, variant=variant, product_name=variant.product.name,
                                         variant_label=variant.label, sku=variant.sku, price=price, quantity=quantity)
            PaymentAttempt.objects.create(order=order, mode=PaymentAttempt.Mode.SIMULATOR, state=PaymentState.PAID)
            PaymentAttempt.objects.create(order=order, mode=PaymentAttempt.Mode.SANDBOX, state=PaymentState.REVIEW)
        self.make_order(PaymentState.PENDING)
        self.make_order(PaymentState.PAID)  # no confirmation event
        force_admin_login(self.client, self.seller)
        with patch("apps.shop_admin.site.timezone.localdate", return_value=today):
            response = self.client.get(reverse("admin:index"), {"period": "day"})
            self.assertEqual(response.context["filters"]["source"], "recorded")
            totals = response.context["sales"]["summaries"][0][2]
            self.assertEqual((totals.orders, totals.units), (2, 6))
            self.assertEqual((totals.merchandise, totals.delivery, totals.gross), (1600, 120, 1720))
            self.assertEqual(response.context["payments"]["review"], 2)
            self.assertEqual(response.context["payments"]["pending"], 1)
            self.assertEqual(recorded_history(today, include_forecast=True).weekly_units, {})
            export = self.client.get(reverse("admin:sales_csv"), {"source": "recorded", "period": "day"})
            self.assertContains(export, "recorded,2026-12-04,2026-12-04,2,6,1600.00,120.00,1720.00")
            self.assertIn("attachment", export["Content-Disposition"])
        flagged = self.client.get(reverse("admin:orders_order_changelist"), {"needs_review": "yes"})
        self.assertEqual(flagged.context["cl"].result_count, 2)

    def test_recorded_forecast_excludes_the_current_week_and_accounts_for_reserved_stock(self):
        today = date(2026, 12, 4)
        monday = datetime(2026, 11, 30, 10, tzinfo=utc_timezone.utc)
        variant = Variant.objects.get(sku="DRP-001-IND")
        Variant.objects.filter(pk=variant.pk).update(on_hand=4, reserved=2)
        for weeks_ago in range(9):
            quantity = 20 if weeks_ago == 0 else 2
            order = self.make_order(PaymentState.PAID, str(variant.price * quantity + 60))
            event = DeliveryEvent.objects.create(order=order, state=DeliveryState.CONFIRMED)
            DeliveryEvent.objects.filter(pk=event.pk).update(created_at=monday - timedelta(weeks=weeks_ago))
            OrderLine.objects.create(
                order=order, variant=variant, product_name=variant.product.name, variant_label=variant.label,
                sku=variant.sku, price=variant.price, quantity=quantity,
            )

        force_admin_login(self.client, self.seller)
        with patch("apps.shop_admin.site.timezone.localdate", return_value=today):
            response = self.client.get(reverse("admin:index"), {"source": "recorded"})
        plan = response.context["plan"]
        self.assertEqual(plan["eligible"], 1)
        self.assertEqual(plan["forecast_units"], 8)
        self.assertEqual(plan["projected_merchandise"], Decimal("6000.00"))
        row, = plan["rows"]
        self.assertEqual((row["variant"].sku, row["target"], row["reorder"]), (variant.sku, 6, 4))

    def test_seller_adds_product_edits_stock_and_archives_with_existing_admin_forms(self):
        force_admin_login(self.client, self.seller)
        category = Category.objects.get(slug="plains")
        fields = {
            "name": "Admin Test Lungi", "slug": "admin-test", "category": category.pk, "description": "Test cloth",
            "fabric": "Cotton", "occasion": "Everyday", "width_cm": 125, "length_cm": 210,
            "care": "Wash gently.", "active": "on", "position": 100,
            "variants-TOTAL_FORMS": 1, "variants-INITIAL_FORMS": 0, "variants-MIN_NUM_FORMS": 0,
            "variants-MAX_NUM_FORMS": 1000, "variants-0-sku": "ADMIN-TEST",
            "variants-0-label": "Indigo", "variants-0-swatch": "#263B5E", "variants-0-price": "710.00",
            "variants-0-on_hand": 5, "_save": "Save",
        }
        created = self.client.post(reverse("admin:catalog_product_add"), fields)
        self.assertEqual(created.status_code, 302)
        product = Product.objects.get(slug="admin-test")
        variant = product.variants.get()
        Variant.objects.filter(pk=variant.pk).update(reserved=3)

        edit_url = reverse("admin:catalog_variant_change", args=[variant.pk])
        edit = {
            "product": product.pk, "sku": variant.sku, "label": variant.label, "swatch": variant.swatch,
            "price": "740.00", "on_hand": 8,
            "gallery_photos-TOTAL_FORMS": 0, "gallery_photos-INITIAL_FORMS": 0,
            "gallery_photos-MIN_NUM_FORMS": 0, "gallery_photos-MAX_NUM_FORMS": 1000, "_save": "Save",
        }
        self.assertEqual(self.client.post(edit_url, edit).status_code, 302)
        invalid = self.client.post(edit_url, {**edit, "on_hand": 2})
        self.assertContains(invalid, "At least 3 units are already reserved.")
        variant.refresh_from_db()
        self.assertEqual((variant.price, variant.on_hand, variant.available), (Decimal("740.00"), 8, 5))
        low = self.client.get(reverse("admin:catalog_variant_changelist"), {"availability": "low"})
        self.assertContains(low, "ADMIN-TEST")
        url = reverse("admin:catalog_product_changelist")
        for action, active in (("archive_selected", False), ("restore_selected", True)):
            result = self.client.post(url, {"action": action, "_selected_action": product.pk, "index": 0})
            self.assertEqual(result.status_code, 302)
            product.refresh_from_db()
            self.assertEqual(product.active, active)
            self.assertEqual(self.client.get(product.get_absolute_url()).status_code, 200 if active else 404)
            detail = self.client.get(reverse("admin:catalog_product_change", args=[product.pk]))
            (self.assertContains if active else self.assertNotContains)(detail, "View on site")

    def test_sample_purchases_feed_the_forecast_and_touch_nothing_else(self):
        today = date(2026, 12, 24)
        variant = Variant.objects.get(sku="DRP-001-IND")
        order = self.make_order(PaymentState.PAID)
        event = DeliveryEvent.objects.create(order=order, state=DeliveryState.CONFIRMED)
        DeliveryEvent.objects.filter(pk=event.pk).update(created_at=datetime(2026, 12, 10, 6, tzinfo=utc_timezone.utc))
        OrderLine.objects.create(order=order, variant=variant, product_name="Lungi", variant_label="Indigo",
                                 sku=variant.sku, price=400, quantity=2)
        force_admin_login(self.client, self.seller)

        def others():
            models = [model for model in apps.get_models() if model.__name__ not in (
                "SamplePurchase", "SamplePurchaseLine", "Session",
            )]
            return {model: sorted(map(repr, model.objects.values_list())) for model in models}

        def dashboard(**query):
            with patch("django.utils.timezone.localdate", return_value=today):
                return self.client.get(reverse("admin:index"), query)

        def seed(*arguments):
            with patch("django.utils.timezone.localdate", return_value=today):
                call_command("seed_sales", *arguments, stdout=StringIO())

        recorded = dashboard(source="recorded")
        before = others()
        self.assertEqual(recorded.context["plan"]["eligible"], 0)
        self.assertEqual(dashboard(source="combined").context["filters"]["source"], "recorded")

        seed()
        count = SamplePurchase.objects.count()
        self.assertGreater(count, 3000)
        days = set(SamplePurchase.objects.values_list("bought_at__date", flat=True))
        self.assertEqual((min(days), max(days), len(days)), (date(2026, 7, 1), date(2026, 12, 23), 176))
        lines = set(SamplePurchaseLine.objects.values_list("purchase__number", "variant__sku", "quantity"))
        seed()
        self.assertEqual(SamplePurchase.objects.count(), count)
        self.assertEqual(others(), before)

        combined = dashboard()
        self.assertEqual(combined.context["filters"]["source"], "combined")
        self.assertContains(combined, "fictional sample purchases, 1 Jul to 23 Dec 2026")
        self.assertGreater(combined.context["plan"]["eligible"], 45)
        self.assertGreater(combined.context["plan"]["reorder_units"], 0)
        after = dashboard(source="recorded")
        for key in ("sales", "plan", "payments", "open_orders"):
            self.assertEqual(str(after.context[key]), str(recorded.context[key]))
        month = combined.context["sales"]["month"]
        start = datetime(2026, 11, 30, 18, tzinfo=utc_timezone.utc)  # 1 December in Dhaka
        samples = SamplePurchase.objects.filter(bought_at__gte=start)
        sold = SamplePurchaseLine.objects.filter(purchase__in=samples)
        self.assertEqual(month.orders, samples.count() + 1)
        self.assertEqual(month.units, sum(line.quantity for line in sold) + 2)
        self.assertEqual(month.gross, sum(line.price * line.quantity for line in sold) + 60 * samples.count() + 860)
        with patch("django.utils.timezone.localdate", return_value=today):
            csv_file = self.client.get(reverse("admin:sales_csv"), {"period": "month"}).content.decode()
        self.assertIn(f"combined,2026-12-01,2026-12-24,{month.orders},{month.units}", csv_file)

        listing = reverse("admin:orders_samplepurchase_changelist")
        self.assertContains(self.client.get(listing), "fictional")
        self.assertEqual(self.client.get(reverse("admin:orders_samplepurchase_add")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:orders_order_changelist")).context["cl"].result_count, 1)

        seed("--clear")
        self.assertFalse(SamplePurchaseLine.objects.exists())
        self.assertEqual(others(), before)
        self.assertEqual(dashboard().context["filters"]["source"], "recorded")
        seed()  # The same history comes back.
        self.assertEqual(lines, set(SamplePurchaseLine.objects.values_list("purchase__number", "variant__sku", "quantity")))
