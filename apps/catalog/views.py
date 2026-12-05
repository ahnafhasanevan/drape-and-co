from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.cart.services import DELIVERY_FEE

from .forms import FinderForm, ShopForm
from .models import Category, SavedProduct, StorePage, WelcomeSlide
from .services import (
    annotated_products, collection_cards, rank_lungis, search_products, try_on_texture_url, variant_photos,
    visible_collections,
)


LANDING_SCENES = (
    ("Studio", "img/arrival-atelier.webp", "Two models wearing checked and copper-striped lungis in a textile studio"),
    ("Courtyard", "img/arrival-courtyard.webp", "A man walking through a courtyard in an indigo batik lungi"),
    ("Riverside", "img/arrival-riverside.webp", "A man seated by the river wearing a solid charcoal lungi"),
)


@require_safe
def welcome(request):
    return render(request, "catalog/welcome.html", {"scenes": LANDING_SCENES})


def home(request):
    featured = visible_collections().filter(cover_product_id__isnull=False).first()
    slides = list(WelcomeSlide.objects.filter(active=True).select_related("collection"))
    return render(request, "catalog/home.html", {
        "products": search_products({}, collection=featured)[:4], "featured": featured,
        "collections": collection_cards(navigation_only=True), "slides": slides,
    })


def shop(request, collection_slug=None):
    available_collections = visible_collections()
    if collection_slug == "hand-printed" and not available_collections.filter(slug=collection_slug).exists():
        collection = get_object_or_404(available_collections, slug="hand-painted")
        query = request.GET.urlencode()
        return redirect(f"{collection.get_absolute_url()}?{query}" if query else collection.get_absolute_url())
    collection = get_object_or_404(available_collections, slug=collection_slug) if collection_slug else None
    form = ShopForm(request.GET)
    products = search_products(form.cleaned_data, collection=collection) if form.is_valid() else annotated_products().none()
    page = Paginator(products, 8).get_page(request.GET.get("page"))
    return render(request, "catalog/shop.html", {
        "form": form, "products": page.object_list, "page_obj": page, "collection": collection,
    })


def collections(request):
    return render(request, "catalog/collections.html", {"collections": collection_cards()})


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
    saved = request.user.is_authenticated and product.saved_entries.filter(customer=request.user).exists()
    photos = variant_photos(selected)
    requested_photo = request.GET.get("photo")
    photo_index = next((index for index, photo in enumerate(photos) if photo.key == requested_photo), 0)
    try_on_colours = [
        {"variant": variant, "texture_url": try_on_texture_url(variant)} for variant in variants
    ]
    return render(request, "catalog/detail.html", {
        "product": product, "variants": variants, "selected_variant": selected,
        "photos": photos, "selected_photo": photos[photo_index] if photos else None,
        "previous_photo": photos[photo_index - 1] if len(photos) > 1 else None,
        "next_photo": photos[(photo_index + 1) % len(photos)] if len(photos) > 1 else None,
        "try_on_colours": try_on_colours,
        "saved": saved, "related_products": search_products({"category": product.category}).exclude(pk=product.pk)[:4],
    })


def finder(request):
    submitted = bool(request.GET)
    form = FinderForm(request.GET if submitted else None)
    matches = rank_lungis(**form.cleaned_data) if form.is_valid() else []
    return render(request, "catalog/finder.html", {
        "form": form, "submitted": submitted, "matches": matches,
    })


@login_required
@never_cache
@require_safe
def saved_products(request):
    page = Paginator(search_products({}, customer=request.user), 8).get_page(request.GET.get("page"))
    return render(request, "catalog/saved.html", {"page_obj": page})


@login_required
@require_POST
def change_saved_product(request, slug):
    product = get_object_or_404(annotated_products(), slug=slug)
    action = request.POST.get("action")
    if action == "save":
        SavedProduct.objects.get_or_create(customer=request.user, product=product)
        messages.success(request, "Added to your saved items.")
    elif action == "remove":
        SavedProduct.objects.filter(customer=request.user, product=product).delete()
        messages.success(request, "Removed from your saved items.")
    else:
        return HttpResponseBadRequest("Choose save or remove.")
    if request.POST.get("source") == "saved":
        return redirect("catalog:saved_products")
    sku = request.POST.get("sku")
    if sku and product.variants.filter(sku=sku).exists():
        return redirect(f"{product.get_absolute_url()}?sku={sku}")
    return redirect(product)


def store_page(request, slug):
    page = get_object_or_404(StorePage, slug=slug)
    return render(request, "catalog/store_page.html", {
        "page": page, "delivery_fee": DELIVERY_FEE, "payment_mode": settings.PAYMENT_MODE,
    })


def sitemap(request):
    return render(request, "catalog/sitemap.html", {
        "collections": visible_collections(), "categories": Category.objects.all(), "pages": StorePage.objects.all(),
    })
