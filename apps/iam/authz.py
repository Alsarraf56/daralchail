"""Server-side authorization. Every service that mutates or reads protected data calls require()."""
from decimal import Decimal

from apps.core.errors import BusinessError, PermissionDeniedError
from apps.core.services import audit, get_setting


def _grants(user):
    cache = getattr(user, "_dac_grants", None)
    if cache is None:
        cache = list(user.role_grants.filter(active=True).select_related("role"))
        user._dac_grants = cache
    return cache


def clear_cache(user):
    if hasattr(user, "_dac_grants"):
        del user._dac_grants


def role_codes(user):
    if not user or not user.is_authenticated:
        return set()
    return {g.role.code for g in _grants(user)}


def has_perm(user, code, company=None, warehouse=None):
    if not user or not getattr(user, "is_authenticated", False) or not user.is_active:
        return False
    for g in _grants(user):
        if code not in g.role.permissions:
            continue
        if company is not None and g.company_id != getattr(company, "pk", company):
            continue
        if warehouse is not None and g.warehouse_id is not None and g.warehouse_id != getattr(warehouse, "pk", warehouse):
            continue
        return True
    return False


def require(user, code, company=None, warehouse=None, obj_type="", obj_id=""):
    if not has_perm(user, code, company=company, warehouse=warehouse):
        audit("authz.denied", obj_type or "permission", obj_id or code,
              actor=user if getattr(user, "is_authenticated", False) else None,
              outcome="denied", reason=code)
        raise PermissionDeniedError(code)


def require_not_self(user, maker, action):
    """Maker/checker: the approver must be a different person (RBAC-02, T38, T40)."""
    if maker is not None and user is not None and maker.pk == user.pk:
        audit("sod.denied", "approval", action, actor=user, outcome="denied", reason="self-approval")
        raise BusinessError("self_approval", "You cannot approve your own request",
                            "لا يمكنك اعتماد طلب أنشأته بنفسك", status=403)


def po_approver_role(amount):
    """Return the minimum role required for a PO of this amount (configurable thresholds)."""
    amount = Decimal(str(amount))
    for tier in get_setting("approvals.po_thresholds"):
        if tier["max"] is None or amount < Decimal(tier["max"]):
            return tier["role"]
    return "owner"


ROLE_RANK = {"purchasing_manager": 1, "general_manager": 2, "owner": 3}


def can_approve_po_amount(user, amount):
    needed = ROLE_RANK.get(po_approver_role(amount), 3)
    have = max((ROLE_RANK.get(r, 0) for r in role_codes(user)), default=0)
    return have >= needed


def mask(user, field_perm, value, company=None):
    """Field-level visibility: return None when the user may not see the value."""
    return value if has_perm(user, field_perm, company=company) else None
