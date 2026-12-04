from django.conf import settings
from django.db import models
from django.db.models import Q

U = settings.AUTH_USER_MODEL


class Supplier(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    code = models.CharField(max_length=30)
    name_ar = models.CharField(max_length=200)
    name_en = models.CharField(max_length=200)
    license_no = models.CharField(max_length=60, blank=True)
    address = models.TextField(blank=True)
    contact_name = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    currency = models.ForeignKey("core.Currency", on_delete=models.PROTECT, default="KWD")
    payment_terms_days = models.PositiveSmallIntegerField(default=30)  # 15/30/60/90
    credit_limit = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    lead_time_days = models.PositiveSmallIntegerField(default=3)
    min_order_value = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    contract_expiry = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_supplier_code")]

    def __str__(self):
        return self.name_en

    def approved_bank_account(self):
        return self.bank_accounts.filter(status="approved").first()


class SupplierBankAccount(models.Model):
    """Maker/checker controlled (PUR-01, T40)."""

    STATUS = [("pending", "pending"), ("approved", "approved"), ("rejected", "rejected"), ("superseded", "superseded")]
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="bank_accounts")
    bank_name = models.CharField(max_length=100)
    iban = models.CharField(max_length=40)
    account_name = models.CharField(max_length=150)
    status = models.CharField(max_length=10, choices=STATUS, default="pending")
    proposed_by = models.ForeignKey(U, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    @property
    def iban_masked(self):
        return ("*" * max(len(self.iban) - 4, 0)) + self.iban[-4:]


class SupplierProduct(models.Model):
    """Supplier price list line: cost per BASE unit, effective dated."""

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="products")
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT, related_name="supplier_products")
    supplier_sku = models.CharField(max_length=60, blank=True)
    purchase_unit_factor = models.PositiveIntegerField(default=1)
    moq = models.PositiveIntegerField(default=1)
    unit_cost = models.DecimalField(max_digits=18, decimal_places=6)
    currency = models.ForeignKey("core.Currency", on_delete=models.PROTECT, default="KWD")
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    is_default = models.BooleanField(default=False)


class SupplierAvailability(models.Model):
    """Virtual supplier stock (INV-01): NOT owned, never in valuation."""

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT)
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    qty = models.PositiveIntegerField()
    confirmed_at = models.DateTimeField()
    lead_time_days = models.PositiveSmallIntegerField(default=2)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["supplier", "sku"], name="uniq_supplier_avail")]


class PurchaseOrder(models.Model):
    STATUS = [(s, s) for s in ("draft", "pending_approval", "approved", "rejected", "sent", "partially_received",
                               "received", "closed", "cancelled")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    revision = models.PositiveSmallIntegerField(default=0)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchase_orders")
    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT)
    status = models.CharField(max_length=20, choices=STATUS, default="draft", db_index=True)
    currency = models.ForeignKey("core.Currency", on_delete=models.PROTECT, default="KWD")
    expected_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    total = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    created_by = models.ForeignKey(U, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "number", "revision"], name="uniq_po_number_rev")]

    def __str__(self):
        return self.number


class POLine(models.Model):
    po = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="lines")
    sku = models.ForeignKey("catalog.SKU", on_delete=models.PROTECT)
    qty = models.PositiveBigIntegerField()  # base units
    unit_cost = models.DecimalField(max_digits=18, decimal_places=6)  # per base unit, before tax
    qty_received = models.PositiveBigIntegerField(default=0)
    qty_rejected = models.PositiveBigIntegerField(default=0)
    qty_billed = models.PositiveBigIntegerField(default=0)

    @property
    def amount(self):
        from apps.core.money import q
        return q(self.unit_cost * self.qty)


class Receipt(models.Model):
    """GRN. supplier_delivery_ref is unique per PO so a re-sent GRN is not booked twice (PUR-03)."""

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    po = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="receipts")
    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT)
    supplier_delivery_ref = models.CharField(max_length=60)
    received_by = models.ForeignKey(U, on_delete=models.PROTECT, related_name="+")
    received_at = models.DateTimeField(auto_now_add=True)
    value = models.DecimalField(max_digits=18, decimal_places=3, default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["po", "supplier_delivery_ref"], name="uniq_grn_ref")]


class ReceiptLine(models.Model):
    receipt = models.ForeignKey(Receipt, on_delete=models.PROTECT, related_name="lines")
    po_line = models.ForeignKey(POLine, on_delete=models.PROTECT)
    qty_accepted = models.PositiveBigIntegerField()
    qty_rejected = models.PositiveBigIntegerField(default=0)
    reject_reason = models.CharField(max_length=200, blank=True)
    lot = models.ForeignKey("inventory.Lot", on_delete=models.PROTECT, null=True, blank=True)
    unit_cost = models.DecimalField(max_digits=18, decimal_places=6)


class VendorBill(models.Model):
    STATUS = [(s, s) for s in ("draft", "variance", "matched", "posted", "partially_paid", "paid", "cancelled")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="bills")
    supplier_invoice_ref = models.CharField(max_length=60)
    po = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="bills")
    bill_date = models.DateField()
    due_date = models.DateField()
    status = models.CharField(max_length=15, choices=STATUS, default="draft", db_index=True)
    subtotal = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    tax = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    total = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    amount_paid = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    match_result = models.JSONField(default=dict, blank=True)
    variance_approved_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    variance_reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(U, on_delete=models.PROTECT, related_name="+")
    posted_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["supplier", "supplier_invoice_ref"], name="uniq_supplier_bill_ref"),
            models.CheckConstraint(condition=Q(amount_paid__lte=models.F("total")), name="bill_not_overpaid"),
        ]


class VendorBillLine(models.Model):
    bill = models.ForeignKey(VendorBill, on_delete=models.PROTECT, related_name="lines")
    po_line = models.ForeignKey(POLine, on_delete=models.PROTECT)
    qty = models.PositiveBigIntegerField()
    unit_cost = models.DecimalField(max_digits=18, decimal_places=6)
    tax = models.DecimalField(max_digits=18, decimal_places=3, default=0)


class VendorPayment(models.Model):
    STATUS = [("proposed", "proposed"), ("approved", "approved"), ("paid", "paid"), ("rejected", "rejected")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    bill = models.ForeignKey(VendorBill, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=18, decimal_places=3)
    bank_account = models.ForeignKey(SupplierBankAccount, on_delete=models.PROTECT)
    status = models.CharField(max_length=10, choices=STATUS, default="proposed")
    proposed_by = models.ForeignKey(U, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    paid_reference = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="vpay_positive")]
