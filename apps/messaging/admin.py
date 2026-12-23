"""The shop end of messaging: the customer inbox and replies inside the admin panel."""
from uuid import UUID

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import NoReverseMatch, path, reverse
from django.utils.decorators import method_decorator
from django.utils.html import format_html
from django.utils.text import Truncator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.orders.models import Order

from .models import Conversation
from .services import awaiting_reply, order_conversation, serves_inbox, with_latest_message
from .threads import blank_form, submit_message, thread_context, updates_response


class ReplyFilter(admin.SimpleListFilter):
    title = "reply status"
    parameter_name = "reply"

    def lookups(self, request, model_admin):
        return (("needed", "Needs a reply"), ("sent", "Replied"))

    def queryset(self, request, queryset):
        if self.value() in ("needed", "sent"):
            return queryset.filter(latest_from_shop=self.value() == "sent")
        return queryset


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("subject", "customer", "latest_message", "reply_status", "updated_at")
    list_filter = (ReplyFilter,)
    list_select_related = ("customer",)
    search_fields = ("subject", "customer__username", "messages__body")
    view_on_site = False

    class Media:
        css = {"all": ("css/admin-messages.css",)}

    def has_view_permission(self, request, obj=None):
        return serves_inbox(request.user)

    def has_module_permission(self, request):
        return serves_inbox(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return with_latest_message(super().get_queryset(request))

    def get_urls(self):
        view = self.admin_site.admin_view
        return [
            path("waiting/", view(self.waiting_view), name="messaging_conversation_waiting"),
            path("order/<uuid:reference>/", view(self.order_view), name="messaging_conversation_order"),
            path("<uuid:reference>/updates/", view(self.updates_view), name="messaging_conversation_updates"),
            *super().get_urls(),
        ]

    @admin.display(description="Latest message")
    def latest_message(self, conversation):
        return Truncator(conversation.latest_body).chars(90)

    @admin.display(description="Status", ordering="latest_from_shop")
    def reply_status(self, conversation):
        state, label = ("sent", "Replied") if conversation.latest_from_shop else ("needed", "Needs a reply")
        return format_html('<span class="reply-status is-{}">{}</span>', state, label)

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {"title": "Customer messages", **(extra_context or {})})

    def _conversation(self, request, reference):
        if not self.has_view_permission(request):
            raise PermissionDenied
        return get_object_or_404(Conversation.objects.select_related("customer"), pk=reference)

    def _topic_link(self, request, conversation):
        """Link the thread to the order or product it is about."""
        kind, _, key = conversation.topic_key.partition(":")
        model = {"order": "orders.order", "product": "catalog.product"}.get(kind)
        if not model or not request.user.has_perm("{}.view_{}".format(*model.split("."))):
            return None
        try:
            return reverse(f"admin:{model.replace('.', '_')}_change", args=[UUID(key) if kind == "order" else key])
        except (ValueError, NoReverseMatch):
            return None

    @method_decorator(never_cache)
    def change_view(self, request, object_id, form_url="", extra_context=None):
        try:
            reference = UUID(object_id)
        except ValueError:
            raise Http404 from None
        conversation = self._conversation(request, reference)
        form = blank_form()
        if request.method == "POST":
            form, sent, response = submit_message(request, conversation, shop_side=True)
            if response:
                return response
            if sent:
                return redirect("admin:messaging_conversation_change", conversation.pk)
        context = {
            **self.admin_site.each_context(request), **thread_context(request, conversation, form, shop_side=True),
            "opts": self.opts, "title": conversation.subject, "topic_link": self._topic_link(request, conversation),
            "media": self.media, **(extra_context or {}),
        }
        return TemplateResponse(request, "admin/messaging/conversation/thread.html", context)

    @method_decorator([never_cache, require_safe])
    def updates_view(self, request, reference):
        return updates_response(request, self._conversation(request, reference), shop_side=True)

    @method_decorator([never_cache, require_safe])
    def waiting_view(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied
        return JsonResponse({"count": awaiting_reply(Conversation.objects.all()).count()})

    @method_decorator(require_POST)
    def order_view(self, request, reference):
        """Open the thread about an order, so the shop can write first."""
        order = get_object_or_404(Order.objects.select_related("customer"), pk=reference)
        if not self.has_view_permission(request) or not request.user.has_perm("orders.view_order"):
            raise PermissionDenied
        return redirect("admin:messaging_conversation_change", order_conversation(order).pk)
