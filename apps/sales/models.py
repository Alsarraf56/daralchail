import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q

U = settings.AUTH_USER_MODEL


class Customer(models.Model):
    SEGMENTS = [("retail", "retail"), ("wholesale", "wholesale"), ("b2b", "b2b")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    user = models.OneToOneField(U, on_delete=models.PROTECT, null=True, blank=True, related_name="customer")
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    segment = models.CharField(max_length=10, choices=SEGMENTS, default="retail")
    locale = models.CharField(max_length=2, default="ar")
    is_guest = models.BooleanField(default=False)
    marketing_consent = models.BooleanField(default=False)
    marketing_consent_at = models.DateTimeField(null=True, blank=True)
    tax_status = models.CharField(max_length=20, default="standard")
    tax_number = models.CharField(max_length=40, blank=True)
    erasure_requested_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Address(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="addresses")
    label = models.CharField(max_length=40, blank=True)
    country = models.CharField(max_length=2, default="KW")
    zone = models.ForeignKey("shipping.DeliveryZone", on_delete=models.PROTECT)
    block = models.CharField(max_length=20)  # القطعة
    street = models.CharField(max_length=100)
    avenue = models.CharField(max_length=60, blank=True)  # الجادة
    building = models.CharField(max_length=40)
    floor = models.CharField(max_length=10, blank=True)
    apartment = models.CharField(max_length=10, blank=True)
    notes = models.CharField(max_length=300, blank=True)
    is_default = models.BooleanField(default=False)

    def snapshot(self):
        return {"country": self.country, "zone_id": self.zone_id, "governorate_ar": self.zone.governorate_ar,
                "governorate_en": self.zone.governorate_en, "area_ar": self.zone.area_ar, "area_en": self.zone.area_en,
                "block": self.block, "street": self.street, "avenue": self.avenue, "building": self.building,
                "floor": self.floor, "apartment": self.apartment, "notes": self.notes}


class Cart(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    token = models.UUIDField(default=uuid.uuid4, unique=True)
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True)
    coupon_codes = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)


class CartLine(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="lines")
    sell_unit = models.ForeignKey("catalog.SellUnit", on_delete=models.PROTECT)
    qty = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["cart", "sell_unit"], name="uniq_cart_line")]


class Wishlist(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="wishlist")
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE)
    list_name = models.CharField(max_length=40, default="favourites")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "product", "list_name"], name="uniq_wishlist")]


class Order(models.Model):
    STATUS = [(s, s) for s in ("draft", "pending", "confirmed", "processing", "completed", "cancelled")]
    PAYMENT = [(s, s) for s in ("unpaid", "pending", "authorized", "captured", "failed", "partially_refunded", "refunded", "chargeback")]
    FULFILMENT = [(s, s) for s in ("unallocated", "reserved", "picking", "packed", "dispatched", "delivered", "failed", "returned")]
    CHANNELS = [(s, s) for s in ("web", "manual", "phone", "whatsapp", "b2b")]

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    access_token = models.UUIDField(default=uuid.uuid4, editable=False)  # guest order status link
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="orders")
    channel = models.CharField(max_length=10, choices=CHANNELS, default="web")
    status = models.CharField(max_length=10, choices=STATUS, default="pending", db_index=True)
    payment_status = models.CharField(max_length=20, choices=PAYMENT, default="unpaid", db_index=True)
    fulfillment_status = models.CharField(max_length=12, choices=FULFILMENT, default="unallocated", db_index=True)
    currency = models.ForeignKey("core.Currency", on_delete=models.PROTECT, default="KWD")
    subtotal = models.DecimalField(max_digits=18, decimal_places=3, default=0)  # merchandise at list price, pre-tax basis
    discount_total = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    shipping_fee = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    shipping_tax = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    tax_total = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    total = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    amount_paid = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    amount_refunded = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    advance_applied = models.DecimalField(max_digits=18, decimal_places=3, default=0)  # prepayment consumed by invoices
    contact_name = models.CharField(max_length=150)
    contact_phone = models.CharField(max_length=30)
    contact_email = models.EmailField(blank=True)
    address = models.JSONField()
    zone = models.ForeignKey("shipping.DeliveryZone", on_delete=models.PROTECT)
    slot = models.JSONField(null=True, blank=True)
    notes = models.CharField(max_length=500, blank=True)
    weight_kg = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    shipping_rule = models.CharField(max_length=60, blank=True)
    idempotency_key = models.CharField(max_length=80)
    terms_version = models.CharField(max_length=20, blank=True)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    needs_resolution = models.BooleanField(default=False)
    resolution_reason = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company", "number"], name="uniq_order_number"),
            models.UniqueConstraint(fields=["company", "idempotency_key"], name="uniq_order_idem"),
            models.CheckConstraint(condition=Q(amount_refunded__lte=F("amount_paid")), name="order_refund_le_paid"),
        ]

    def __str__(self):
        return self.number


class OrderLine(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="lines")
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    sell_unit = models.ForeignKey("catalog.SellUnit", on_delete=models.PROTECT)
    name_ar = models.CharField(max_length=250)
    name_en = models.CharField(max_length=250)
    unit = models.CharField(max_length=10)
    factor = models.PositiveIntegerField()
    qty = models.PositiveIntegerField()  # in sell units
    qty_base = models.PositiveBigIntegerField()
    list_price = models.DecimalField(max_digits=18, decimal_places=3)  # per sell unit
    price_source = models.CharField(max_length=60, blank=True)
    discount = models.DecimalField(max_digits=18, decimal_places=3, default=0)  # total on line
    net_amount = models.DecimalField(max_digits=18, decimal_places=3)  # list*qty - discount (tax basis or gross if inclusive)
    tax_amount = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    tax_snapshot = models.JSONField(default=dict)
    gross_amount = models.DecimalField(max_digits=18, decimal_places=3)
    cost_snapshot = models.DecimalField(max_digits=18, decimal_places=6, default=0)  # per base unit, at order time
    cogs_actual = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    qty_base_delivered = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0), name="orderline_qty_positive")]


class OrderEvent(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="events")
    at = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True)
    field = models.CharField(max_length=20)
    from_value = models.CharField(max_length=20, blank=True)
    to_value = models.CharField(max_length=20, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    override = models.BooleanField(default=False)


class Invoice(models.Model):
    STATUS = [("draft", "draft"), ("posted", "posted"), ("partially_credited", "partially_credited"), ("credited", "credited")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="invoices")
    shipment = models.OneToOneField("shipping.Shipment", on_delete=models.PROTECT, null=True, blank=True, related_name="invoice")
    status = models.CharField(max_length=20, choices=STATUS, default="draft")
    issued_at = models.DateTimeField(null=True, blank=True)
    currency = models.ForeignKey("core.Currency", on_delete=models.PROTECT, default="KWD")
    customer_snapshot = models.JSONField(default=dict)
    company_snapshot = models.JSONField(default=dict)
    subtotal = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    discount_total = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    shipping_fee = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    tax_total = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    total = models.DecimalField(max_digits=18, decimal_places=3, default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "number"], name="uniq_invoice_number")]


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="lines")
    order_line = models.ForeignKey(OrderLine, on_delete=models.PROTECT, related_name="invoice_lines")
    name_ar = models.CharField(max_length=250)
    name_en = models.CharField(max_length=250)
    unit = models.CharField(max_length=10)
    factor = models.PositiveIntegerField()
    qty_base = models.PositiveBigIntegerField()
    unit_price = models.DecimalField(max_digits=18, decimal_places=3)  # per sell unit
    discount = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    net_amount = models.DecimalField(max_digits=18, decimal_places=3)
    tax_amount = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    tax_snapshot = models.JSONField(default=dict)
    gross_amount = models.DecimalField(max_digits=18, decimal_places=3)
    cogs = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    returned_qty_base = models.PositiveBigIntegerField(default=0)
    pending_return_qty_base = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(returned_qty_base__lte=F("qty_base"))
                                              & Q(pending_return_qty_base__lte=F("qty_base") - F("returned_qty_base")),
                                              name="invline_return_bounded")]


class CreditNote(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="credit_notes")
    return_request = models.OneToOneField("returns.ReturnRequest", on_delete=models.PROTECT, null=True, blank=True)
    reason = models.CharField(max_length=300)
    net_amount = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    tax_amount = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    total = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    issued_at = models.DateTimeField(auto_now_add=True)
    lines = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "number"], name="uniq_credit_number")]
