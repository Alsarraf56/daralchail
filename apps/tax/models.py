from django.conf import settings
from django.db import models
from django.db.models import Q


class TaxClass(models.Model):
    TREATMENTS = [("taxable", "taxable"), ("zero_rated", "zero_rated"), ("exempt", "exempt"), ("out_of_scope", "out_of_scope")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    code = models.CharField(max_length=30)
    name_ar = models.CharField(max_length=100)
    name_en = models.CharField(max_length=100)
    treatment = models.CharField(max_length=15, choices=TREATMENTS, default="taxable")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_taxclass")]

    def __str__(self):
        return self.code


class TaxRule(models.Model):
    """Dated, versioned tax rule with maker/checker (TAX-01, TAX-03). Kuwait VAT ships DISABLED."""

    STATUS = [("disabled", "disabled"), ("active", "active")]
    STATE = [("proposed", "proposed"), ("approved", "approved"), ("rejected", "rejected")]
    ROUNDING = [("line", "line"), ("invoice", "invoice")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    country = models.CharField(max_length=2, default="KW")
    tax_class = models.ForeignKey(TaxClass, on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    status = models.CharField(max_length=10, choices=STATUS, default="disabled")
    rate = models.DecimalField(max_digits=7, decimal_places=4, default=0)  # 0.0500 = 5%
    inclusive = models.BooleanField(default=False)
    rounding = models.CharField(max_length=10, choices=ROUNDING, default="line")
    applies_to_shipping = models.BooleanField(default=True)
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, blank=True)
    state = models.CharField(max_length=10, choices=STATE, default="proposed")
    legal_basis = models.CharField(max_length=300, blank=True)
    proposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(rate__gte=0) & Q(rate__lt=1), name="taxrule_rate_range")]
