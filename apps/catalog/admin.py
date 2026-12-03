from django.contrib import admin

from .forms import VariantAdminForm
from .models import Category, Product, Variant


class StableSlugAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        return ("slug",) if obj else ()

    def get_prepopulated_fields(self, request, obj=None):
        return {} if obj else {"slug": ("name",)}


@admin.register(Category)
class CategoryAdmin(StableSlugAdmin):
    search_fields = ("name",)


class VariantInline(admin.StackedInline):
    model = Variant
    form = VariantAdminForm
    extra = 0
    readonly_fields = ("reserved",)


@admin.register(Product)
class ProductAdmin(StableSlugAdmin):
    list_display = ("name", "category", "fabric", "active")
    list_filter = ("active", "category", "fabric")
    list_select_related = ("category",)
    search_fields = ("name", "variants__sku")
    inlines = [VariantInline]


@admin.register(Variant)
class VariantAdmin(admin.ModelAdmin):
    form = VariantAdminForm
    list_display = ("sku", "product", "label", "price", "on_hand", "reserved")
    list_select_related = ("product",)
    search_fields = ("sku", "product__name")
    readonly_fields = ("reserved",)
