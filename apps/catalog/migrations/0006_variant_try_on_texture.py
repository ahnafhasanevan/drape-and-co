import apps.catalog.models
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0005_variant_photo_gallery")]

    operations = [
        migrations.AddField(
            model_name="variant",
            name="try_on_texture",
            field=models.ImageField(
                "try-on fabric swatch", upload_to=apps.catalog.models.variant_image_path, blank=True,
                help_text="Upload a front-facing rectangular crop of the fabric. Keep the floor and background out of the crop.",
            ),
        ),
    ]
