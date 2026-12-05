from uuid import uuid4

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.urls import reverse

from .demo_designs import ADDITIONAL_DESIGNS


class Fabric(models.TextChoices):
    COTTON = "Cotton", "Cotton"
    COTTON_BLEND = "Cotton blend", "Cotton blend"
    LINEN_BLEND = "Linen blend", "Linen blend"


class Occasion(models.TextChoices):
    EVERYDAY = "Everyday", "Everyday"
    GIFT = "Gifting", "Gifting"
    FESTIVE = "Festive", "Festive"


class Category(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


def lookbook_image_path(instance, filename):
    return f"lookbook/{uuid4().hex}.webp"


class Collection(models.Model):
    name = models.CharField(max_length=80)
    slug = models.SlugField(unique=True)
    description = models.TextField()
    products = models.ManyToManyField("Product", related_name="collections", blank=True)
    categories = models.ManyToManyField(
        Category, related_name="collections", blank=True,
        help_text="Include all active products in the selected patterns, alongside any individually selected products.",
    )
    show_in_navigation = models.BooleanField(default=False, help_text="Show in the dropdown and welcome-page pattern grid.")
    lookbook_image = models.ImageField(upload_to=lookbook_image_path, blank=True)
    lookbook_preset = models.CharField(max_length=30, blank=True, choices=[
        ("lookbook-print-batik", "Print & Batik"),
        ("lookbook-solid", "Solid"),
        ("lookbook-stripe-check", "Stripe & Check"),
        ("lookbook-dobby-jacquard", "Dobby & Jacquard"),
        ("lookbook-hand-painted", "Hand Painted"),
        ("lookbook-block-print", "Block Print"),
    ], help_text="An uploaded lookbook image takes priority over the preset.")
    lookbook_alt = models.CharField(max_length=150, blank=True, verbose_name="Lookbook image alternative text")
    active = models.BooleanField(default=True)
    position = models.PositiveSmallIntegerField(default=100)

    class Meta:
        ordering = ["position", "name", "pk"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("catalog:collection", args=[self.slug])


def welcome_image_path(instance, filename):
    return f"welcome/{uuid4().hex}.webp"


class WelcomeSlide(models.Model):
    title = models.CharField(max_length=80)
    accent_text = models.CharField(max_length=35, blank=True)
    description = models.CharField(max_length=220)
    image = models.ImageField(upload_to=welcome_image_path, blank=True)
    image_preset = models.CharField(max_length=20, choices=[
        ("welcome-terrace", "Checked lungis on the veranda"),
        ("welcome-courtyard", "Indigo batik in the courtyard"),
        ("welcome-studio", "Solid lungis in the studio"),
        ("drape-campaign", "Everyday lungis"),
        ("printed-campaign", "Printed textiles"),
    ], default="welcome-terrace")
    image_alt = models.CharField(max_length=150, blank=True, verbose_name="Image alternative text")
    collection = models.ForeignKey(Collection, null=True, blank=True, on_delete=models.SET_NULL)
    link_label = models.CharField(max_length=40, default="Shop lungis")
    active = models.BooleanField(default=True)
    position = models.PositiveSmallIntegerField(default=100)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return f"{self.title} {self.accent_text}".strip()


class StorePage(models.Model):
    title = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    body = models.TextField(help_text="Use blank lines to separate paragraphs.")

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("catalog:store_page", args=[self.slug])


class Product(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=120, unique=True)
    description = models.TextField()
    fabric = models.CharField(max_length=30, choices=Fabric.choices)
    occasion = models.CharField(max_length=30, choices=Occasion.choices)
    width_cm = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    length_cm = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    care = models.CharField(max_length=250)
    active = models.BooleanField(default=True, db_index=True)
    position = models.PositiveSmallIntegerField(default=100)

    class Meta:
        ordering = ["position", "name", "pk"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("catalog:detail", args=[self.slug])

    @property
    def display_variant(self):
        if hasattr(self, "_display_variants"):
            return next(iter(self._display_variants), None)
        return self.variants.order_by("price", "sku").first()

    @property
    def art_key(self):
        variant = self.display_variant
        return variant.art_key if variant else ""


class SavedProduct(models.Model):
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="saved_entries")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "product"], name="catalog_unique_saved_product")]


def variant_image_path(instance, filename):
    return f"catalog/{uuid4().hex}.webp"


class Variant(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    sku = models.SlugField("SKU", max_length=60, unique=True)
    label = models.CharField(max_length=70)
    swatch = models.CharField(
        max_length=7,
        validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "Enter a six-digit hex colour such as #263B5E.")],
    )
    art_key = models.CharField(
        max_length=20, blank=True,
        choices=[(key, key.replace("-", " ").title()) for key in (
            "indigo-check", "river-stripe", "clay-check", "moss-check", "charcoal-plain", "sand-stripe",
            "midnight-grid", "plum-check", "forest-check", "copper-stripe",
            "indigo-batik", "antique-jacquard", "river-handprint", "terracotta-block",
            "indigo-dobby", "teal-brushwork",
        )] + [(design.slug, design.name.removesuffix(" Lungi")) for design in ADDITIONAL_DESIGNS],
        help_text="Optional illustrative swatch. Upload a photo for the actual item.",
    )
    image = models.ImageField(upload_to=variant_image_path, blank=True)
    try_on_texture = models.ImageField(
        "try-on fabric swatch", upload_to=variant_image_path, blank=True,
        help_text="Upload a front-facing rectangular crop of the fabric. Keep the floor and background out of the crop.",
    )
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    on_hand = models.PositiveIntegerField(default=0)
    reserved = models.PositiveIntegerField(default=0, editable=False)

    class Meta:
        ordering = ["sku"]
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gte=0), name="catalog_nonnegative_price"),
            models.CheckConstraint(condition=models.Q(on_hand__gte=models.F("reserved")), name="catalog_sufficient_stock"),
        ]

    @property
    def available(self):
        return self.on_hand - self.reserved

    def __str__(self):
        return f"{self.product.name} · {self.label} ({self.sku})"


class VariantPhoto(models.Model):
    variant = models.ForeignKey(Variant, on_delete=models.CASCADE, related_name="gallery_photos")
    image = models.ImageField(upload_to=variant_image_path)
    label = models.CharField(max_length=60)
    alt_text = models.CharField(max_length=160, blank=True)
    position = models.PositiveSmallIntegerField(default=100)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return self.label


class DemoRating(models.Model):
    """Fictional catalog examples, kept separate from future verified-purchase ratings."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="demo_ratings")
    sample = models.PositiveSmallIntegerField()
    stars = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["product", "sample"], name="catalog_distinct_demo_rating"),
            models.CheckConstraint(condition=models.Q(stars__range=(1, 5)), name="catalog_valid_demo_rating"),
        ]
