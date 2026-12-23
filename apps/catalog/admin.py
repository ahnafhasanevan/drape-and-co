from django.contrib import admin, messages
from django.db.models import F

from .forms import CollectionAdminForm, VariantAdminForm, VariantPhotoAdminForm, WelcomeSlideAdminForm
from .models import Category, Collection, Product, StorePage, Variant, VariantPhoto, WelcomeSlide


class StableSlugAdmin(admin.ModelAdmin):
    slug_source = "name"

    def get_readonly_fields(self, request, obj=None):
        return ("slug",) if obj else ()

    def get_prepopulated_fields(self, request, obj=None):
        return {} if obj else {"slug": (self.slug_source,)}

    def get_view_on_site_url(self, obj=None):
        # Archived products and hidden collections have no storefront page to open.
        return super().get_view_on_site_url(obj) if getattr(obj, "active", True) else None


@admin.register(Category)
class CategoryAdmin(StableSlugAdmin):
    search_fields = ("name",)


@admin.register(Collection)
class CollectionAdmin(StableSlugAdmin):
    form = CollectionAdminForm
    list_display = ("name", "active", "show_in_navigation", "position")
    list_filter = ("active", "show_in_navigation")
    search_fields = ("name",)
    filter_horizontal = ("categories", "products")


@admin.register(WelcomeSlide)
class WelcomeSlideAdmin(admin.ModelAdmin):
    form = WelcomeSlideAdminForm
    list_display = ("title", "collection", "active", "position")
    list_filter = ("active",)
    list_select_related = ("collection",)
    search_fields = ("title",)


@admin.register(StorePage)
class StorePageAdmin(StableSlugAdmin):
    slug_source = "title"
    list_display = ("title", "slug")
    search_fields = ("title",)


class VariantInline(admin.StackedInline):
    model = Variant
    form = VariantAdminForm
    extra = 0
    readonly_fields = ("reserved",)

    def get_extra(self, request, obj=None, **kwargs):
        return 1 if obj is None else 0

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset.select_for_update().order_by("pk") if request.method == "POST" else queryset


@admin.register(Product)
class ProductAdmin(StableSlugAdmin):
    list_display = ("name", "category", "fabric", "active")
    list_filter = ("active", "category", "fabric")
    list_select_related = ("category",)
    search_fields = ("name", "variants__sku")
    inlines = [VariantInline]
    actions = ("archive_selected", "restore_selected")

    @admin.action(description="Archive selected products", permissions=["change"])
    def archive_selected(self, request, queryset):
        count = queryset.filter(active=True).update(active=False)
        self.message_user(request, f"Archived {count} product(s).", messages.SUCCESS)

    @admin.action(description="Restore selected products to the shop", permissions=["change"])
    def restore_selected(self, request, queryset):
        count = queryset.filter(active=False).update(active=True)
        self.message_user(request, f"Restored {count} product(s).", messages.SUCCESS)


class VariantPhotoInline(admin.TabularInline):
    model = VariantPhoto
    form = VariantPhotoAdminForm
    extra = 0


class StockAvailabilityFilter(admin.SimpleListFilter):
    title = "available stock"
    parameter_name = "availability"

    def lookups(self, request, model_admin):
        return (
            ("low", "1 to 5 available"),
            ("out", "Out of stock"),
            ("reserved", "Has reservations"),
        )

    def queryset(self, request, queryset):
        if self.value() == "low":
            return queryset.filter(product__active=True, available_stock__range=(1, 5))
        if self.value() == "out":
            return queryset.filter(product__active=True, available_stock=0)
        if self.value() == "reserved":
            return queryset.filter(reserved__gt=0)
        return queryset


@admin.register(Variant)
class VariantAdmin(admin.ModelAdmin):
    form = VariantAdminForm
    list_display = ("sku", "product", "label", "price", "on_hand", "reserved", "stock_available")
    list_filter = (StockAvailabilityFilter, "product__active", "product__category")
    list_select_related = ("product",)
    search_fields = ("sku", "product__name")
    readonly_fields = ("reserved",)
    inlines = [VariantPhotoInline]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(available_stock=F("on_hand") - F("reserved"))

    @admin.display(description="Available", ordering="available_stock")
    def stock_available(self, variant):
        return variant.available_stock

    def get_object(self, request, object_id, from_field=None):
        variant = super().get_object(request, object_id, from_field)
        if variant is not None and request.method == "POST":
            return Variant.objects.select_for_update().filter(pk=variant.pk).first()
        return variant
