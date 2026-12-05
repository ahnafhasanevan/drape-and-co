import apps.catalog.models
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0004_lungi_lookbook")]

    operations = [
        migrations.CreateModel(
            name="VariantPhoto",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("image", models.ImageField(upload_to=apps.catalog.models.variant_image_path)),
                ("label", models.CharField(max_length=60)),
                ("alt_text", models.CharField(blank=True, max_length=160)),
                ("position", models.PositiveSmallIntegerField(default=100)),
                ("variant", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="gallery_photos", to="catalog.variant",
                )),
            ],
            options={"ordering": ["position", "pk"]},
        ),
    ]
