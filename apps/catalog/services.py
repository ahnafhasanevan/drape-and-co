from dataclasses import dataclass

from django.db.models import Avg, Case, Count, Exists, F, OuterRef, Prefetch, Q, Subquery, Value, When
from django.templatetags.static import static

from .models import Collection, Product, Variant


PRODUCT_VIEWS = (
    ("full", "Full cloth"),
    ("drape", "Draped view"),
    ("detail", "Weave close-up"),
    ("fold", "Folded angle"),
)


@dataclass(frozen=True)
class CatalogPhoto:
    key: str
    url: str
    label: str
    alt_text: str


def variant_photos(variant):
    alt = f"{variant.product.name}, {variant.label}"
    photos = []
    if variant.image:
        photos.append(CatalogPhoto("main", variant.image.url, "Product photo", alt))
    elif variant.art_key:
        photos.append(CatalogPhoto("main", static(f"img/{variant.art_key}.webp"), "Product photo", alt))

    uploads = list(variant.gallery_photos.all())
    if uploads:
        photos.extend(
            CatalogPhoto(f"photo-{photo.pk}", photo.image.url, photo.label, photo.alt_text or f"{alt} · {photo.label}")
            for photo in uploads
        )
    elif variant.art_key and not variant.image:
        photos.extend(
            CatalogPhoto(key, static(f"img/gallery/{variant.art_key}/{key}.webp"), label, f"{alt} · {label}")
            for key, label in PRODUCT_VIEWS
        )
    return photos


def try_on_texture_url(variant):
    if variant.try_on_texture:
        return variant.try_on_texture.url
    if variant.art_key and not variant.image:
        return static(f"img/try-on/{variant.art_key}.webp")
    return ""


def annotated_products():
    return Product.objects.filter(active=True).select_related("category").annotate(
        rating_average=Avg("demo_ratings__stars"), rating_count=Count("demo_ratings"),
    )


def collection_members(collection):
    return Product.objects.filter(Q(collections=collection) | Q(category__collections=collection))


def search_products(filters, *, collection=None, customer=None):
    products = annotated_products()
    if collection is not None:
        member_ids = collection_members(collection.pk).order_by().values("pk")
        products = products.filter(pk__in=member_ids)
    if customer is not None:
        products = products.filter(saved_entries__customer=customer)
    choices = Variant.objects.all()
    if filters.get("min_price") is not None:
        choices = choices.filter(price__gte=filters["min_price"])
    if filters.get("max_price") is not None:
        choices = choices.filter(price__lte=filters["max_price"])
    if filters.get("category"):
        products = products.filter(category=filters["category"])
    if filters.get("fabric"):
        products = products.filter(fabric=filters["fabric"])
    if filters.get("occasion"):
        products = products.filter(occasion=filters["occasion"])
    if filters.get("q"):
        term = filters["q"]
        choices = choices.filter(
            Q(product__name__icontains=term) | Q(product__fabric__icontains=term) | Q(product__description__icontains=term)
            | Q(product__category__name__icontains=term) | Q(sku__icontains=term),
        )
    if filters.get("min_rating"):
        products = products.filter(rating_average__gte=filters["min_rating"])
    choices = choices.annotate(in_stock=Case(When(on_hand__gt=F("reserved"), then=Value(1)), default=Value(0)))
    choices = choices.order_by("-in_stock", "price", "sku")
    matching_variants = choices.filter(product=OuterRef("pk"))
    products = products.filter(Exists(matching_variants)).prefetch_related(
        Prefetch("variants", queryset=choices[:1], to_attr="_display_variants")
    )
    sort = filters.get("sort")
    if sort in {"price-low", "price-high"}:
        products = products.annotate(display_price=Subquery(matching_variants.values("price")[:1]))
        price_field = "display_price" if sort == "price-low" else "-display_price"
        return products.order_by(price_field, "position", "name", "pk")
    if sort == "top-rated":
        return products.order_by(F("rating_average").desc(nulls_last=True), "-rating_count", "position", "name", "pk")
    return products.order_by("position", "name", "pk")


def navigation_collections():
    return Collection.objects.filter(active=True, show_in_navigation=True)


def visible_collections(*, navigation_only=False):
    available_products = Variant.objects.filter(product__active=True).values("product_id")
    visible_members = collection_members(OuterRef("pk")).filter(pk__in=available_products)
    collections = navigation_collections() if navigation_only else Collection.objects.filter(active=True)
    return collections.annotate(
        cover_product_id=Subquery(visible_members.values("pk")[:1]),
    )


def collection_cards(*, navigation_only=False):
    collections = list(visible_collections(navigation_only=navigation_only))
    covers = search_products({}).in_bulk([collection.cover_product_id for collection in collections if collection.cover_product_id])
    return [(collection, covers.get(collection.cover_product_id)) for collection in collections]


@dataclass(frozen=True)
class FinderMatch:
    product: Product
    variant: Variant
    reasons: list[str]


def rank_lungis(budget, fabric="", occasion=""):
    eligible = Variant.objects.filter(price__lte=budget, on_hand__gt=F("reserved")).order_by("price", "sku")
    options = eligible.filter(product=OuterRef("pk"))
    score = Value(0)
    for field, preference in (("fabric", fabric), ("occasion", occasion)):
        if preference:
            score += Case(When(**{field: preference}, then=Value(1)), default=Value(0))
    ranked = annotated_products().filter(Exists(options)).annotate(
        match_score=score,
        match_price=Subquery(options.values("price")[:1]),
        match_sku=Subquery(options.values("sku")[:1]),
    ).order_by("-match_score", "match_price", "match_sku").prefetch_related(
        Prefetch("variants", queryset=eligible[:1], to_attr="_display_variants")
    )
    matches = []
    for product in ranked[:3]:
        variant = product.display_variant
        reasons = ["In stock and within your budget"]
        if fabric and product.fabric == fabric:
            reasons.append(f"Matches your {fabric.lower()} fabric preference")
        if occasion and product.occasion == occasion:
            reasons.append(f"Tagged for {occasion.lower()}")
        matches.append(FinderMatch(product, variant, reasons))
    return matches
