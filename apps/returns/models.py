from django.conf import settings
from django.db import models

U = settings.AUTH_USER_MODEL


class ReturnRequest(models.Model):
    STATUS = [(s, s) for s in ("requested", "approved", "rejected", "inspected", "closed")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    order = models.ForeignKey("sales.Order", on_delete=models.PROTECT, related_name="returns")
    invoice = models.ForeignKey("sales.Invoice", on_delete=models.PROTECT, related_name="returns")
    status = models.CharField(max_length=10, choices=STATUS, default="requested", db_index=True)
    reason = models.CharField(max_length=300)
    resolution = models.CharField(max_length=10, default="refund")  # refund | credit | replace
    requested_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    decided_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    inspected_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    decision_note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class ReturnLine(models.Model):
    CONDITIONS = [("pending", "pending"), ("sellable", "sellable"), ("quarantine", "quarantine"), ("damaged", "damaged")]
    request = models.ForeignKey(ReturnRequest, on_delete=models.PROTECT, related_name="lines")
    invoice_line = models.ForeignKey("sales.InvoiceLine", on_delete=models.PROTECT, related_name="return_lines")
    qty_base = models.PositiveBigIntegerField()
    condition = models.CharField(max_length=10, choices=CONDITIONS, default="pending")
    refund_net = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    refund_tax = models.DecimalField(max_digits=18, decimal_places=3, default=0)
