from dataclasses import dataclass


@dataclass(frozen=True)
class DemoDesign:
    slug: str
    name: str
    collection: str
    category: str
    colour: str
    swatch: str
    price: int
    stock: int
    occasion: str
    description: str


# Append future designs so the seeded SKUs stay stable.
ADDITIONAL_DESIGNS = (
    # Print & Batik
    DemoDesign(
        "saffron-batik", "Saffron Vine Batik Lungi", "print-batik", "print-batik",
        "Saffron", "#a77932", 970, 8, "GIFT",
        "Small curling vines and cream wax-resist lines warm up a saffron ground.",
    ),
    DemoDesign(
        "jade-ripple-batik", "Jade Ripple Batik Lungi", "print-batik", "print-batik",
        "Jade", "#397b71", 1010, 10, "EVERYDAY",
        "Pale ripples run across a jade ground, finished with two narrow hem lines.",
    ),
    DemoDesign(
        "indigo-star-batik", "Indigo Star Batik Lungi", "print-batik", "print-batik",
        "Inky indigo", "#283950", 1080, 7, "FESTIVE",
        "Cream stars are spaced across an inky indigo field with a narrow double-line hem.",
    ),
    DemoDesign(
        "plum-petal-batik", "Plum Petal Batik Lungi", "print-batik", "print-batik",
        "Dusty plum", "#66435d", 1030, 6, "GIFT",
        "Dusty blush petals soften the plum ground, with a subtle resist texture between motifs.",
    ),
    DemoDesign(
        "ivory-fern-print", "Ivory Fern Print Lungi", "print-batik", "print-batik",
        "Ivory", "#d9cdb2", 990, 9, "EVERYDAY",
        "Fine indigo fern sprigs repeat against a light ivory ground.",
    ),
    # Solid
    DemoDesign(
        "natural-ecru", "Natural Ecru Solid Lungi", "solid", "plains",
        "Natural ecru", "#d6c4a3", 770, 11, "EVERYDAY",
        "Warm ecru cotton with a quiet slub texture and a matching hem.",
    ),
    DemoDesign(
        "slate-blue", "Slate Blue Solid Lungi", "solid", "plains",
        "Slate blue", "#526b7d", 790, 10, "EVERYDAY",
        "A muted slate blue with a matte plain weave and a matching hem.",
    ),
    DemoDesign(
        "oxide-brown", "Oxide Brown Solid Lungi", "solid", "plains",
        "Oxide brown", "#875445", 820, 9, "GIFT",
        "A warm red-brown cotton where the folds and plain weave carry the design.",
    ),
    DemoDesign(
        "river-sage", "River Sage Solid Lungi", "solid", "plains",
        "River sage", "#85937c", 810, 8, "EVERYDAY",
        "Muted sage cotton finished with a same-colour stitched hem.",
    ),
    DemoDesign(
        "ink-navy-solid", "Ink Navy Solid Lungi", "solid", "plains",
        "Ink navy", "#27364b", 880, 9, "FESTIVE",
        "Deep ink navy cotton with a clean edge and an uninterrupted plain ground.",
    ),
    # Dobby & Jacquard
    DemoDesign(
        "olive-pin-dobby", "Olive Pin Dobby Lungi", "jacquard", "dobby",
        "Muted olive", "#666444", 1050, 8, "EVERYDAY",
        "Tiny raised flax dashes are woven into a muted olive cotton ground.",
    ),
    DemoDesign(
        "mist-diamond-dobby", "Mist Diamond Dobby Lungi", "jacquard", "dobby",
        "Mist blue", "#8da0a4", 1120, 7, "GIFT",
        "A cool blue-grey ground with small raised diamonds and a light woven hem.",
    ),
    DemoDesign(
        "burgundy-jacquard", "Burgundy Vine Jacquard Lungi", "jacquard", "jacquard",
        "Burgundy", "#603440", 1330, 6, "FESTIVE",
        "A raised vine lattice and narrow woven border add texture to deep burgundy cotton.",
    ),
    DemoDesign(
        "peacock-jacquard", "Peacock Tile Jacquard Lungi", "jacquard", "jacquard",
        "Peacock teal", "#2b6468", 1290, 6, "FESTIVE",
        "Small gold and cobalt tiles sit in a deep teal weave with an ochre end band.",
    ),
    DemoDesign(
        "stone-jacquard", "Stone Herringbone Jacquard Lungi", "jacquard", "jacquard",
        "Stone taupe", "#948575", 1190, 8, "GIFT",
        "Tonal herringbone chevrons give the stone-coloured cloth a subtle raised surface.",
    ),
    # Hand Painted collection
    DemoDesign(
        "reed-handprint", "Reed Field Hand Printed Lungi", "hand-painted", "hand-printed",
        "Reed green", "#49634f", 1030, 8, "EVERYDAY",
        "Sand-coloured reeds are spaced loosely over a muted green ground.",
    ),
    DemoDesign(
        "shoal-handprint", "River Shoal Hand Printed Lungi", "hand-painted", "hand-printed",
        "Slate indigo", "#3a5368", 1090, 8, "GIFT",
        "Small pale fish form loose groups across the slate-blue cloth.",
    ),
    DemoDesign(
        "coral-handprint", "Coral Fan Hand Printed Lungi", "hand-painted", "hand-printed",
        "Dusty coral", "#a4615a", 1060, 7, "GIFT",
        "Pale fan shapes sit in loose groups on a muted coral ground.",
    ),
    DemoDesign(
        "clay-palm-print", "Clay Palm Hand Printed Lungi", "hand-painted", "hand-printed",
        "Cinnamon clay", "#a2684b", 1020, 8, "EVERYDAY",
        "Slender charcoal palm fronds stand out against a warm clay ground.",
    ),
    DemoDesign(
        "limewash-print", "Limewash Seed Hand Printed Lungi", "hand-painted", "hand-printed",
        "Limewash ivory", "#d3cbb6", 1110, 6, "FESTIVE",
        "Airy indigo seed-head outlines leave plenty of the limewash ground visible.",
    ),
    # Block Print
    DemoDesign(
        "raven-block", "Raven Star Block Print Lungi", "block-print", "block-print",
        "Raven charcoal", "#37333a", 1110, 8, "FESTIVE",
        "Bone-coloured stars repeat over charcoal cotton and echo in the end band.",
    ),
    DemoDesign(
        "marigold-block", "Marigold Diamond Block Print Lungi", "block-print", "block-print",
        "Marigold", "#ae7933", 1040, 8, "GIFT",
        "Small cream diamonds and a lined border on a rich marigold ground.",
    ),
    DemoDesign(
        "garnet-block", "Garnet Tulip Block Print Lungi", "block-print", "block-print",
        "Garnet", "#773a40", 1130, 7, "FESTIVE",
        "Cream tulips and ink-blue dots alternate over dark garnet cotton.",
    ),
    DemoDesign(
        "sage-lotus-block", "Sage Lotus Block Print Lungi", "block-print", "block-print",
        "Sage green", "#657664", 1070, 9, "GIFT",
        "Cream lotus impressions repeat across sage cotton with a geometric hem band.",
    ),
    DemoDesign(
        "ink-paisley-block", "Ink Paisley Block Print Lungi", "block-print", "block-print",
        "Smoky indigo", "#354b67", 1190, 5, "FESTIVE",
        "Rows of pale clay paisleys run across smoky indigo cotton.",
    ),
    # Deep colours
    DemoDesign(
        "obsidian-check", "Obsidian Copper Check Lungi", "deep-colours", "checks",
        "Obsidian", "#34343a", 1020, 9, "EVERYDAY",
        "Fine copper and slate yarns form a wide check over blackened graphite cotton.",
    ),
    DemoDesign(
        "ink-plum-stripe", "Ink Plum Stripe Lungi", "deep-colours", "stripes",
        "Ink plum", "#4b3248", 1040, 8, "FESTIVE",
        "Wine and oyster pinstripes run the length of dark plum cotton.",
    ),
    DemoDesign(
        "night-olive-check", "Night Olive Check Lungi", "deep-colours", "checks",
        "Night olive", "#3b4232", 970, 10, "EVERYDAY",
        "Tonal olive and cedar threads give this dark check a soft contrast.",
    ),
    DemoDesign(
        "prussian-check", "Prussian Blue Check Lungi", "deep-colours", "checks",
        "Prussian blue", "#29445e", 1090, 8, "GIFT",
        "A double aqua grid adds definition to the dark Prussian blue ground.",
    ),
    DemoDesign(
        "espresso-stripe", "Espresso Gold Stripe Lungi", "deep-colours", "stripes",
        "Espresso", "#48362e", 1160, 7, "FESTIVE",
        "Fine cream and antique gold stripes run down a dark espresso ground.",
    ),
)
