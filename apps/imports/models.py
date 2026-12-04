from django.conf import settings
from django.db import models

U = settings.AUTH_USER_MODEL


class ImportJob(models.Model):
    KINDS = [("products", "products"), ("opening_stock", "opening_stock"), ("images", "images")]
    MODES = [("create_only", "create_only"), ("update_only", "update_only"), ("upsert", "upsert")]
    STATUS = [(s, s) for s in ("uploaded", "validated", "invalid", "queued", "running", "committed", "failed")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    kind = models.CharField(max_length=15, choices=KINDS)
    mode = models.CharField(max_length=12, choices=MODES, default="create_only")
    file = models.FileField(upload_to="imports/%Y/%m/")
    original_name = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64, db_index=True)
    status = models.CharField(max_length=10, choices=STATUS, default="uploaded", db_index=True)
    total_rows = models.PositiveIntegerField(default=0)
    processed_rows = models.PositiveIntegerField(default=0)
    errors = models.JSONField(default=list, blank=True)  # [{row, column, code, message}]
    summary = models.JSONField(default=dict, blank=True)
    row_results = models.JSONField(default=list, blank=True)
    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT, null=True, blank=True)
    adjustment = models.ForeignKey("inventory.StockAdjustment", on_delete=models.PROTECT, null=True, blank=True)
    created_by = models.ForeignKey(U, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
