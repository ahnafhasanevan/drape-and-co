from io import BytesIO
from warnings import catch_warnings, simplefilter

from django import forms
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import Category, Collection, Fabric, Occasion, Variant, VariantPhoto, WelcomeSlide


class ShopForm(forms.Form):
    q = forms.CharField(label="Search", required=False, max_length=120)
    category = forms.ModelChoiceField(
        queryset=Category.objects.all(), to_field_name="slug", empty_label="All patterns", required=False,
    )
    fabric = forms.ChoiceField(choices=[("", "Any fabric"), *Fabric.choices], required=False)
    occasion = forms.ChoiceField(choices=[("", "Any occasion"), *Occasion.choices], required=False)
    min_price = forms.DecimalField(label="Minimum price", min_value=0, decimal_places=2, max_digits=10, required=False)
    max_price = forms.DecimalField(label="Maximum price", min_value=0, decimal_places=2, max_digits=10, required=False)
    min_rating = forms.TypedChoiceField(
        label="Minimum demo rating", coerce=int, empty_value=None, required=False,
        choices=[("", "Any rating")] + [(n, f"{n} stars and up") for n in range(1, 6)],
    )
    sort = forms.ChoiceField(label="Sort by", required=False, choices=[
        ("", "Featured"), ("price-low", "Price: low to high"),
        ("price-high", "Price: high to low"), ("top-rated", "Top rated"),
    ])

    def clean(self):
        data = super().clean()
        low, high = data.get("min_price"), data.get("max_price")
        if low is not None and high is not None and low > high:
            self.add_error("max_price", "Maximum price must be at least the minimum price.")
        return data


class FinderForm(forms.Form):
    budget = forms.DecimalField(label="Maximum budget (BDT)", min_value=0, decimal_places=2, max_digits=10)
    fabric = forms.ChoiceField(choices=[("", "Any fabric"), *Fabric.choices], required=False)
    occasion = forms.ChoiceField(choices=[("", "Any occasion"), *Occasion.choices], required=False)


class VariantAdminForm(forms.ModelForm):
    class Meta:
        model = Variant
        fields = "__all__"

    def clean_sku(self):
        sku = self.cleaned_data["sku"]
        if self.instance.pk and sku != self.instance.sku:
            raise forms.ValidationError("Keep the original SKU so existing product links continue to work.")
        return sku

    def clean_on_hand(self):
        quantity = self.cleaned_data["on_hand"]
        if quantity < self.instance.reserved:
            raise forms.ValidationError(f"At least {self.instance.reserved} units are already reserved.")
        return quantity

    def clean_image(self):
        return normalize_shop_image(self.cleaned_data.get("image"), (1600, 2000))

    def clean_try_on_texture(self):
        return normalize_shop_image(self.cleaned_data.get("try_on_texture"), (800, 1200))


class WelcomeSlideAdminForm(forms.ModelForm):
    class Meta:
        model = WelcomeSlide
        fields = "__all__"

    def clean_image(self):
        return normalize_shop_image(self.cleaned_data.get("image"), (1920, 1080))


class VariantPhotoAdminForm(forms.ModelForm):
    class Meta:
        model = VariantPhoto
        fields = "__all__"

    def clean_image(self):
        return normalize_shop_image(self.cleaned_data.get("image"), (1600, 2000))


class CollectionAdminForm(forms.ModelForm):
    class Meta:
        model = Collection
        fields = "__all__"

    def clean_lookbook_image(self):
        return normalize_shop_image(self.cleaned_data.get("lookbook_image"), (1200, 1500))


def normalize_shop_image(uploaded, max_size):
    if not uploaded or not hasattr(uploaded, "content_type"):
        return uploaded
    if uploaded.size > 5 * 1024 * 1024:
        raise forms.ValidationError("Choose an image under 5 MB.")
    try:
        with catch_warnings():
            simplefilter("error", Image.DecompressionBombWarning)
            uploaded.seek(0)
            with Image.open(uploaded) as photo:
                if photo.format not in {"JPEG", "PNG", "WEBP"} or photo.width * photo.height > 16_000_000:
                    raise forms.ValidationError("Choose a JPEG, PNG, or WebP up to 16 megapixels.")
                normalized = ImageOps.exif_transpose(photo).convert("RGB")
                normalized.thumbnail(max_size)
                buffer = BytesIO()
                normalized.save(buffer, "WEBP", quality=85)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise forms.ValidationError("The uploaded image could not be read.") from error
    return ContentFile(buffer.getvalue(), name="image.webp")
