import pyotp
from django.contrib.auth.signals import user_logged_in
from django.db import transaction
from django.dispatch import receiver
from django.utils import timezone

from apps.core.errors import BusinessError
from apps.core.services import audit

from .authz import clear_cache, require
from .models import Role, UserRole
from .permissions import CONFLICTING_ROLES


@receiver(user_logged_in)
def _stamp_session(sender, request, user, **kwargs):
    request.session["sv"] = user.session_version
    request.session["mfa_ok"] = False
    audit("auth.login", "User", user.pk, actor=user, ip=request.META.get("REMOTE_ADDR"))


def assign_role(actor, user, role_code, company, warehouse=None, sod_override_by=None):
    require(actor, "iam.role.assign", company=company)
    role = Role.objects.get(code=role_code)
    existing = set(user.role_grants.filter(active=True).values_list("role__code", flat=True))
    for a, b in CONFLICTING_ROLES:
        if (role_code == a and b in existing) or (role_code == b and a in existing):
            if sod_override_by is None:
                raise BusinessError("sod_conflict", f"Role {role_code} conflicts with an existing role",
                                    "هذا الدور يتعارض مع دور حالي (فصل المهام)")
            require(sod_override_by, "iam.sod.override", company=company)
            if sod_override_by.pk in (actor.pk, user.pk):
                raise BusinessError("sod_override_self", "Override must come from an independent approver",
                                    "يجب أن يأتي الاستثناء من معتمد مستقل")
    with transaction.atomic():
        grant, _ = UserRole.objects.update_or_create(
            user=user, role=role, company=company, warehouse=warehouse,
            defaults={"active": True, "granted_by": actor, "sod_override_approved_by": sod_override_by},
        )
        user.session_version += 1  # force re-login so the new permissions apply cleanly
        user.save(update_fields=["session_version"])
        audit("iam.role.assign", "User", user.pk, actor=actor, company=company,
              after={"role": role_code, "warehouse": getattr(warehouse, "code", None)})
    clear_cache(user)
    return grant


def deactivate_user(actor, user, reason):
    require(actor, "iam.user.manage", company=user.company)
    with transaction.atomic():
        user.is_active = False
        user.deactivated_at = timezone.now()
        user.deactivation_reason = reason
        user.session_version += 1
        user.save()
        user.role_grants.update(active=False)
        audit("iam.user.deactivate", "User", user.pk, actor=actor, reason=reason)
    clear_cache(user)


def mfa_begin(user):
    if not user.mfa_secret:
        user.mfa_secret = pyotp.random_base32()
        user.save(update_fields=["mfa_secret"])
    return pyotp.TOTP(user.mfa_secret).provisioning_uri(name=user.username, issuer_name="Dar Al Chail")


def mfa_verify(user, code):
    if not user.mfa_secret:
        return False
    ok = pyotp.TOTP(user.mfa_secret).verify(str(code).strip(), valid_window=1)
    audit("auth.mfa", "User", user.pk, actor=user, outcome="ok" if ok else "denied")
    if ok and not user.mfa_enabled:
        user.mfa_enabled = True
        user.save(update_fields=["mfa_enabled"])
    return ok
