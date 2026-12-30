import json
import re
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from PIL import Image

from apps.accounts.testing import force_admin_login
from config.static_headers import add_static_headers

from .demo_designs import ADDITIONAL_DESIGNS
from .forms import VariantAdminForm
from .models import Category, Collection, Product, SavedProduct, StorePage, Variant, VariantPhoto, WelcomeSlide
from .services import rank_lungis, try_on_texture_url, variant_photos


def static_file(path):
    return Path(finders.find(path))


class TryOnFileTests(SimpleTestCase):
    """The browser loads scripts and models by name, so a missing or mismatched file would only show up there."""

    def test_worker_finds_every_script_and_model(self):
        worker = static_file("js/try-on-pose-worker.js").read_text()
        scripts = re.findall(r'"(try-on-[a-z]+\.js)"', worker)
        self.assertEqual(scripts, ["try-on-body.js", "try-on-cloth.js", "try-on-paint.js"])
        for path in [f"js/{name}" for name in scripts] + [
            "vendor/mediapipe/vision_bundle.js", "vendor/mediapipe/pose_landmarker_full.task",
            "models/lungi-parts.tflite", "models/lungi-drapes.bin",
        ]:
            self.assertIn(path.rsplit("/")[-1], worker)
            self.assertIsNotNone(finders.find(path), path)

    def test_worker_may_only_reach_the_shop(self):
        headers = {}
        add_static_headers(headers, "", "/static/js/try-on-pose-worker.js")
        self.assertEqual(
            headers["Content-Security-Policy"],
            "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'",
        )

    def test_parts_model_and_script_agree_on_the_classes(self):
        script = static_file("js/try-on-body.js").read_text()
        constants = re.search(r"const BACKGROUND = 0, (.+?);", script)[0]
        order = [name for name, _ in sorted(re.findall(r"(\w+) = (\d)", constants), key=lambda pair: int(pair[1]))]
        model = static_file("models/lungi-parts.tflite")
        self.assertEqual(model.read_bytes()[4:8], b"TFL3")
        with ZipFile(model) as extras:                      # MediaPipe keeps the class names behind the network
            labels = extras.read(extras.namelist()[0]).decode().split("\n")
        self.assertEqual([label.upper().split()[0] for label in labels if label], order)

    def test_simulated_cloth_is_complete(self):
        content = static_file("models/lungi-drapes.bin").read_bytes()
        length = int.from_bytes(content[:4], "little")
        header = json.loads(content[4:4 + length])
        self.assertGreaterEqual(len(header["poses"]), 6)
        # Every point has a position of three 16-bit numbers, four 8-bit numbers for the sky, and one bit
        # for each place where the sun can stand, in every pose.
        suns = len(header["suns"]["heights"]) * header["suns"]["turns"]
        points = header["rows"] * header["columns"] * len(header["poses"])
        self.assertEqual(len(content), 4 + length + points * (6 + 4 + (suns + 7) // 8))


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
        added_count = len(ADDITIONAL_DESIGNS)
        self.assertEqual((Product.objects.count(), Variant.objects.count()), (22 + added_count, 23 + added_count))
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

    def test_product_gallery_uses_the_selected_variant_and_view(self):
        url = reverse("catalog:detail", args=["indigo-check"])
        response = self.client.get(url, {"sku": "DRP-001-MOS", "photo": "detail"})
        self.assertEqual([photo.key for photo in response.context["photos"]], ["main", "full", "drape", "detail", "fold"])
        self.assertTrue(response.context["selected_photo"].url.endswith("/gallery/moss-check/detail.webp"))
        self.assertEqual((response.context["previous_photo"].key, response.context["next_photo"].key), ("drape", "fold"))
        self.assertContains(response, 'class="gallery-arrow gallery-previous" href="?sku=DRP-001-MOS&amp;photo=drape"')
        self.assertContains(response, 'class="gallery-arrow gallery-next" href="?sku=DRP-001-MOS&amp;photo=fold"')
        for label in ("Product photo", "Full cloth", "Draped view", "Weave close-up", "Folded angle"):
            self.assertContains(response, f"<span>{label}</span>")

        other_variant = self.client.get(url, {"sku": "DRP-001-IND", "photo": "unknown"})
        self.assertEqual(other_variant.context["selected_photo"].key, "main")
        self.assertEqual((other_variant.context["previous_photo"].key, other_variant.context["next_photo"].key), ("fold", "full"))
        self.assertTrue(other_variant.context["photos"][1].url.endswith("/gallery/indigo-check/full.webp"))

    def test_seller_uploaded_variant_photos_replace_the_demo_views(self):
        variant = Variant.objects.get(sku="DRP-001-IND")
        variant.image = "catalog/uploaded-main.webp"
        variant.save(update_fields=["image"])
        only_main = self.client.get(variant.product.get_absolute_url(), {"sku": variant.sku})
        self.assertNotContains(only_main, "data-gallery-direction")
        photo = VariantPhoto.objects.create(variant=variant, image="catalog/uploaded-side.webp", label="Side view")
        response = self.client.get(variant.product.get_absolute_url(), {"sku": variant.sku, "photo": f"photo-{photo.pk}"})
        self.assertEqual([entry.label for entry in response.context["photos"]], ["Product photo", "Side view"])
        self.assertTrue(response.context["selected_photo"].url.endswith("/catalog/uploaded-side.webp"))
        self.assertNotContains(response, "/gallery/indigo-check/")

    def test_try_on_uses_the_requested_colour_and_separate_fabric_swatches(self):
        response = self.client.get(reverse("catalog:detail", args=["indigo-check"]), {"sku": "DRP-001-MOS"})
        self.assertContains(response, 'href="#try-on"')
        self.assertContains(response, 'id="try-on"')
        self.assertContains(response, 'data-try-on-photo-label>Try on me</label>')
        self.assertContains(response, 'value="automatic" data-try-on-mode checked')
        self.assertContains(response, 'value="manual" data-try-on-mode')
        self.assertContains(response, 'data-pose-worker="/static/js/try-on-pose-worker.js"')
        self.assertEqual(response.context["selected_variant"].sku, "DRP-001-MOS")
        self.assertEqual(
            {option["variant"].sku: option["texture_url"] for option in response.context["try_on_colours"]},
            {"DRP-001-IND": "/static/img/try-on/indigo-check.webp", "DRP-001-MOS": "/static/img/try-on/moss-check.webp"},
        )

    def test_try_on_prefers_sellers_fabric_and_avoids_unrelated_demo_textures(self):
        variant = Variant.objects.get(sku="DRP-001-MOS")
        variant.image = "catalog/actual-photo.webp"
        variant.save(update_fields=["image"])
        url = variant.product.get_absolute_url()
        self.assertNotContains(self.client.get(url), "try-on/moss-check.webp")

        variant.try_on_texture = "catalog/actual-fabric.webp"
        variant.save(update_fields=["try_on_texture"])
        self.assertContains(self.client.get(url), "catalog/actual-fabric.webp")

    def test_collection_uses_catalog_filters_and_preserves_staff_membership(self):
        collection = Collection.objects.get(slug="deep-colours")
        url = collection.get_absolute_url()
        response = self.client.get(url, {"fabric": "Cotton", "sort": "price-high"})
        self.assertEqual(
            [p.slug for p in response.context["products"]],
            [
                "espresso-stripe", "prussian-check", "ink-plum-stripe", "copper-pinstripe",
                "obsidian-check", "mulberry-check", "night-olive-check", "midnight-windowpane",
            ],
        )
        self.assertEqual(response.context["page_obj"].paginator.count, 9)
        collection.products.remove(*Product.objects.filter(slug__in=["midnight-windowpane", "obsidian-check"]))
        call_command("seed_demo", stdout=StringIO())
        self.assertNotContains(self.client.get(url), "Midnight Windowpane Lungi")
        self.assertNotContains(self.client.get(url), "Obsidian Copper Check Lungi")
        collection.active = False
        collection.save()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_sku_search_uses_the_matching_variant_price(self):
        url = reverse("catalog:shop")
        response = self.client.get(url, {"q": "DRP-001-MOS"})
        product, = response.context["products"]
        self.assertEqual(product.display_variant.sku, "DRP-001-MOS")
        self.assertEqual(product.display_variant.price, Decimal("820"))
        response = self.client.get(url, {"q": "DRP-001-MOS", "max_price": "800"})
        self.assertEqual(list(response.context["products"]), [])

    def test_pattern_navigation_reflects_catalog_updates(self):
        shop_url = reverse("catalog:shop")
        home_url = reverse("catalog:home")
        segments = ["print-batik", "solid", "stripe-check", "jacquard", "hand-painted", "block-print"]
        self.assertEqual(
            [segment.slug for segment in self.client.get(shop_url).context["navigation_collections"]], segments,
        )
        responses = {slug: self.client.get(reverse("catalog:collection", args=[slug])) for slug in segments}
        self.assertTrue(all(response.status_code == 200 and response.context["products"] for response in responses.values()))
        self.assertTrue(all(card[1] for card in self.client.get(home_url).context["collections"]))
        self.assertContains(responses["jacquard"], "Dobby &amp; Jacquard")
        self.assertEqual(
            {product.category.slug for product in responses["jacquard"].context["products"]}, {"dobby", "jacquard"},
        )
        hand_painted = responses["hand-painted"]
        hand_painted_url = hand_painted.context["collection"].get_absolute_url()
        self.assertEqual(
            {product.slug for product in hand_painted.context["products"]},
            {"teal-brushwork", "river-handprint", "reed-handprint", "shoal-handprint",
             "coral-handprint", "clay-palm-print", "limewash-print"},
        )
        printed_url = reverse("catalog:collection", args=["hand-printed"])
        self.assertRedirects(self.client.get(printed_url, {"category": "hand-printed"}),
                             f"{hand_painted_url}?category=hand-printed")
        filtered = self.client.get(hand_painted_url, {"category": "hand-printed"})
        self.assertEqual(filtered.context["page_obj"].paginator.count, 6)
        landing = self.client.get(reverse("catalog:landing"))
        self.assertContains(landing, f'href="{hand_painted_url}">Hand Painted</a>')
        self.assertNotContains(landing, f'href="{printed_url}"')
        home = self.client.get(home_url)
        self.assertContains(home, "lookbook-hand-painted.webp", count=1)
        self.assertNotContains(home, f'href="{printed_url}"')
        self.assertNotContains(self.client.get(reverse("catalog:collections")), f'href="{printed_url}"')
        stripe_check = responses["stripe-check"].context["collection"]
        self.assertIn("river-stripe", [product.slug for product in responses["stripe-check"].context["products"]])
        stripe_check.products.add(Product.objects.get(slug="river-stripe"))
        response = self.client.get(stripe_check.get_absolute_url(), {"category": "stripes"})
        self.assertEqual([product.slug for product in response.context["products"]].count("river-stripe"), 1)
        solid = responses["solid"].context["collection"]
        Product.objects.filter(slug="indigo-check").update(category=Category.objects.get(slug="plains"))
        self.assertIn("indigo-check", [product.slug for product in self.client.get(solid.get_absolute_url()).context["products"]])
        solid.show_in_navigation = False
        solid.save(update_fields=["show_in_navigation"])
        self.assertNotIn(solid, self.client.get(shop_url).context["navigation_collections"])
        self.assertNotIn(solid, [card[0] for card in self.client.get(home_url).context["collections"]])
        self.assertEqual(self.client.get(solid.get_absolute_url()).status_code, 200)

    def test_expanded_collections_include_five_new_designs_each_with_complete_galleries(self):
        expected = {}
        for design in ADDITIONAL_DESIGNS:
            expected.setdefault(design.collection, set()).add(design.slug)
        self.assertEqual(
            {collection: len(slugs) for collection, slugs in expected.items()},
            {"print-batik": 5, "solid": 5, "jacquard": 5, "hand-painted": 5, "block-print": 5, "deep-colours": 5},
        )
        for collection, slugs in expected.items():
            with self.subTest(collection=collection):
                response = self.client.get(reverse("catalog:collection", args=[collection]))
                self.assertEqual(response.status_code, 200)
                products = response.context["page_obj"].paginator.object_list
                self.assertTrue(slugs.issubset({product.slug for product in products}))

        variants = Variant.objects.filter(art_key__in=[design.slug for design in ADDITIONAL_DESIGNS])
        self.assertEqual(variants.count(), 30)
        for variant in variants.select_related("product"):
            with self.subTest(sku=variant.sku):
                photos = variant_photos(variant)
                self.assertEqual([photo.key for photo in photos], ["main", "full", "drape", "detail", "fold"])
                paths = [photo.url for photo in photos] + [try_on_texture_url(variant)]
                for path in paths:
                    self.assertTrue(finders.find(path.removeprefix("/static/")), path)

    def test_welcome_slides_reflect_seller_changes(self):
        slide = WelcomeSlide.objects.get(image_preset="welcome-courtyard")
        slide.title = "New cotton patterns"
        slide.position = 1
        slide.save(update_fields=["title", "position"])
        home_url = reverse("catalog:home")
        response = self.client.get(home_url)
        self.assertEqual(response.context["slides"][0], slide)
        self.assertContains(response, slide.title)
        self.assertContains(response, slide.collection.get_absolute_url())
        self.assertContains(response, 'class="lookbook-photo"', count=6)
        slide.active = False
        slide.save(update_fields=["active"])
        self.assertNotContains(self.client.get(home_url), slide.title)
        WelcomeSlide.objects.update(active=False)
        self.assertContains(self.client.get(home_url), "Welcome to")

    def test_welcome_is_a_distinct_entry_page(self):
        self.assertEqual(reverse("catalog:landing"), "/")
        self.assertEqual(reverse("catalog:home"), "/home/")
        for route in ("catalog:landing", "catalog:welcome"):
            response = self.client.get(reverse(route))
            self.assertContains(response, 'href="/home/">Enter the store</a>')
            self.assertContains(response, "drape-logo.gif")
            self.assertContains(response, "class=\"arrival-slide\"", count=3)
        self.assertNotContains(self.client.get(reverse("catalog:home")), "Enter the store")

    def test_saved_items_are_private_and_repeated_saves_are_safe(self):
        users = get_user_model().objects
        shopper = users.create_user(username="shopper", email="shopper@example.test")
        other = users.create_user(username="other", email="other@example.test")
        url = reverse("catalog:change_saved_product", args=["indigo-check"])
        saved = reverse("catalog:saved_products")
        self.assertEqual(self.client.get(saved).status_code, 302)
        self.client.force_login(shopper)
        self.assertEqual(self.client.get(url).status_code, 405)
        for _ in range(2):
            self.assertRedirects(
                self.client.post(url, {"action": "save", "sku": "DRP-001-MOS"}),
                reverse("catalog:detail", args=["indigo-check"]) + "?sku=DRP-001-MOS",
            )
        self.assertEqual(SavedProduct.objects.count(), 1)
        self.assertContains(self.client.get(saved), "Indigo Check Lungi")
        self.client.force_login(other)
        self.assertNotContains(self.client.get(saved), "Indigo Check Lungi")
        self.client.post(url, {"action": "remove"})
        self.assertEqual(SavedProduct.objects.count(), 1)
        self.client.force_login(shopper)
        self.assertRedirects(self.client.post(url, {"action": "remove", "source": "saved"}), saved)
        self.assertFalse(SavedProduct.objects.exists())

    def test_store_information_uses_database_copy_and_current_delivery_fee(self):
        shipping = StorePage.objects.get(slug="shipping")
        shipping.body = "Updated delivery information."
        shipping.save()
        self.assertContains(self.client.get(shipping.get_absolute_url()), shipping.body)
        self.assertContains(self.client.get(shipping.get_absolute_url()), "৳60")
        self.assertContains(self.client.get(reverse("catalog:sitemap")), shipping.get_absolute_url())

        seller = get_user_model().objects.create_user(username="editor", email="editor@example.test")
        call_command("setup_shop_roles", seller=seller.username, stdout=StringIO())
        seller.refresh_from_db()
        force_admin_login(self.client, seller)
        self.assertContains(self.client.get(reverse("admin:catalog_storepage_add")), 'name="title"')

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
            self.assertContains(response, f"?sku={match.variant.sku}#try-on")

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
        texture = SimpleUploadedFile("swatch.png", pixels.getvalue(), content_type="image/png")
        form = VariantAdminForm(data=fields, files={"image": image, "try_on_texture": texture}, instance=variant)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(Image.open(form.cleaned_data["image"]).format, "WEBP")
        self.assertEqual(Image.open(form.cleaned_data["try_on_texture"]).format, "WEBP")
        invalid = VariantAdminForm(data={**fields, "sku": "NEW-SKU", "on_hand": 1}, instance=variant)
        self.assertFalse(invalid.is_valid())
        self.assertIn("on_hand", invalid.errors)
        self.assertIn("sku", invalid.errors)
