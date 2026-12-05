from django.db import migrations


def merge_handcrafted_collections(apps, schema_editor):
    database = schema_editor.connection.alias
    categories = apps.get_model("catalog", "Category").objects.using(database)
    collections = apps.get_model("catalog", "Collection").objects.using(database)
    slides = apps.get_model("catalog", "WelcomeSlide").objects.using(database)

    hand_painted, _ = collections.get_or_create(slug="hand-painted", defaults={
        "name": "Hand Painted",
        "description": "Brush-painted and hand-printed motifs on cotton lungis.",
        "position": 14,
        "show_in_navigation": True,
        "lookbook_preset": "lookbook-hand-painted",
        "lookbook_alt": "A seated model wearing a teal lungi with painted leaf motifs",
    })
    hand_painted.categories.add(*categories.filter(slug__in=("hand-painted", "hand-printed")).values_list("pk", flat=True))

    hand_printed = collections.filter(slug="hand-printed").first()
    if hand_printed:
        hand_painted.categories.add(*hand_printed.categories.values_list("pk", flat=True))
        hand_painted.products.add(*hand_printed.products.values_list("pk", flat=True))
        slides.filter(collection_id=hand_printed.pk).update(collection_id=hand_painted.pk)
        collections.filter(pk=hand_printed.pk).update(active=False, show_in_navigation=False)

    collections.filter(
        pk=hand_painted.pk, description="Brush-painted motifs with individual strokes and an open repeat.",
    ).update(description="Brush-painted and hand-printed motifs on cotton lungis.")


class Migration(migrations.Migration):
    dependencies = [("catalog", "0008_show_hand_printed_collection")]

    operations = [
        migrations.RunPython(merge_handcrafted_collections),
    ]
