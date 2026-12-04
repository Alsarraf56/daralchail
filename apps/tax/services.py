"""Tax engine. Returns an immutable snapshot that is stored on each document line (TAX-02)."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.errors import BusinessError
from apps.core.money import D, q
from apps.core.services import audit
from apps.iam.authz import require, require_not_self

from .models import TaxRule


def effective_rule(company, tax_class, at=None):
    at = at or timezone.now()
    return (
        TaxRule.objects.filter(company=company, tax_class=tax_class, state="approved", valid_from__lte=at)
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=at))
        .order_by("-valid_from", "-id")
        .first()
    )


def compute(company, tax_class, amount, at=None, precision=3, is_shipping=False):
    """amount is the line amount as priced (gross if the rule is inclusive, net otherwise).

    Returns dict: base, tax, gross, snapshot.
    """
    amount = D(amount)
    treatment = tax_class.treatment if tax_class else "out_of_scope"
    rule = effective_rule(company, tax_class, at) if tax_class else None
    snap = {"tax_class": getattr(tax_class, "code", None), "treatment": treatment, "rule_id": None,
            "rate": "0", "inclusive": False, "status": "not_applicable"}
    if rule is None or rule.status != "active" or treatment in ("exempt", "out_of_scope") or (is_shipping and not rule.applies_to_shipping):
        if rule is not None:
            snap.update(rule_id=rule.id, status=rule.status)
        return {"base": q(amount, precision), "tax": q(0, precision), "gross": q(amount, precision), "snapshot": snap}
    rate = D(rule.rate) if treatment == "taxable" else Decimal("0")
    snap.update(rule_id=rule.id, rate=str(rate), inclusive=rule.inclusive, status="active", rounding=rule.rounding)
    if rule.inclusive:
        gross = q(amount, precision)
        base = q(gross / (1 + rate), precision)
        tax = gross - base
    else:
        base = q(amount, precision)
        tax = q(base * rate, precision)
        gross = base + tax
    return {"base": base, "tax": tax, "gross": gross, "snapshot": snap}


def propose_rule(actor, company, tax_class, name, rate, inclusive, valid_from, status="active", valid_to=None, legal_basis=""):
    require(actor, "tax.rule.propose", company=company)
    if valid_from < timezone.now() - timezone.timedelta(minutes=1):
        raise BusinessError("retroactive_tax", "Tax rules cannot start in the past", "لا يمكن أن تبدأ قاعدة الضريبة بتاريخ سابق")
    rule = TaxRule.objects.create(company=company, tax_class=tax_class, name=name, rate=D(rate), inclusive=inclusive,
                                  valid_from=valid_from, valid_to=valid_to, status=status, proposed_by=actor,
                                  legal_basis=legal_basis)
    audit("tax.rule.propose", "TaxRule", rule.pk, actor=actor, company=company,
          after={"rate": rate, "inclusive": inclusive, "valid_from": valid_from, "status": status})
    return rule


def approve_rule(actor, rule):
    require(actor, "tax.rule.approve", company=rule.company)
    require_not_self(actor, rule.proposed_by, "tax.rule.approve")
    with transaction.atomic():
        rule = TaxRule.objects.select_for_update().get(pk=rule.pk)
        if rule.state != "proposed":
            raise BusinessError("bad_state", "Rule is not awaiting approval", "القاعدة ليست بانتظار الاعتماد")
        # close the previous open-ended rule for the same class at the new start
        TaxRule.objects.filter(company=rule.company, tax_class=rule.tax_class, state="approved", valid_to__isnull=True,
                               valid_from__lt=rule.valid_from).update(valid_to=rule.valid_from)
        rule.state = "approved"
        rule.approved_by = actor
        rule.approved_at = timezone.now()
        rule.save()
        audit("tax.rule.approve", "TaxRule", rule.pk, actor=actor, company=rule.company)
    return rule
