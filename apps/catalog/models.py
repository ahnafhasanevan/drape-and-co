from uuid import uuid4

from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.urls import reverse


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
        )],
        help_text="Optional illustrative swatch. Upload a photo for the actual item.",
    )
    image = models.ImageField(upload_to=variant_image_path, blank=True)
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
