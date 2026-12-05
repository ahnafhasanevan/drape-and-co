from django.db import migrations


def show_hand_printed_collection(apps, schema_editor):
    collection = apps.get_model("catalog", "Collection")
    collection.objects.using(schema_editor.connection.alias).filter(slug="hand-printed").update(
        show_in_navigation=True,
    )


class Migration(migrations.Migration):
    dependencies = [("catalog", "0007_expanded_demo_designs")]

    operations = [
        migrations.RunPython(show_hand_printed_collection, migrations.RunPython.noop),
    ]
