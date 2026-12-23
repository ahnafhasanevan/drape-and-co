import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0009_merge_handcrafted_collections"),
        ("orders", "0007_refunds_through_sslcommerz"),
    ]

    operations = [
        migrations.CreateModel(
            name="SamplePurchase",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.CharField(max_length=20, unique=True)),
                ("bought_at", models.DateTimeField(db_index=True)),
                ("delivery_fee", models.DecimalField(decimal_places=2, max_digits=10)),
            ],
            options={"ordering": ["-bought_at", "-pk"]},
        ),
        migrations.CreateModel(
            name="SamplePurchaseLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("price", models.DecimalField(decimal_places=2, max_digits=10)),
                ("quantity", models.PositiveIntegerField()),
                ("purchase", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="lines", to="orders.samplepurchase",
                )),
                ("variant", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+",
                    to="catalog.variant",
                )),
            ],
        ),
    ]
