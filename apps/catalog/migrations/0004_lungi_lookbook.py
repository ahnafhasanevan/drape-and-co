import apps.catalog.models
from django.db import migrations, models


LOOKBOOK = {
    "print-batik": ("lookbook-print-batik", "A standing model in an indigo batik lungi beside a courtyard door"),
    "solid": ("lookbook-solid", "A seated model and a standing model wearing solid-colour lungis"),
    "stripe-check": ("lookbook-stripe-check", "Two models in checked and striped lungis on a veranda"),
    "jacquard": ("lookbook-dobby-jacquard", "A model posing in a deep blue jacquard lungi with a brass-coloured border"),
    "hand-painted": ("lookbook-hand-painted", "A seated model wearing a teal lungi with painted leaf motifs"),
    "block-print": ("lookbook-block-print", "A standing model wearing a terracotta lungi with a repeated block print"),
}


def install_lookbook(apps, schema_editor):
    database = schema_editor.connection.alias
    categories = apps.get_model("catalog", "Category").objects.using(database)
    collections = apps.get_model("catalog", "Collection").objects.using(database)
    slides = apps.get_model("catalog", "WelcomeSlide").objects.using(database)

    by_slug = {}
    for slug, name in (("dobby", "Dobby"), ("hand-painted", "Hand Painted")):
        category = categories.filter(slug=slug).first()
        if category is None:
            category, _ = categories.get_or_create(name=name, defaults={"slug": slug})
        by_slug[slug] = category

    legacy_printed = collections.filter(slug="hand-printed").first()
    hand_painted, _ = collections.get_or_create(slug="hand-painted", defaults={
        "name": "Hand Painted",
        "description": "Brush-painted motifs with individual strokes and an open repeat.",
        "position": legacy_printed.position if legacy_printed else 14,
        "show_in_navigation": True,
    })
    hand_painted.categories.add(by_slug["hand-painted"])
    if legacy_printed:
        collections.filter(pk=legacy_printed.pk).update(show_in_navigation=False)

    jacquard = collections.filter(slug="jacquard").first()
    if jacquard:
        jacquard.categories.add(by_slug["dobby"])
        if jacquard.name == "Jacquard":
            collections.filter(pk=jacquard.pk).update(
                name="Dobby & Jacquard",
                description="Raised patterns woven into the cloth, from subtle dobby texture to bold jacquard motifs.",
            )

    for slug, (preset, alt) in LOOKBOOK.items():
        collections.filter(slug=slug, lookbook_preset="").update(lookbook_preset=preset, lookbook_alt=alt)

    welcome_slides = (
        ("drape-campaign", "The everyday", "lungi.", {
            "image_preset": "welcome-terrace", "position": 5,
            "title": "Welcome to", "accent_text": "Drape & Co.",
            "description": "See how checks, solids and printed cotton drape when worn.",
            "image_alt": "Two models in striped and checked lungis, one standing and one seated on a veranda",
            "link_label": "Shop lungis",
        }),
        ("printed-campaign", "Patterned", "by hand.", {
            "image_preset": "welcome-courtyard", "position": 6,
            "title": "Indigo in", "accent_text": "motion.",
            "description": "See the drape and detail of rosette batik on indigo cotton.",
            "image_alt": "A model posing in an indigo batik lungi by a courtyard doorway",
            "collection": collections.filter(slug="print-batik").first(),
            "link_label": "Shop Print & Batik",
        }),
        (None, "", "", {
            "image_preset": "welcome-studio", "position": 7,
            "title": "Simply", "accent_text": "solid.",
            "description": "A clean drape in charcoal and indigo for everyday wear.",
            "image_alt": "A seated model in charcoal and a standing model in indigo solid lungis",
            "collection": collections.filter(slug="solid").first(),
            "link_label": "Shop Solid",
        }),
    )
    for previous_preset, title, accent, fields in welcome_slides:
        previous = slides.filter(
            image_preset=previous_preset, title=title, accent_text=accent, image="",
        ).first()
        if previous:
            slides.filter(pk=previous.pk).update(**fields)
        else:
            defaults = {key: value for key, value in fields.items() if key != "image_preset"}
            slides.get_or_create(image_preset=fields["image_preset"], defaults=defaults)


class Migration(migrations.Migration):
    dependencies = [("catalog", "0003_welcome_and_pattern_navigation")]

    operations = [
        migrations.AddField(
            model_name="collection", name="lookbook_alt",
            field=models.CharField(blank=True, max_length=150, verbose_name="Lookbook image alternative text"),
        ),
        migrations.AddField(
            model_name="collection", name="lookbook_image",
            field=models.ImageField(blank=True, upload_to=apps.catalog.models.lookbook_image_path),
        ),
        migrations.AddField(
            model_name="collection", name="lookbook_preset",
            field=models.CharField(
                blank=True, choices=[
                    ("lookbook-print-batik", "Print & Batik"), ("lookbook-solid", "Solid"),
                    ("lookbook-stripe-check", "Stripe & Check"), ("lookbook-dobby-jacquard", "Dobby & Jacquard"),
                    ("lookbook-hand-painted", "Hand Painted"), ("lookbook-block-print", "Block Print"),
                ], help_text="An uploaded lookbook image takes priority over the preset.", max_length=30,
            ),
        ),
        migrations.AlterField(
            model_name="variant", name="art_key",
            field=models.CharField(
                blank=True, choices=[
                    ("indigo-check", "Indigo Check"), ("river-stripe", "River Stripe"), ("clay-check", "Clay Check"),
                    ("moss-check", "Moss Check"), ("charcoal-plain", "Charcoal Plain"), ("sand-stripe", "Sand Stripe"),
                    ("midnight-grid", "Midnight Grid"), ("plum-check", "Plum Check"), ("forest-check", "Forest Check"),
                    ("copper-stripe", "Copper Stripe"), ("indigo-batik", "Indigo Batik"),
                    ("antique-jacquard", "Antique Jacquard"), ("river-handprint", "River Handprint"),
                    ("terracotta-block", "Terracotta Block"), ("indigo-dobby", "Indigo Dobby"),
                    ("teal-brushwork", "Teal Brushwork"),
                ], help_text="Optional illustrative swatch. Upload a photo for the actual item.", max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="welcomeslide", name="image_preset",
            field=models.CharField(choices=[
                ("welcome-terrace", "Checked lungis on the veranda"),
                ("welcome-courtyard", "Indigo batik in the courtyard"),
                ("welcome-studio", "Solid lungis in the studio"),
                ("drape-campaign", "Everyday lungis"), ("printed-campaign", "Printed textiles"),
            ], default="welcome-terrace", max_length=20),
        ),
        migrations.RunPython(install_lookbook, migrations.RunPython.noop),
    ]
