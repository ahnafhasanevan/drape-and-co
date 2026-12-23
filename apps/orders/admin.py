from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import path, reverse
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.messaging.services import serves_inbox
from apps.payments.gateway import GatewayUnavailable, reconcile_attempt

from .models import DeliveryEvent, Order, OrderLine, PaymentAttempt, PaymentState
from .services import RETRYABLE, advance_delivery, payment_review_orders
from .stages import STAFF_LABELS, next_stage, staff_label, stage_number, stage_steps


class PlainNamesMixin:
    """Django links people to their account page, which sellers may not open. They get the name alone."""
    plain_names = {"customer": "customer_name", "actor": "actor_name"}

    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        if request.user.has_perm("accounts.view_user") or request.user.has_perm("accounts.change_user"):
            return fields
        return tuple(self.plain_names.get(field, field) for field in fields)

    def get_readonly_fields(self, request, obj=None):
        return self.get_fields(request, obj)

    @admin.display(description="Customer")
    def customer_name(self, order):
        return order.customer.username

    @admin.display(description="Actor", empty_value="-")
    def actor_name(self, event):
        return event.actor.username if event.actor else None


class ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class OrderLineInline(ReadOnlyInline):
    model = OrderLine
    fields = ("product_name", "variant_label", "sku", "price", "quantity")
    readonly_fields = fields


class DeliveryEventInline(PlainNamesMixin, ReadOnlyInline):
    model = DeliveryEvent
    fields = ("stage", "created_at", "actor")
    readonly_fields = fields

    @admin.display(description="Shipping stage")
    def stage(self, event):
        return staff_label(event.state)


class PaymentAttemptInline(ReadOnlyInline):
    model = PaymentAttempt
    fields = ("id", "mode", "state", "created_at")
    readonly_fields = fields


class PaymentReviewFilter(admin.SimpleListFilter):
    title = "payment flags"
    parameter_name = "needs_review"

    def lookups(self, request, model_admin):
        if request.user.has_perm("orders.view_paymentattempt"):
            return (("yes", "Needs payment review"),)
        return ()

    def queryset(self, request, queryset):
        if self.value() == "yes" and request.user.has_perm("orders.view_paymentattempt"):
            return payment_review_orders(queryset)
        return queryset


class ShippingStageFilter(admin.SimpleListFilter):
    title = "shipping stage"
    parameter_name = "stage"

    def lookups(self, request, model_admin):
        return tuple(STAFF_LABELS.items())

    def queryset(self, request, queryset):
        return queryset.filter(delivery_state=self.value()) if self.value() in STAFF_LABELS else queryset


def check_payments(orders):
    """Ask SSLCOMMERZ about every unpaid sandbox attempt. Returns (checked, unavailable)."""
    checked = unavailable = 0
    for order in orders:
        for attempt in order.payment_attempts.filter(mode=PaymentAttempt.Mode.SANDBOX).exclude(state=PaymentState.PAID):
            try:
                reconcile_attempt(attempt)
            except GatewayUnavailable:
                unavailable += 1
            else:
                checked += 1
    return checked, unavailable


@admin.register(Order)
class OrderAdmin(PlainNamesMixin, admin.ModelAdmin):
    # Order number, stage and next action come first, so they stay visible on narrow screens.
    list_display = ("reference", "shipping_stage", "payment", "customer", "total", "created_at")
    list_filter = (PaymentReviewFilter, "payment_state", ShippingStageFilter)
    search_fields = ("=id", "customer__username", "recipient")
    list_select_related = ("customer",)
    inlines = (OrderLineInline, PaymentAttemptInline, DeliveryEventInline)
    actions = ("advance_orders", "reconcile_orders")
    fields = (
        "id", "customer", "recipient", "phone", "address", "city", "postcode",
        "subtotal", "delivery_fee", "total", "currency", "payment_state", "delivery_stage", "created_at",
    )
    readonly_fields = fields
    # The storefront order page belongs to the buyer and answers 404 for everyone else.
    view_on_site = False

    class Media:
        css = {"all": ("css/admin-orders.css",)}
        js = ("js/admin-orders.js",)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        return [
            path("<uuid:reference>/stage/", self.admin_site.admin_view(self.stage_view), name="orders_order_stage"),
            path("<uuid:reference>/payment/", self.admin_site.admin_view(self.payment_view), name="orders_order_payment"),
            *super().get_urls(),
        ]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("payment_attempts")

    def get_list_display(self, request):
        # The menu depends on the viewer's permissions and returns to the current filters,
        # so its column is built for each request.
        next_url = request.get_full_path()

        @admin.display(description="Process")
        def process(order):
            return self.render_cells(request, order, next_url)["process"]

        return (*self.list_display[:2], process, *self.list_display[2:])

    @admin.display(description="Payment", ordering="payment_state")
    def payment(self, order):
        return render_to_string("admin/orders/order/_payment.html", {"order": order})

    @admin.display(description="Shipping stage", ordering="delivery_state")
    def shipping_stage(self, order):
        return render_to_string("admin/orders/order/_stage.html", {
            "order": order, "label": self.delivery_stage(order), "reached": stage_number(order),
            "steps": stage_steps(order),
        })

    @admin.display(description="Shipping stage")
    def delivery_stage(self, order):
        return "Nothing to ship" if order.payment_state in RETRYABLE else staff_label(order.delivery_state)

    def render_cells(self, request, order, next_url, on_order_page=False):
        can_change = self.has_change_permission(request, order)
        return {
            "payment": self.payment(order),
            "stage": self.shipping_stage(order),
            "process": render_to_string("admin/orders/order/_process.html", {
                "order": order, "steps": stage_steps(order), "next_stage": next_stage(order),
                "can_change": can_change, "can_message": serves_inbox(request.user), "next_url": next_url,
                "on_order_page": on_order_page,
                "can_check_payment": can_change and order.payment_state != PaymentState.PAID and any(
                    attempt.mode == PaymentAttempt.Mode.SANDBOX for attempt in order.payment_attempts.all()
                ),
            }),
        }

    def render_change_form(self, request, context, *args, obj=None, **kwargs):
        if obj is not None:
            context.update(
                steps=stage_steps(obj, obj.delivery_events.all()),
                process_menu=self.render_cells(request, obj, request.get_full_path(), on_order_page=True)["process"],
                # Nothing on this page is typed in. The menu changes the order.
                show_save=False, show_save_and_continue=False,
            )
        return super().render_change_form(request, context, *args, obj=obj, **kwargs)

    def _processed(self, request, reference, message, level):
        """Refresh one row for the dropdown, or return to the page when JavaScript is off."""
        next_url = request.GET.get("next", "")
        if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
            next_url = reverse("admin:orders_order_changelist")
        if request.headers.get("Accept") == "application/json":
            order = self.get_queryset(request).get(pk=reference)
            return JsonResponse({
                "message": message, "ok": level == messages.SUCCESS,
                "cells": self.render_cells(request, order, next_url),
            })
        self.message_user(request, message, level)
        return redirect(next_url)

    def _order_to_change(self, request, reference):
        order = get_object_or_404(Order, pk=reference)
        if not self.has_change_permission(request, order):
            raise PermissionDenied
        return order

    @method_decorator(require_POST)
    def stage_view(self, request, reference):
        order = self._order_to_change(request, reference)
        target = request.POST.get("stage", "")
        if advance_delivery(order, request.user, to=target):
            return self._processed(
                request, reference, f"{order} moved to {staff_label(target)}.", messages.SUCCESS,
            )
        return self._processed(
            request, reference, f"{order} was already updated or cannot move to that stage.", messages.WARNING,
        )

    @method_decorator(require_POST)
    def payment_view(self, request, reference):
        checked, unavailable = check_payments([self._order_to_change(request, reference)])
        if unavailable or not checked:
            return self._processed(request, reference, "SSLCOMMERZ could not check this payment.", messages.WARNING)
        return self._processed(request, reference, "Payment checked with SSLCOMMERZ.", messages.SUCCESS)

    @admin.action(description="Move selected paid orders to their next shipping stage", permissions=["change"])
    def advance_orders(self, request, queryset):
        count = sum(advance_delivery(order, request.user) for order in queryset)
        self.message_user(request, f"Updated the shipping stage for {count} order(s).")

    @admin.action(description="Check selected orders with SSLCOMMERZ", permissions=["change"])
    def reconcile_orders(self, request, queryset):
        checked, unavailable = check_payments(queryset)
        self.message_user(request, f"Checked {checked} payment(s). {unavailable} could not be checked.",
                          level=messages.WARNING if unavailable else messages.SUCCESS)
