import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

U = settings.AUTH_USER_MODEL


class PaymentAttempt(models.Model):
    STATUS = [(s, s) for s in ("created", "pending", "authorized", "captured", "failed", "expired", "mismatch", "cancelled")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    order = models.ForeignKey("sales.Order", on_delete=models.PROTECT, related_name="payment_attempts")
    provider = models.CharField(max_length=20)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True)
    idempotency_key = models.CharField(max_length=100, unique=True)
    provider_ref = models.CharField(max_length=100, null=True, blank=True)
    gateway_token = models.CharField(max_length=100, blank=True)  # e.g. UPayments track_id / Hesabe token (from webhook/return)
    amount = models.DecimalField(max_digits=18, decimal_places=3)
    currency = models.CharField(max_length=3)
    method = models.CharField(max_length=20, blank=True)  # knet, card, applepay, cod
    status = models.CharField(max_length=12, choices=STATUS, default="created", db_index=True)
    redirect_url = models.CharField(max_length=500, blank=True)
    verified_amount = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    verified_currency = models.CharField(max_length=3, blank=True)
    last_error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    captured_at = models.DateTimeField(null=True, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "provider_ref"], condition=Q(provider_ref__isnull=False), name="uniq_provider_ref"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="attempt_amount_positive"),
        ]


class GatewayEvent(models.Model):
    """Webhook inbox. (provider, event_id) unique → processed at most once (T05)."""

    STATUS = [(s, s) for s in ("received", "processed", "ignored", "rejected", "failed", "dead")]
    provider = models.CharField(max_length=20)
    event_id = models.CharField(max_length=120)
    event_type = models.CharField(max_length=60, blank=True)
    provider_ref = models.CharField(max_length=100, blank=True)
    payload = models.JSONField(default=dict)  # sanitized: never card data
    signature_valid = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=STATUS, default="received")
    attempts = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["provider", "event_id"], name="uniq_gateway_event")]


class Refund(models.Model):
    STATUS = [(s, s) for s in ("requested", "approved", "pending", "succeeded", "failed", "rejected")]
    KIND = [("advance", "advance"), ("return", "return")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    order = models.ForeignKey("sales.Order", on_delete=models.PROTECT, related_name="refunds")
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, related_name="refunds")
    kind = models.CharField(max_length=10, choices=KIND, default="advance")
    credit_note = models.ForeignKey("sales.CreditNote", on_delete=models.PROTECT, null=True, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=3)
    status = models.CharField(max_length=10, choices=STATUS, default="requested", db_index=True)
    reason = models.CharField(max_length=300)
    idempotency_key = models.CharField(max_length=100, unique=True)
    provider_ref = models.CharField(max_length=100, blank=True)
    provider_attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True)
    requested_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    approved_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="refund_positive")]


class Settlement(models.Model):
    STATUS = [("imported", "imported"), ("reconciled", "reconciled"), ("variance", "variance")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    provider = models.CharField(max_length=20)
    payout_reference = models.CharField(max_length=100)
    payout_date = models.DateField()
    gross = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    fees = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    refunds = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    net = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    file_sha256 = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default="imported")
    imported_by = models.ForeignKey(U, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["provider", "payout_reference"], name="uniq_settlement_ref")]


class SettlementLine(models.Model):
    settlement = models.ForeignKey(Settlement, on_delete=models.PROTECT, related_name="lines")
    kind = models.CharField(max_length=12)  # payment | refund | chargeback
    provider_ref = models.CharField(max_length=100)
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, null=True, blank=True)
    gross = models.DecimalField(max_digits=18, decimal_places=3)
    fee = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    net = models.DecimalField(max_digits=18, decimal_places=3)
    matched = models.BooleanField(default=False)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["kind", "provider_ref", "settlement"], name="uniq_settlement_line")]


class Dispute(models.Model):
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, related_name="disputes")
    provider_ref = models.CharField(max_length=100)
    amount = models.DecimalField(max_digits=18, decimal_places=3)
    status = models.CharField(max_length=10, default="open")  # open | won | lost
    opened_at = models.DateTimeField(auto_now_add=True)


class SandboxTransaction(models.Model):
    """State held by the SANDBOX provider simulator (stands in for the provider's own database)."""

    provider_ref = models.CharField(max_length=100, unique=True)
    amount = models.DecimalField(max_digits=18, decimal_places=3)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=12, default="pending")  # pending | captured | failed
    refunded = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    refund_keys = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
