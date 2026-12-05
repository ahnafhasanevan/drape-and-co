from django.contrib import admin, messages

from apps.payments.gateway import GatewayUnavailable, reconcile_attempt

from .models import DeliveryEvent, Order, OrderLine, PaymentAttempt, PaymentState
from .services import advance_delivery, payment_review_orders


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


class DeliveryEventInline(ReadOnlyInline):
    model = DeliveryEvent
    fields = ("state", "created_at", "actor")
    readonly_fields = fields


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


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("reference", "customer", "total", "payment_state", "delivery_state", "created_at")
    list_filter = (PaymentReviewFilter, "payment_state", "delivery_state")
    search_fields = ("=id", "customer__username", "recipient")
    list_select_related = ("customer",)
    inlines = (OrderLineInline, PaymentAttemptInline, DeliveryEventInline)
    actions = ("advance_orders", "reconcile_orders")
    fields = (
        "id", "customer", "recipient", "phone", "address", "city", "postcode",
        "subtotal", "delivery_fee", "total", "currency", "payment_state", "delivery_state", "created_at",
    )
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Advance selected paid orders one delivery step", permissions=["change"])
    def advance_orders(self, request, queryset):
        count = sum(advance_delivery(order, request.user) for order in queryset)
        self.message_user(request, f"Updated the delivery status for {count} order(s).")

    @admin.action(description="Check selected orders with SSLCOMMERZ", permissions=["change"])
    def reconcile_orders(self, request, queryset):
        checked = unavailable = 0
        for order in queryset.iterator():
            for attempt in order.payment_attempts.filter(mode=PaymentAttempt.Mode.SANDBOX).exclude(state=PaymentState.PAID):
                try:
                    reconcile_attempt(attempt)
                except GatewayUnavailable:
                    unavailable += 1
                else:
                    checked += 1
        self.message_user(request, f"Checked {checked} payment(s). {unavailable} could not be checked.",
                          level=messages.WARNING if unavailable else messages.SUCCESS)
