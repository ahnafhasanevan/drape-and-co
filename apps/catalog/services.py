from dataclasses import dataclass

from django.db.models import Avg, Case, Count, Exists, F, OuterRef, Prefetch, Q, Subquery, Value, When

from .models import Product, Variant


def annotated_products():
    return Product.objects.filter(active=True).select_related("category").annotate(
        rating_average=Avg("demo_ratings__stars"), rating_count=Count("demo_ratings"),
    )


def search_products(filters):
    products = annotated_products()
    choices = Variant.objects.all()
    if filters.get("min_price") is not None:
        choices = choices.filter(price__gte=filters["min_price"])
    if filters.get("max_price") is not None:
        choices = choices.filter(price__lte=filters["max_price"])
    if filters.get("category"):
        products = products.filter(category=filters["category"])
    if filters.get("q"):
        term = filters["q"]
        products = products.filter(Q(name__icontains=term) | Q(fabric__icontains=term) | Q(category__name__icontains=term))
    if filters.get("min_rating"):
        products = products.filter(rating_average__gte=filters["min_rating"])
    choices = choices.annotate(in_stock=Case(When(on_hand__gt=F("reserved"), then=Value(1)), default=Value(0)))
    choices = choices.order_by("-in_stock", "price", "sku")
    return products.filter(Exists(choices.filter(product=OuterRef("pk")))).prefetch_related(
        Prefetch("variants", queryset=choices[:1], to_attr="_display_variants")
    ).order_by("position", "name", "pk")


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
