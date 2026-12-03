from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from .forms import FinderForm, ShopForm
from .models import Category
from .services import annotated_products, rank_lungis, search_products


def home(request):
    products = list(search_products({})[:6])
    return render(request, "catalog/home.html", {
        "products": products,
        "featured": products[0] if products else None,
        "categories": Category.objects.all(),
    })


def shop(request):
    form = ShopForm(request.GET)
    products = search_products(form.cleaned_data) if form.is_valid() else annotated_products().none()
    page = Paginator(products, 8).get_page(request.GET.get("page"))
    preserved = request.GET.copy()
    preserved.pop("page", None)
    return render(request, "catalog/shop.html", {
        "form": form, "products": page.object_list, "page_obj": page,
        "categories": Category.objects.all(), "filter_query": preserved.urlencode(),
    })


def detail(request, slug):
    product = get_object_or_404(annotated_products(), slug=slug)
    variants = list(product.variants.order_by("price", "sku"))
    if not variants:
        raise Http404
    sku = request.GET.get("sku")
    if sku:
        selected = next((variant for variant in variants if variant.sku == sku), None)
        if selected is None:
            raise Http404
    else:
        selected = next((variant for variant in variants if variant.available), variants[0])
    product._display_variants = [selected]
    return render(request, "catalog/detail.html", {
        "product": product, "variants": variants, "selected_variant": selected,
    })


def finder(request):
    submitted = bool(request.GET)
    form = FinderForm(request.GET if submitted else None)
    matches = rank_lungis(**form.cleaned_data) if form.is_valid() else []
    return render(request, "catalog/finder.html", {
        "form": form, "submitted": submitted, "matches": matches,
    })
