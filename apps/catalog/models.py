import uuid

from django.db import models
from django.db.models import Q


class Category(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140)
    sort = models.IntegerField(default=0)
    active = models.BooleanField(default=True)
    target_sku_count = models.PositiveIntegerField(default=0)
    restricted = models.BooleanField(default=False, help_text="Needs regulatory approval before publication")

    class Meta:
        ordering = ["sort", "id"]
        constraints = [models.UniqueConstraint(fields=["company", "slug"], name="uniq_category_slug")]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name_en

    def path(self, lang="ar"):
        node, parts = self, []
        while node:
            parts.append(getattr(node, f"name_{lang}"))
            node = node.parent
        return " / ".join(reversed(parts))

    def descendant_ids(self):
        ids, frontier = [self.id], [self.id]
        while frontier:
            frontier = list(Category.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
            ids.extend(frontier)
        return ids


class Brand(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    name_ar = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120)
    origin_country = models.CharField(max_length=2, blank=True)
    made_in_kuwait = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "name_en"], name="uniq_brand_name")]

    def __str__(self):
        return self.name_en


class Product(models.Model):
    """Product template. Variants are SKUs."""

    STATUS = [(s, s) for s in ("draft", "active", "hidden", "scheduled", "archived")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    name_ar = models.CharField(max_length=200)
    name_en = models.CharField(max_length=200)
    short_desc_ar = models.CharField(max_length=300, blank=True)
    short_desc_en = models.CharField(max_length=300, blank=True)
    desc_ar = models.TextField(blank=True)
    desc_en = models.TextField(blank=True)
    ingredients_ar = models.TextField(blank=True)
    ingredients_en = models.TextField(blank=True)
    warnings_ar = models.TextField(blank=True)
    warnings_en = models.TextField(blank=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, null=True, blank=True)
    origin_country = models.CharField(max_length=2, blank=True)
    manufacturer = models.CharField(max_length=150, blank=True)
    agent = models.CharField(max_length=150, blank=True)
    tags = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="draft", db_index=True)
    publish_at = models.DateTimeField(null=True, blank=True)
    slug = models.SlugField(max_length=200)
    seo_title_ar = models.CharField(max_length=200, blank=True)
    seo_title_en = models.CharField(max_length=200, blank=True)
    seo_desc_ar = models.CharField(max_length=300, blank=True)
    seo_desc_en = models.CharField(max_length=300, blank=True)
    alternatives = models.ManyToManyField("self", blank=True, symmetrical=False, related_name="+")
    complements = models.ManyToManyField("self", blank=True, symmetrical=False, related_name="+")
    search_text = models.TextField(blank=True, editable=False)  # normalised AR/EN names, brand, SKUs, barcodes
    # Listing projection (NFR-02): general-price "from" price and stock flag, maintained after commit by
    # apps.catalog.projection so filters/sorts run in SQL. Customer-specific prices are still resolved per card.
    price_from = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True, editable=False, db_index=True)
    in_stock = models.BooleanField(default=False, editable=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "slug"], name="uniq_product_slug")]

    def __str__(self):
        return self.name_en

    def rebuild_search_text(self, save=True):
        from .search import normalize
        parts = [self.name_ar, self.name_en, self.short_desc_ar, self.short_desc_en, " ".join(self.tags or [])]
        if self.brand_id:
            parts += [self.brand.name_ar, self.brand.name_en]
        if self.pk:
            for sku in self.skus.all():
                parts += [sku.code, sku.variant_label_ar, sku.variant_label_en]
                parts += [u.barcode for u in sku.sell_units.all() if u.barcode]
        self.search_text = normalize(" ".join(p for p in parts if p))
        if save and self.pk:
            Product.objects.filter(pk=self.pk).update(search_text=self.search_text)


class SlugRedirect(models.Model):
    """STO-09: 301 when a product slug changes."""

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    old_slug = models.SlugField(max_length=200)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "old_slug"], name="uniq_old_slug")]


class SKU(models.Model):
    """Sellable/stockable variant. Base unit is always a single piece; quantities are integers."""

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="skus")
    code = models.CharField(max_length=60)
    external_id = models.CharField(max_length=80, blank=True)
    variant_label_ar = models.CharField(max_length=120, blank=True)  # size/scent/colour
    variant_label_en = models.CharField(max_length=120, blank=True)
    base_uom = models.CharField(max_length=20, default="piece")
    content_label = models.CharField(max_length=40, blank=True)  # e.g. 500 ml
    weight_kg = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    length_cm = models.DecimalField(max_digits=8, decimal_places=1, default=0)
    width_cm = models.DecimalField(max_digits=8, decimal_places=1, default=0)
    height_cm = models.DecimalField(max_digits=8, decimal_places=1, default=0)
    tax_class = models.ForeignKey("tax.TaxClass", on_delete=models.PROTECT)
    track_lot = models.BooleanField(default=False)
    track_expiry = models.BooleanField(default=False)
    reorder_point = models.PositiveIntegerField(default=0)
    safety_stock = models.PositiveIntegerField(default=0)
    max_stock = models.PositiveIntegerField(default=0)
    lead_time_days = models.PositiveIntegerField(default=3)
    allow_backorder = models.BooleanField(default=False)
    min_margin = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    hazard_class = models.CharField(max_length=40, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_sku_code")]
        verbose_name = "SKU"

    def __str__(self):
        return self.code

    @property
    def has_moves(self):
        return self.stockmove_set.exists()


class SellUnit(models.Model):
    """Unit of sale for a SKU: piece / pack / carton with integer factor of base units (UOM conversion)."""

    UNITS = [("unit", "unit"), ("pack", "pack"), ("carton", "carton")]
    sku = models.ForeignKey(SKU, on_delete=models.PROTECT, related_name="sell_units")
    unit = models.CharField(max_length=10, choices=UNITS)
    factor = models.PositiveIntegerField()
    barcode = models.CharField(max_length=40, blank=True)
    barcode_type = models.CharField(max_length=10, default="EAN13")  # GTIN/EAN/UPC/INTERNAL
    sellable = models.BooleanField(default=True)
    purchasable = models.BooleanField(default=True)
    min_qty = models.PositiveIntegerField(default=1)
    max_qty = models.PositiveIntegerField(default=0)  # 0 = setting default

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["sku", "unit"], name="uniq_sellunit"),
            models.CheckConstraint(condition=Q(factor__gt=0), name="sellunit_factor_positive"),
        ]

    def __str__(self):
        return f"{self.sku.code}/{self.unit}x{self.factor}"


class Barcode(models.Model):
    """Unique barcode registry per company (covers sell-unit barcodes and extra/internal codes)."""

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    code = models.CharField(max_length=40)
    sell_unit = models.ForeignKey(SellUnit, on_delete=models.CASCADE, related_name="barcodes")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_barcode")]


class ProductMedia(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="media")
    image = models.ImageField(upload_to="products/", blank=True)
    image_url = models.CharField(max_length=300, blank=True)  # static placeholder in seed data
    alt_ar = models.CharField(max_length=200)
    alt_en = models.CharField(max_length=200)
    sort = models.IntegerField(default=0)
    licensed = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort", "id"]


class Review(models.Model):
    """Verified-buyer reviews only (STO-03)."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reviews")
    customer = models.ForeignKey("sales.Customer", on_delete=models.PROTECT)
    order_line = models.OneToOneField("sales.OrderLine", on_delete=models.PROTECT)
    rating = models.PositiveSmallIntegerField()
    text = models.TextField(blank=True)
    approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(rating__gte=1) & Q(rating__lte=5), name="review_rating_range")]
