from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT, null=True, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    preferred_lang = models.CharField(max_length=2, default="ar")
    mfa_enabled = models.BooleanField(default=False)
    mfa_secret = models.CharField(max_length=64, blank=True)  # TOTP seed; never rendered after enrolment
    session_version = models.PositiveIntegerField(default=1)
    supplier = models.ForeignKey("purchasing.Supplier", on_delete=models.PROTECT, null=True, blank=True)
    carrier = models.ForeignKey("shipping.Carrier", on_delete=models.PROTECT, null=True, blank=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)
    deactivation_reason = models.CharField(max_length=300, blank=True)


class Role(models.Model):
    code = models.CharField(max_length=40, unique=True)
    name_ar = models.CharField(max_length=100)
    name_en = models.CharField(max_length=100)
    permissions = models.JSONField(default=list)
    is_system = models.BooleanField(default=True)

    def __str__(self):
        return self.code


class UserRole(models.Model):
    """Role grant with scope (company / warehouse)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="role_grants")
    role = models.ForeignKey(Role, on_delete=models.PROTECT)
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT, null=True, blank=True)
    active = models.BooleanField(default=True)
    granted_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    granted_at = models.DateTimeField(auto_now_add=True)
    sod_override_approved_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "role", "company", "warehouse"], name="uniq_user_role_scope")]


class OneTimeCode(models.Model):
    """Short numeric code sent by email (account verification / password reset). Only a keyed hash is stored."""

    PURPOSES = [("verify", "verify"), ("reset", "reset")]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="one_time_codes")
    purpose = models.CharField(max_length=10, choices=PURPOSES)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["user", "purpose", "created_at"])]
