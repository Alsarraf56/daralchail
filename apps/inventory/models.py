from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Warehouse(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    code = models.CharField(max_length=20)
    name_ar = models.CharField(max_length=100)
    name_en = models.CharField(max_length=100)
    address = models.TextField(blank=True)
    active = models.BooleanField(default=True)
    priority = models.IntegerField(default=0)  # lower = preferred for allocation

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_wh_code")]
        ordering = ["priority", "id"]

    def __str__(self):
        return self.code


class Location(models.Model):
    KINDS = [("sellable", "sellable"), ("receiving", "receiving"), ("quarantine", "quarantine"),
             ("damaged", "damaged"), ("transit", "transit")]
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="locations")
    code = models.CharField(max_length=30)
    kind = models.CharField(max_length=12, choices=KINDS, default="sellable")
    aisle = models.CharField(max_length=10, blank=True)
    rack = models.CharField(max_length=10, blank=True)
    bin = models.CharField(max_length=10, blank=True)
    is_default = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["warehouse", "code"], name="uniq_location")]

    def __str__(self):
        return f"{self.warehouse.code}/{self.code}"


class Lot(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    code = models.CharField(max_length=60)
    expiry_date = models.DateField(null=True, blank=True)
    manufacture_date = models.DateField(null=True, blank=True)
    supplier = models.ForeignKey("purchasing.Supplier", on_delete=models.PROTECT, null=True, blank=True)
    blocked = models.BooleanField(default=False)  # recall / quality hold
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["sku", "code"], name="uniq_lot"),
            models.CheckConstraint(condition=Q(expiry_date__isnull=True) | Q(manufacture_date__isnull=True)
                                   | Q(expiry_date__gte=F("manufacture_date")), name="lot_expiry_after_mfg"),
        ]

    def __str__(self):
        return self.code


class StockMove(models.Model):
    """Append-only stock ledger (DB trigger blocks UPDATE/DELETE). qty is signed, in base units."""

    TYPES = [(t, t) for t in ("receipt", "sale", "transfer_out", "transfer_in", "adjustment", "count", "opening",
                              "damage", "return", "return_to_supplier", "quarantine", "release_quarantine", "pick")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True)
    qty = models.BigIntegerField()
    unit_cost = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    value = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    move_type = models.CharField(max_length=20, choices=TYPES)
    ref_type = models.CharField(max_length=30)
    ref_id = models.CharField(max_length=64)
    idem_key = models.CharField(max_length=150, unique=True, null=True, blank=True)
    reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["sku", "location"]), models.Index(fields=["ref_type", "ref_id"])]
        constraints = [models.CheckConstraint(condition=~Q(qty=0), name="move_nonzero")]


class StockQuant(models.Model):
    """Projection of moves per (sku, location, lot). Never negative."""

    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True)
    qty = models.BigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["sku", "location", "lot"], name="uniq_quant", nulls_distinct=False),
            models.CheckConstraint(condition=Q(qty__gte=0), name="quant_nonnegative"),
        ]


class StockLevel(models.Model):
    """Lockable per (sku, warehouse) row used for atomic reservation (INV-02)."""

    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    on_hand_sellable = models.BigIntegerField(default=0)
    reserved = models.BigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["sku", "warehouse"], name="uniq_level"),
            models.CheckConstraint(condition=Q(on_hand_sellable__gte=0), name="level_onhand_nonneg"),
            models.CheckConstraint(condition=Q(reserved__gte=0), name="level_reserved_nonneg"),
        ]


class Valuation(models.Model):
    """Weighted-average cost state per company+SKU (policy pending accountant approval)."""

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    qty = models.BigIntegerField(default=0)
    value = models.DecimalField(max_digits=18, decimal_places=3, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company", "sku"], name="uniq_valuation"),
            models.CheckConstraint(condition=Q(qty__gte=0), name="valuation_qty_nonneg"),
        ]


class Reservation(models.Model):
    STATUS = [("active", "active"), ("consumed", "consumed"), ("released", "released"), ("expired", "expired")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    qty = models.PositiveBigIntegerField()
    order_line = models.ForeignKey("sales.OrderLine", on_delete=models.PROTECT, null=True, blank=True, related_name="reservations")
    status = models.CharField(max_length=10, choices=STATUS, default="active", db_index=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    released_reason = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)


class Transfer(models.Model):
    STATUS = [("draft", "draft"), ("in_transit", "in_transit"), ("received", "received"), ("cancelled", "cancelled")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    source = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    destination = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=12, choices=STATUS, default="draft")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class TransferLine(models.Model):
    transfer = models.ForeignKey(Transfer, on_delete=models.PROTECT, related_name="lines")
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    qty = models.PositiveBigIntegerField()
    # filled at dispatch: per-lot breakdown [{lot_id, qty, unit_cost}]
    allocations = models.JSONField(default=list, blank=True)


class CycleCount(models.Model):
    STATUS = [("open", "open"), ("submitted", "submitted"), ("approved", "approved"), ("rejected", "rejected")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    blind = models.BooleanField(default=True)
    status = models.CharField(max_length=10, choices=STATUS, default="open")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class CycleCountLine(models.Model):
    count = models.ForeignKey(CycleCount, on_delete=models.PROTECT, related_name="lines")
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True)
    expected_qty = models.BigIntegerField()  # snapshot; hidden from counters when blind
    counted_qty = models.BigIntegerField(null=True, blank=True)

    @property
    def variance(self):
        return None if self.counted_qty is None else self.counted_qty - self.expected_qty


class StockAdjustment(models.Model):
    KINDS = [("opening", "opening"), ("adjustment", "adjustment"), ("damage", "damage")]
    STATUS = [("draft", "draft"), ("approved", "approved"), ("rejected", "rejected")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    kind = models.CharField(max_length=12, choices=KINDS)
    status = models.CharField(max_length=10, choices=STATUS, default="draft")
    reason = models.CharField(max_length=300, blank=True)
    reference = models.CharField(max_length=100, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class StockAdjustmentLine(models.Model):
    adjustment = models.ForeignKey(StockAdjustment, on_delete=models.PROTECT, related_name="lines")
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    lot_code = models.CharField(max_length=60, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    qty = models.BigIntegerField()  # signed
    unit_cost = models.DecimalField(max_digits=18, decimal_places=6, default=0)
