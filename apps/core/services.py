"""Cross-cutting services: audit, numbering, versioned settings, outbox."""
import datetime
import hashlib
import json
from decimal import Decimal

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .logging import get_correlation_id
from .models import AuditEvent, Company, OutboxEvent, Sequence, Setting

# Defaults for configurable, NON-critical settings (spec §0: editable defaults, decision recorded).
# Critical items (legal data, tax activation, payment keys, accounting policy) are NOT defaulted on.
DEFAULT_SETTINGS = {
    "inventory.reservation_ttl_minutes": 30,
    "inventory.safety_stock_reduces_available": False,
    "inventory.allow_backorder": False,
    "pricing.margin_policy": "block",  # warn | block  (PRI-03)
    "pricing.default_min_margin": "0.15",
    "purchasing.match_tolerance_qty_pct": "0",
    "purchasing.match_tolerance_price_pct": "0",
    "approvals.po_thresholds": [  # RBAC-02 example defaults; editable
        {"max": "250", "role": "purchasing_manager"},
        {"max": "1000", "role": "general_manager"},
        {"max": None, "role": "owner"},
    ],
    "approvals.refund_support_limit": "10.000",
    "shipping.min_order": "7.000",
    "shipping.tiers": [  # SHP-01 initial policy; NOT approved for publication
        {"from": "7.000", "to": "14.999", "fee": "1.000"},
        {"from": "15.000", "to": "29.999", "fee": "0.750"},
        {"from": "30.000", "to": None, "fee": "0.000"},
    ],
    "shipping.free_max_weight_kg": "25",
    "payments.cod_enabled": False,
    "payments.methods": [],  # chosen in Control panel → Payment methods (codes: myfatoorah, tap, upayments, hesabe, cod)
    "orders.max_qty_per_line": 500,
    "tax.kw_vat_status": "disabled",
    "legal.policies_approved": False,
}


def audit(action, object_type, object_id="", actor=None, company=None, before=None, after=None,
          reason="", outcome="ok", ip=None):
    """Write an append-only audit row. Never pass secrets, card data or passwords here."""
    return AuditEvent.objects.create(
        action=action,
        object_type=object_type,
        object_id=str(object_id or ""),
        actor=actor if (actor is not None and getattr(actor, "pk", None)) else None,
        actor_label=(getattr(actor, "username", "") or "system") if actor is not None else "system",
        company=company,
        before=_jsonable(before),
        after=_jsonable(after),
        reason=reason[:500],
        outcome=outcome,
        correlation_id=get_correlation_id() or "",
        ip=ip,
    )


def _jsonable(value):
    if value is None:
        return None
    return json.loads(json.dumps(value, default=_default))


def _default(o):
    if isinstance(o, Decimal):
        return str(o)
    if isinstance(o, (datetime.date, datetime.datetime)):
        return o.isoformat()
    return str(o)


PREFIXES = {
    "ORDER": "DAC-", "INVOICE": "INV-", "CREDIT": "CRN-", "PO": "PO-", "GRN": "GRN-", "JE": "JE-",
    "RMA": "RMA-", "SHIP": "SHP-", "BILL": "BILL-", "VPAY": "VPAY-", "ADJ": "ADJ-", "TRF": "TRF-",
    "CNT": "CNT-", "SETTLE": "STL-", "REFUND": "RFD-",
}


def next_number(company, code):
    """Gap-free number. Must be called inside the transaction that creates the document."""
    with transaction.atomic():
        seq, _ = Sequence.objects.select_for_update().get_or_create(
            company=company, code=code, defaults={"prefix": PREFIXES.get(code, code + "-")}
        )
        seq = Sequence.objects.select_for_update().get(pk=seq.pk)
        value = seq.next_value
        seq.next_value = value + 1
        seq.save(update_fields=["next_value"])
    return f"{seq.prefix}{str(value).zfill(seq.padding)}"


def get_setting(key, company=None, at=None, default=None):
    at = at or timezone.now()
    qs = Setting.objects.filter(key=key, effective_from__lte=at)
    row = qs.filter(company=company).order_by("-effective_from", "-version").first() if company else None
    if row is None:
        row = qs.filter(company__isnull=True).order_by("-effective_from", "-version").first()
    if row is not None:
        return row.value
    if default is not None:
        return default
    return DEFAULT_SETTINGS.get(key)


def set_setting(key, value, actor, company=None, effective_from=None, reason=""):
    """Versioned write. Effective dates in the past are refused (no retroactive change, CFG-01)."""
    now = timezone.now()
    effective_from = effective_from or now
    if effective_from < now - datetime.timedelta(seconds=5):
        from .errors import BusinessError
        raise BusinessError("retroactive_setting", "Settings cannot be changed retroactively",
                            "لا يمكن تعديل الإعدادات بأثر رجعي")
    with transaction.atomic():
        last = Setting.objects.filter(key=key, company=company).aggregate(m=Max("version"))["m"] or 0
        before = get_setting(key, company)
        row = Setting.objects.create(key=key, company=company, value=_jsonable(value), effective_from=effective_from,
                                     version=last + 1, created_by=actor, reason=reason)
        audit("setting.change", "Setting", key, actor=actor, company=company, before={"value": before},
              after={"value": row.value, "effective_from": effective_from}, reason=reason)
    return row


def enqueue(topic, payload, dedupe_key=None):
    """Outbox write: call inside the business transaction."""
    if dedupe_key and OutboxEvent.objects.filter(dedupe_key=dedupe_key).exists():
        return OutboxEvent.objects.get(dedupe_key=dedupe_key)
    return OutboxEvent.objects.create(topic=topic, payload=_jsonable(payload), dedupe_key=dedupe_key)


def default_company():
    return Company.objects.order_by("id").first()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
