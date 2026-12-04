from django.conf import settings
from django.db import models
from django.db.models import Q


class Account(models.Model):
    TYPES = [("asset", "asset"), ("liability", "liability"), ("equity", "equity"), ("income", "income"), ("expense", "expense")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    code = models.CharField(max_length=20)
    name_ar = models.CharField(max_length=150)
    name_en = models.CharField(max_length=150)
    type = models.CharField(max_length=10, choices=TYPES)
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    is_group = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    # Sub-classification used by statements: current/non_current, cogs, operating, other, contra_revenue
    subtype = models.CharField(max_length=30, blank=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_account_code")]

    def __str__(self):
        return f"{self.code} {self.name_en}"

    @property
    def debit_normal(self):
        return self.type in ("asset", "expense")


class AccountMapping(models.Model):
    """Posting-key → account (ACC-02). Editable by the finance team; changes are audited."""

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    key = models.CharField(max_length=60)
    account = models.ForeignKey(Account, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "key"], name="uniq_account_mapping")]


class FiscalPeriod(models.Model):
    STATE = [("open", "open"), ("closed", "closed")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    start = models.DateField()
    end = models.DateField()
    state = models.CharField(max_length=6, choices=STATE, default="open")
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    reopen_reason = models.CharField(max_length=300, blank=True)
    reopened_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    reopen_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "year", "month"], name="uniq_period")]
        ordering = ["year", "month"]

    def __str__(self):
        return f"{self.year}-{self.month:02d}"


class JournalEntry(models.Model):
    STATE = [("draft", "draft"), ("approved", "approved"), ("posted", "posted"), ("reversed", "reversed")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30, blank=True)
    date = models.DateField()
    period = models.ForeignKey(FiscalPeriod, on_delete=models.PROTECT)
    state = models.CharField(max_length=10, choices=STATE, default="draft", db_index=True)
    source_type = models.CharField(max_length=40)  # manual, order, payment, settlement, grn, bill, ...
    source_id = models.CharField(max_length=64)
    event_type = models.CharField(max_length=60)
    version = models.PositiveIntegerField(default=1)
    memo = models.CharField(max_length=300, blank=True)
    currency = models.CharField(max_length=3, default="KWD")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    posted_at = models.DateTimeField(null=True, blank=True)
    reversal_of = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversed_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company", "source_type", "source_id", "event_type", "version"],
                                    condition=~Q(source_type="manual"), name="uniq_posting_source"),
            models.UniqueConstraint(fields=["company", "number"], condition=~Q(number=""), name="uniq_je_number"),
        ]
        indexes = [models.Index(fields=["company", "date"]), models.Index(fields=["source_type", "source_id"])]
        verbose_name_plural = "journal entries"

    def __str__(self):
        return self.number or f"JE draft {self.pk}"


class JournalLine(models.Model):
    entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT)
    debit = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    credit = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    partner_type = models.CharField(max_length=20, blank=True)  # customer, supplier, carrier, gateway
    partner_id = models.CharField(max_length=64, blank=True)
    warehouse_code = models.CharField(max_length=20, blank=True)
    cost_center = models.CharField(max_length=30, blank=True)
    channel = models.CharField(max_length=20, blank=True)
    memo = models.CharField(max_length=300, blank=True)
    # Reconciliation key: e.g. gateway clearing per transaction (PAY-03 / T16)
    match_key = models.CharField(max_length=100, blank=True, db_index=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(debit__gte=0) & Q(credit__gte=0), name="jl_nonnegative"),
            models.CheckConstraint(condition=(Q(debit=0) & Q(credit__gt=0)) | (Q(credit=0) & Q(debit__gt=0)), name="jl_one_side"),
        ]
