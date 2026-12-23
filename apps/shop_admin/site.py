import csv

from django import forms
from django.conf import settings
from django.contrib.admin import AdminSite
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.urls import path
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_safe

from apps.catalog.models import Product, Variant
from apps.messaging.models import Conversation
from apps.messaging.services import awaiting_reply, serves_inbox
from apps.orders.models import DeliveryState, Order, PaymentAttempt, PaymentState

from .reporting import (
    SALES_PERIODS, SALES_SOURCES, confirmed_sales, demo_history, inventory_plan, inventory_snapshot,
    payment_overview, recorded_history, reporting_variants, sales_report,
)


class DashboardFilters(forms.Form):
    source = forms.ChoiceField(choices=SALES_SOURCES, required=False)
    period = forms.ChoiceField(choices=SALES_PERIODS, required=False)
    lead_days = forms.IntegerField(required=False, min_value=1, max_value=90)
    buffer_days = forms.IntegerField(required=False, min_value=0, max_value=30)


class ShopAdminSite(AdminSite):
    site_header = "Drape & Co. administration"
    site_title = "Drape & Co."
    index_title = "Admin dashboard"
    index_template = "admin/shop_dashboard.html"
    login_template = "admin/shop_login.html"

    def get_urls(self):
        return [path("sales.csv", self.admin_view(self.sales_csv), name="sales_csv"), *super().get_urls()]

    def report_access(self, request):
        inventory = all(self.get_model_admin(model).has_view_permission(request) for model in (Product, Variant))
        orders = self.get_model_admin(Order).has_view_permission(request)
        return {
            "inventory": inventory, "orders": orders, "messages": serves_inbox(request.user),
            "sales": orders and request.user.has_perm("orders.view_orderline"),
            "payments": orders and request.user.has_perm("orders.view_paymentattempt"),
        }

    def report_filters(self, request, access):
        form = DashboardFilters(request.GET)
        form.is_valid()
        values = form.cleaned_data
        source = "recorded"
        if access["inventory"] and access["sales"]:
            source = values.get("source") or ("recorded" if confirmed_sales().exists() else "demo")
        return {
            "source": source, "period": values.get("period") or "week",
            "lead_days": values.get("lead_days") or 14,
            "buffer_days": 7 if values.get("buffer_days") is None else values["buffer_days"],
            "errors": form.errors,
        }

    @method_decorator(require_safe)
    def index(self, request, extra_context=None):
        access = self.report_access(request)
        filters = self.report_filters(request, access)
        today = timezone.localdate()
        variants = reporting_variants() if access["inventory"] else []
        stock = inventory_snapshot(variants) if access["inventory"] else None
        report = plan = None
        if access["sales"]:
            if filters["source"] == "demo":
                history = demo_history(today, variants)
            else:
                history = recorded_history(today, include_forecast=access["inventory"])
            report = sales_report(history.daily, today, filters["period"])
            if stock:
                plan = inventory_plan(
                    variants, stock["by_variant"], history.weekly_units, today,
                    filters["lead_days"], filters["buffer_days"],
                )

        context = {
            "access": access, "filters": filters, "source_choices": SALES_SOURCES, "period_choices": SALES_PERIODS,
            "report_date": today, "stock": stock, "sales": report, "plan": plan,
            "payments": payment_overview() if access["payments"] else None,
            "open_orders": Order.objects.filter(payment_state=PaymentState.PAID).exclude(
                delivery_state=DeliveryState.DELIVERED,
            ).count() if access["orders"] else None,
            "waiting_messages": awaiting_reply(Conversation.objects.all()).count() if access["messages"] else None,
            "payment_environment": dict(PaymentAttempt.Mode.choices).get(settings.PAYMENT_MODE, "Checkout"),
        }
        return super().index(request, extra_context={**context, **(extra_context or {})})

    @method_decorator(require_safe)
    def sales_csv(self, request):
        access = self.report_access(request)
        if not access["sales"]:
            raise PermissionDenied
        filters = self.report_filters(request, access)
        today = timezone.localdate()
        history = (
            demo_history(today, reporting_variants()) if filters["source"] == "demo" else recorded_history(today)
        )
        rows = sales_report(history.daily, today, filters["period"])["buckets"]
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="drape-sales-{filters["source"]}-{today}.csv"'
        writer = csv.writer(response)
        writer.writerow((
            "source", "period_start", "period_end", "orders", "units", "merchandise_bdt", "delivery_bdt", "gross_paid_bdt",
        ))
        for row in rows:
            total = row["totals"]
            writer.writerow((
                filters["source"], row["start"], row["end"], total.orders, total.units,
                total.merchandise, total.delivery, total.gross,
            ))
        return response
