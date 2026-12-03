from django.core.management.base import BaseCommand
from django.db import transaction

from apps.catalog.models import Category, DemoRating, Fabric, Occasion, Product, Variant


# Fictional stock, prices and ratings for a reproducible classroom demonstration.
# Stable slugs and SKUs let us add missing examples without resetting staff edits.
PATTERNS = {
    "indigo-check": ("checks", "Indigo", "#263B5E"),
    "moss-check": ("checks", "Moss", "#526449"),
    "clay-check": ("checks", "Clay", "#9B4C2F"),
    "river-stripe": ("stripes", "River blue", "#527A8C"),
    "sand-stripe": ("stripes", "Sand", "#AA916F"),
    "charcoal-plain": ("plains", "Charcoal", "#474948"),
}

PRODUCTS = (
    # Public slug, name, illustration, fabric, occasion, price in taka, stock, description.
    ("indigo-check", "Indigo Check Lungi", "indigo-check", Fabric.COTTON, Occasion.EVERYDAY, 750, 12,
     "A deep indigo check with a fine crossing stripe. The generous rectangular cut leaves room to adjust the fold."),
    ("river-stripe", "River Stripe Lungi", "river-stripe", Fabric.COTTON, Occasion.EVERYDAY, 690, 8,
     "Narrow blue bands run along a soft river-coloured ground. An understated choice for daily wear."),
    ("clay-check", "Clay Check Lungi", "clay-check", Fabric.COTTON_BLEND, Occasion.GIFT, 850, 6,
     "Warm clay tones and a contrasting check give this lungi its distinctive grid."),
    ("moss-check", "Moss Check Lungi", "moss-check", Fabric.COTTON, Occasion.GIFT, 920, 5,
     "An earthy green check with contrasting cross threads and a clean rectangular drape."),
    ("charcoal-plain", "Charcoal Everyday Lungi", "charcoal-plain", Fabric.COTTON, Occasion.EVERYDAY, 620, 10,
     "A solid charcoal colour keeps the focus on the cloth and fold."),
    ("sand-stripe", "Sand Stripe Lungi", "sand-stripe", Fabric.LINEN_BLEND, Occasion.FESTIVE, 1200, 4,
     "Fine stripes over a warm sand base with the slightly textured surface of a linen blend."),
    ("indigo-crosscheck", "Indigo Crosscheck Lungi", "indigo-check", Fabric.COTTON_BLEND, Occasion.EVERYDAY, 720, 9,
     "An indigo cotton-blend variation on the checked everyday lungi."),
    ("estuary-stripe", "Estuary Stripe Lungi", "river-stripe", Fabric.LINEN_BLEND, Occasion.GIFT, 1050, 7,
     "Blue-grey stripes and a linen-blend finish make a quiet gift option."),
    ("terracotta-grid", "Terracotta Grid Lungi", "clay-check", Fabric.COTTON, Occasion.FESTIVE, 980, 3,
     "A warm cotton grid in terracotta shades for a festive wardrobe."),
    ("olive-windowpane", "Olive Windowpane Lungi", "moss-check", Fabric.COTTON_BLEND, Occasion.EVERYDAY, 680, 0,
     "An olive checked cotton blend. This sold-out example demonstrates the stock-aware Finder."),
    ("evening-charcoal", "Evening Charcoal Lungi", "charcoal-plain", Fabric.LINEN_BLEND, Occasion.FESTIVE, 1150, 4,
     "A plain charcoal linen blend. Its dark uninterrupted field keeps the styling simple."),
    ("dune-stripe", "Dune Stripe Lungi", "sand-stripe", Fabric.COTTON, Occasion.GIFT, 800, 5,
     "A softly striped cotton lungi in a muted sand colour."),
)


class Command(BaseCommand):
    help = "Create fictional demo lungis and sample ratings. Existing catalog values are preserved."

    @transaction.atomic
    def handle(self, *args, **options):
        categories = {}
        for slug, name in (("checks", "Checks"), ("stripes", "Stripes"), ("plains", "Plains")):
            categories[slug], _ = Category.objects.get_or_create(slug=slug, defaults={"name": name})
        added = 0
        for index, (slug, name, art, fabric, occasion, price, stock, description) in enumerate(PRODUCTS, 1):
            category_slug, colour, swatch = PATTERNS[art]
            product, created = Product.objects.get_or_create(slug=slug, defaults={
                "category": categories[category_slug], "name": name, "description": description,
                "fabric": fabric, "occasion": occasion, "width_cm": 125, "length_cm": 210,
                "care": "Wash gently in cool water with similar colours and line dry in the shade.",
                "position": index,
            })
            added += created
            Variant.objects.get_or_create(sku=f"DRP-{index:03d}-{colour[:3].upper()}", defaults={
                "product": product, "label": colour, "swatch": swatch, "art_key": art,
                "price": price, "on_hand": stock,
            })
            if index == 1:
                Variant.objects.get_or_create(sku="DRP-001-MOS", defaults={
                    "product": product, "label": "Moss", "swatch": "#526449", "art_key": "moss-check",
                    "price": 820, "on_hand": 4,
                })
            if index % 4:
                for sample, stars in enumerate((5, 3 + index % 3), 1):
                    DemoRating.objects.get_or_create(product=product, sample=sample, defaults={"stars": stars})
        self.stdout.write(self.style.SUCCESS(f"Demo catalog ready. Added {added} products. Prices and ratings are fictional."))
