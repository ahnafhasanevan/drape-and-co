from django.core.management.base import BaseCommand
from django.db import transaction

from apps.catalog.demo_designs import ADDITIONAL_DESIGNS
from apps.catalog.models import Category, Collection, DemoRating, Fabric, Occasion, Product, Variant


# Fictional stock, prices and ratings for a reproducible classroom demonstration.
# Stable slugs and SKUs let us add missing examples without resetting staff edits.
PATTERNS = {
    "indigo-check": ("checks", "Indigo", "#263B5E"),
    "moss-check": ("checks", "Moss", "#526449"),
    "clay-check": ("checks", "Clay", "#9B4C2F"),
    "river-stripe": ("stripes", "River blue", "#527A8C"),
    "sand-stripe": ("stripes", "Sand", "#AA916F"),
    "charcoal-plain": ("plains", "Charcoal", "#474948"),
    "midnight-grid": ("checks", "Midnight indigo", "#243348"),
    "plum-check": ("checks", "Mulberry plum", "#502b40"),
    "forest-check": ("checks", "Forest teal", "#294940"),
    "copper-stripe": ("stripes", "Burnt copper", "#754630"),
    "indigo-batik": ("print-batik", "Indigo batik", "#28394d"),
    "antique-jacquard": ("jacquard", "Antique brass", "#8c6e3f"),
    "river-handprint": ("hand-printed", "Petrol blue", "#284753"),
    "terracotta-block": ("block-print", "Terracotta", "#9a4c39"),
    "indigo-dobby": ("dobby", "Indigo dobby", "#283c55"),
    "teal-brushwork": ("hand-painted", "Teal brushwork", "#254947"),
    **{design.slug: (design.category, design.colour, design.swatch) for design in ADDITIONAL_DESIGNS},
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
    ("midnight-windowpane", "Midnight Windowpane Lungi", "midnight-grid", Fabric.COTTON, Occasion.EVERYDAY, 940, 10,
     "An inky blue cotton lungi with an open windowpane check and a fine copper-toned edge."),
    ("mulberry-check", "Mulberry Check Lungi", "plum-check", Fabric.COTTON, Occasion.GIFT, 980, 7,
     "A dark plum check woven with cinnamon and rose threads over a deep cotton ground."),
    ("forest-teal-check", "Forest Teal Check Lungi", "forest-check", Fabric.COTTON, Occasion.EVERYDAY, 920, 9,
     "Forest teal and navy checks, finished with an understated ochre edge."),
    ("copper-pinstripe", "Copper Pinstripe Lungi", "copper-stripe", Fabric.COTTON, Occasion.FESTIVE, 1020, 6,
     "Slender copper and ecru stripes run the length of a dark, warm cotton weave."),
    ("indigo-batik", "Indigo Rosette Batik Lungi", "indigo-batik", Fabric.COTTON, Occasion.EVERYDAY, 930, 8,
     "Cream rosettes and faint wax-resist crackle form an indigo batik pattern."),
    ("antique-jacquard", "Antique Brass Jacquard Lungi", "antique-jacquard", Fabric.COTTON, Occasion.FESTIVE, 1180, 5,
     "A raised diamond weave in deep blue and antique brass with a patterned border."),
    ("river-handprint", "River Leaf Hand Printed Lungi", "river-handprint", Fabric.COTTON, Occasion.GIFT, 980, 7,
     "Loose cream leaves on a deep petrol-blue ground give the print an open, irregular rhythm."),
    ("terracotta-block", "Terracotta Stamp Lungi", "terracotta-block", Fabric.COTTON, Occasion.FESTIVE, 1040, 6,
     "A repeated geometric block print in umber and cream on warm terracotta cloth."),
    ("indigo-dobby", "Indigo Dobby Lungi", "indigo-dobby", Fabric.COTTON, Occasion.EVERYDAY, 960, 6,
     "Small raised squares woven in pale blue yarn add texture to the indigo cloth."),
    ("teal-brushwork", "Teal Brushwork Hand Painted Lungi", "teal-brushwork", Fabric.COTTON, Occasion.GIFT, 1080, 5,
     "Hand-painted cream leaf shapes stand out against a deep teal cotton ground."),
) + tuple(
    (design.slug, design.name, design.slug, Fabric.COTTON, Occasion[design.occasion],
     design.price, design.stock, design.description)
    for design in ADDITIONAL_DESIGNS
)

NEW_DEEP_COLOURS = tuple(design.slug for design in ADDITIONAL_DESIGNS if design.collection == "deep-colours")

COLLECTIONS = (
    ("deep-colours", "Deep colours", "Indigo, mulberry and forest tones in woven cotton checks and stripes.",
     ("midnight-windowpane", "mulberry-check", "forest-teal-check", "copper-pinstripe")),
    ("checks-and-stripes", "Checks & stripes", "Classic grids and fine stripes for everyday wear.",
     ("indigo-check", "river-stripe", "clay-check", "moss-check", "sand-stripe", "estuary-stripe", "dune-stripe")),
    ("quiet-solids", "Quiet solids", "Plain cloth in understated dark shades.",
     ("charcoal-plain", "evening-charcoal")),
)


class Command(BaseCommand):
    help = "Create fictional demo lungis and sample ratings. Existing catalog values are preserved."

    @transaction.atomic
    def handle(self, *args, **options):
        categories = {}
        for slug, name in (
            ("checks", "Checks"), ("stripes", "Stripes"), ("plains", "Plains"),
            ("print-batik", "Print & Batik"), ("jacquard", "Jacquard"),
            ("hand-printed", "Hand Printed"), ("block-print", "Block Print"),
            ("dobby", "Dobby"), ("hand-painted", "Hand Painted"),
        ):
            category = Category.objects.filter(slug=slug).first()
            if category is None:
                category, _ = Category.objects.get_or_create(name=name, defaults={"slug": slug})
            categories[slug] = category
        added_slugs = set()
        products = {}
        for index, (slug, name, art, fabric, occasion, price, stock, description) in enumerate(PRODUCTS, 1):
            category_slug, colour, swatch = PATTERNS[art]
            product, created = Product.objects.get_or_create(slug=slug, defaults={
                "category": categories[category_slug], "name": name, "description": description,
                "fabric": fabric, "occasion": occasion, "width_cm": 125, "length_cm": 210,
                "care": "Wash gently in cool water with similar colours and line dry in the shade.",
                "position": index,
            })
            if created:
                added_slugs.add(slug)
            products[slug] = product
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
        for position, (slug, name, description, members) in enumerate(COLLECTIONS, 1):
            collection, created = Collection.objects.get_or_create(slug=slug, defaults={
                "name": name, "description": description, "position": position,
            })
            if created:
                collection.products.add(*(products[member] for member in members))
            if slug == "deep-colours":
                collection.products.add(*(products[member] for member in NEW_DEEP_COLOURS if created or member in added_slugs))
        self.stdout.write(self.style.SUCCESS(
            f"Demo catalog ready. Added {len(added_slugs)} products. Prices and ratings are fictional.",
        ))
