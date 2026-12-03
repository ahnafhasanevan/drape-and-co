from decimal import Decimal
from io import BytesIO, StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .forms import VariantAdminForm
from .models import Product, Variant
from .services import rank_lungis


class CatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())

    def test_seed_preserves_staff_changes(self):
        variant = Variant.objects.get(sku="DRP-001-IND")
        variant.price = Decimal("775.50")
        variant.on_hand = 1
        variant.save()
        Product.objects.filter(slug="indigo-check").update(active=False)
        call_command("seed_demo", stdout=StringIO())
        variant.refresh_from_db()
        self.assertEqual((Product.objects.count(), Variant.objects.count()), (12, 13))
        self.assertEqual((variant.price, variant.on_hand), (Decimal("775.50"), 1))
        self.assertFalse(variant.product.active)

    def test_catalog_filters_the_same_variant_and_respects_rating(self):
        response = self.client.get(reverse("catalog:shop"), {
            "category": "checks", "q": "Indigo Check Lungi",
            "min_price": "810", "max_price": "830", "min_rating": "4",
        })
        self.assertEqual(response.status_code, 200)
        products = response.context["products"]
        self.assertEqual([p.slug for p in products], ["indigo-check"])
        self.assertEqual(products[0].display_variant.sku, "DRP-001-MOS")
        self.assertEqual(products[0].rating_count, 2)
        empty = self.client.get(reverse("catalog:shop"), {"min_price": 760, "max_price": 800, "q": "Indigo Check Lungi"})
        self.assertEqual(len(empty.context["products"]), 0)
        invalid = self.client.get(reverse("catalog:shop"), {"min_price": 900, "max_price": 300})
        self.assertIn("max_price", invalid.context["form"].errors)

    def test_detail_uses_requested_variant_and_hides_archived_products(self):
        url = reverse("catalog:detail", args=["indigo-check"])
        response = self.client.get(url, {"sku": "DRP-001-MOS"})
        self.assertEqual(response.context["selected_variant"].label, "Moss")
        self.assertEqual(self.client.get(url, {"sku": "unknown"}).status_code, 404)
        Product.objects.filter(slug="indigo-check").update(active=False)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertNotIn("indigo-check", [p.slug for p in self.client.get(reverse("catalog:home")).context["products"]])

    def test_finder_applies_budget_available_stock_and_stable_tie_breaks(self):
        Variant.objects.update(on_hand=0)
        Variant.objects.filter(sku="DRP-001-IND").update(on_hand=2, reserved=2)
        Variant.objects.filter(sku="DRP-001-MOS").update(on_hand=1, price=750)
        Variant.objects.filter(sku="DRP-002-RIV").update(on_hand=1, price=750)
        Variant.objects.filter(sku="DRP-003-CLA").update(on_hand=1, price=751)
        result = rank_lungis(Decimal("750"), "Cotton", "Everyday")
        self.assertEqual([m.variant.sku for m in result], ["DRP-001-MOS", "DRP-002-RIV"])
        self.assertTrue(all(len(m.reasons) == 3 for m in result))
        self.assertEqual(rank_lungis(Decimal("749.99")), [])

    def test_finder_renders_the_same_variant_as_the_detail_link(self):
        response = self.client.get(reverse("catalog:finder"), {"budget": "700", "fabric": "Cotton", "occasion": "Everyday"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["matches"])
        for match in response.context["matches"]:
            self.assertLessEqual(match.variant.price, 700)
            self.assertEqual(match.product.display_variant, match.variant)
            self.assertContains(response, f"?sku={match.variant.sku}")

    def test_admin_normalizes_photos_and_protects_reserved_stock(self):
        variant = Variant.objects.get(sku="DRP-001-IND")
        variant.reserved = 2
        variant.save()
        pixels = BytesIO()
        Image.new("RGB", (24, 24), "navy").save(pixels, "PNG")
        image = SimpleUploadedFile("fabric.png", pixels.getvalue(), content_type="image/png")
        fields = {
            "product": variant.product_id, "sku": variant.sku, "label": variant.label,
            "swatch": variant.swatch, "art_key": variant.art_key, "on_hand": 2, "price": "750",
        }
        form = VariantAdminForm(data=fields, files={"image": image}, instance=variant)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(Image.open(form.cleaned_data["image"]).format, "WEBP")
        invalid = VariantAdminForm(data={**fields, "sku": "NEW-SKU", "on_hand": 1}, instance=variant)
        self.assertFalse(invalid.is_valid())
        self.assertIn("on_hand", invalid.errors)
        self.assertIn("sku", invalid.errors)
