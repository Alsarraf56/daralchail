from django.conf import settings
from django.db import models
from django.db.models import Q

U = settings.AUTH_USER_MODEL


class PriceList(models.Model):
    KINDS = [("contract", "contract"), ("segment", "segment"), ("general", "general")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=KINDS, default="general")
    segment = models.CharField(max_length=30, blank=True)  # retail / wholesale / b2b
    customer = models.ForeignKey("sales.Customer", on_delete=models.PROTECT, null=True, blank=True)
    channel = models.CharField(max_length=20, blank=True)  # '' = all channels
    currency = models.ForeignKey("core.Currency", on_delete=models.PROTECT, default="KWD")
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, blank=True)
    priority = models.IntegerField(default=100)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class PriceListItem(models.Model):
    price_list = models.ForeignKey(PriceList, on_delete=models.PROTECT, related_name="items")
    sell_unit = models.ForeignKey("catalog.SellUnit", on_delete=models.PROTECT, related_name="prices")
    min_qty = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=18, decimal_places=3)
    compare_at_price = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)  # must be a real former price
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["price_list", "sell_unit", "min_qty"], name="uniq_price_item"),
            models.CheckConstraint(condition=Q(price__gte=0), name="price_nonnegative"),
        ]


class PriceHistory(models.Model):
    item = models.ForeignKey(PriceListItem, on_delete=models.PROTECT, related_name="history")
    old_price = models.DecimalField(max_digits=18, decimal_places=3, null=True)
    new_price = models.DecimalField(max_digits=18, decimal_places=3)
    changed_by = models.ForeignKey(U, on_delete=models.PROTECT)
    changed_at = models.DateTimeField(auto_now_add=True)
    margin_exception = models.ForeignKey("MarginException", on_delete=models.PROTECT, null=True, blank=True)


class MarginException(models.Model):
    """Dated approval to sell a SKU below its minimum margin (PRI-03, T11)."""

    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    min_unit_price = models.DecimalField(max_digits=18, decimal_places=3)  # lowest approved price per base unit
    reason = models.CharField(max_length=300)
    requested_by = models.ForeignKey(U, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    valid_to = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)


class Coupon(models.Model):
    KINDS = [("percent", "percent"), ("amount", "amount"), ("free_shipping", "free_shipping")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    code = models.CharField(max_length=40)
    kind = models.CharField(max_length=15, choices=KINDS)
    value = models.DecimalField(max_digits=18, decimal_places=3, default=0)  # percent as 10.000 = 10%
    min_basket = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    max_uses = models.PositiveIntegerField(null=True, blank=True)
    max_uses_per_customer = models.PositiveIntegerField(null=True, blank=True)
    uses_count = models.PositiveIntegerField(default=0)
    reserved_count = models.PositiveIntegerField(default=0)
    first_order_only = models.BooleanField(default=False)
    stackable = models.BooleanField(default=False)
    priority = models.IntegerField(default=100)
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, blank=True)
    budget = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    spent = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    supplier_funded_by = models.ForeignKey("purchasing.Supplier", on_delete=models.PROTECT, null=True, blank=True)
    active = models.BooleanField(default=True)
    show_in_banner = models.BooleanField(default=False)  # advertised in the storefront's top strip
    created_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_coupon_code")]

    def __str__(self):
        return self.code


class CouponRedemption(models.Model):
    STATUS = [("reserved", "reserved"), ("consumed", "consumed"), ("released", "released")]
    coupon = models.ForeignKey(Coupon, on_delete=models.PROTECT, related_name="redemptions")
    order = models.ForeignKey("sales.Order", on_delete=models.PROTECT, related_name="coupon_redemptions")
    customer = models.ForeignKey("sales.Customer", on_delete=models.PROTECT, null=True, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    status = models.CharField(max_length=10, choices=STATUS, default="reserved")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["coupon", "order"], name="uniq_coupon_order")]
