import uuid

from django.conf import settings
from django.db import models


class Currency(models.Model):
    code = models.CharField(max_length=3, primary_key=True)
    name_ar = models.CharField(max_length=60)
    name_en = models.CharField(max_length=60)
    precision = models.PositiveSmallIntegerField(default=3)  # KWD 3, USD 2, JPY 0
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.code


class Company(models.Model):
    code = models.CharField(max_length=20, unique=True)
    legal_name_ar = models.CharField(max_length=200)
    legal_name_en = models.CharField(max_length=200)
    # Critical legal data: blank until approved by the owner (spec §0, §23)
    commercial_license_no = models.CharField(max_length=60, blank=True)
    tax_registration_no = models.CharField(max_length=60, blank=True)
    legal_data_approved = models.BooleanField(default=False)
    country = models.CharField(max_length=2, default="KW")
    timezone = models.CharField(max_length=40, default="Asia/Kuwait")
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    address_ar = models.TextField(blank=True)
    address_en = models.TextField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "companies"

    def __str__(self):
        return self.code


class Setting(models.Model):
    """Versioned configuration (CFG-01). Each change is a new row; the latest effective row wins."""

    company = models.ForeignKey(Company, on_delete=models.PROTECT, null=True, blank=True)
    key = models.CharField(max_length=100, db_index=True)
    value = models.JSONField()
    effective_from = models.DateTimeField()
    version = models.PositiveIntegerField(default=1)
    reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["key", "company", "-effective_from"])]
        constraints = [models.UniqueConstraint(fields=["company", "key", "version"], name="uniq_setting_version")]


class AuditEvent(models.Model):
    """Append-only (DB trigger). SEC-01."""

    id = models.BigAutoField(primary_key=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    actor_label = models.CharField(max_length=150, blank=True)
    company = models.ForeignKey(Company, on_delete=models.PROTECT, null=True, blank=True)
    object_type = models.CharField(max_length=60, db_index=True)
    object_id = models.CharField(max_length=64, blank=True, db_index=True)
    action = models.CharField(max_length=60, db_index=True)
    outcome = models.CharField(max_length=10, default="ok")  # ok | denied | error
    reason = models.CharField(max_length=500, blank=True)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)


class Sequence(models.Model):
    """Gap-free document numbering, locked with SELECT FOR UPDATE."""

    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    code = models.CharField(max_length=30)  # ORDER, INVOICE, CREDIT, PO, GRN, JE, RMA, SHIP, BILL
    prefix = models.CharField(max_length=20)
    next_value = models.PositiveBigIntegerField(default=1)
    padding = models.PositiveSmallIntegerField(default=6)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_sequence")]


class OutboxEvent(models.Model):
    """Transactional outbox (ARC-02). Written in the same DB transaction as the business change."""

    STATUS = [("pending", "pending"), ("done", "done"), ("failed", "failed"), ("dead", "dead")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    topic = models.CharField(max_length=80, db_index=True)
    payload = models.JSONField()
    status = models.CharField(max_length=10, choices=STATUS, default="pending", db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=8)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    dedupe_key = models.CharField(max_length=200, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)


class Attachment(models.Model):
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=64)
    file = models.FileField(upload_to="attachments/%Y/%m/")
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["object_type", "object_id"])]
