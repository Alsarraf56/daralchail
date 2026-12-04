"""T11, T12, T26–T35: pricing guard, coupons stacking, tax engine, ledger invariants, ACC-05."""
import datetime
from decimal import Decimal

import pytest
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.core.errors import BusinessError, PermissionDeniedError
from apps.core.money import min_price_for_margin
from apps.ledger import services as ledger
from apps.ledger.models import JournalEntry, JournalLine
from apps.pricing import services as pricing
from apps.pricing.models import Coupon
from apps.reports import services as reports
from apps.tax import services as tax
from apps.tax.models import TaxClass
from tests.conftest import make_sku, stock

L = ledger.Line


# ---------- T11 ----------
def test_T11_min_price_for_margin_formula():
    assert min_price_for_margin(Decimal("0.430"), Decimal("0.30")) == Decimal("0.615")


def test_T11_price_below_margin_blocked_until_exception_approved(w):
    sku = make_sku(w, "T11", unit_price="0.700", pack=0, carton=0, cost="0.430")
    sku.min_margin = Decimal("0.30")
    sku.save()
    su = sku.units["unit"]
    assert pricing.min_allowed_price(su) == Decimal("0.615")
    with pytest.raises(BusinessError) as e:
        pricing.set_price(w.u["sales_manager"], w.general, su, "0.600")
    assert e.value.code == "below_min_margin"
    pricing.set_price(w.u["sales_manager"], w.general, su, "0.615")  # exactly at the floor is fine
    exc = pricing.request_margin_exception(w.u["sales_manager"], sku, "0.600", "clearance", timezone.now() + datetime.timedelta(days=3))
    with pytest.raises(BusinessError):  # requester cannot approve own exception
        pricing.approve_margin_exception(w.u["sales_manager"], exc)
    pricing.approve_margin_exception(w.u["finance_manager"], exc)
    item = pricing.set_price(w.u["sales_manager"], w.general, su, "0.600")
    assert item.price == Decimal("0.600") and item.history.last().margin_exception == exc


# ---------- T12 ----------
def _coupon(w, code, stackable=False, kind="percent", value="10", **kw):
    return Coupon.objects.create(company=w.company, code=code, kind=kind, value=Decimal(value), stackable=stackable,
                                 valid_from=timezone.now() - datetime.timedelta(hours=1), **kw)


def test_T12_non_stackable_coupons_refused(w):
    _coupon(w, "A10")
    _coupon(w, "B5", kind="amount", value="5")
    with pytest.raises(BusinessError) as e:
        pricing.validate_coupons(w.company, ["A10", "B5"], Decimal("50"))
    assert e.value.code == "coupon_not_stackable"
    _coupon(w, "S1", stackable=True, value="10", priority=1)
    _coupon(w, "S2", stackable=True, kind="amount", value="2", priority=2)
    res = pricing.validate_coupons(w.company, ["S2", "S1"], Decimal("50"))
    assert [c.code for c, _, _ in res] == ["S1", "S2"]  # documented priority order
    assert [a for _, a, _ in res] == [Decimal("5.000"), Decimal("2.000")]


def test_discount_allocation_residue():
    alloc = pricing.allocate_discount([Decimal("1.000"), Decimal("1.000"), Decimal("1.000")], Decimal("1.000"))
    assert sum(alloc) == Decimal("1.000")


# ---------- T26–T30 ----------
def test_T26_tax_disabled_by_default(w):
    r = tax.compute(w.company, w.std, Decimal("25.000"))
    assert r["tax"] == Decimal("0.000") and r["gross"] == Decimal("25.000") and r["snapshot"]["status"] == "not_applicable"


def _rule(w, inclusive, rate="0.05", start=None, cls=None):
    rule = tax.propose_rule(w.u["accountant"], w.company, cls or w.std, "Test VAT", rate, inclusive,
                            start or timezone.now())
    return tax.approve_rule(w.u["finance_manager"].__class__.objects.get(username="owner"), rule)


def test_tax_rule_requires_independent_approval(w):
    rule = tax.propose_rule(w.u["accountant"], w.company, w.std, "VAT", "0.05", False, timezone.now())
    with pytest.raises(PermissionDeniedError):
        tax.approve_rule(w.u["accountant"], rule)
    with pytest.raises(BusinessError):
        tax.approve_rule(w.u["owner"], tax.propose_rule(w.u["owner"], w.company, w.std, "VAT2", "0.05", False, timezone.now()))


def test_T27_exclusive_5pct(w):
    _rule(w, inclusive=False)
    r = tax.compute(w.company, w.std, Decimal("25.000"))
    assert (r["base"], r["tax"], r["gross"]) == (Decimal("25.000"), Decimal("1.250"), Decimal("26.250"))


def test_T28_inclusive_5pct(w):
    _rule(w, inclusive=True)
    r = tax.compute(w.company, w.std, Decimal("25.000"))
    assert (r["base"], r["tax"], r["gross"]) == (Decimal("23.810"), Decimal("1.190"), Decimal("25.000"))


def test_T29_rate_change_with_future_effective_date(w):
    _rule(w, inclusive=False, rate="0.05")
    before = tax.compute(w.company, w.std, Decimal("10.000"))
    future = timezone.now() + datetime.timedelta(days=30)
    _rule(w, inclusive=False, rate="0.10", start=future)
    assert tax.compute(w.company, w.std, Decimal("10.000"))["tax"] == Decimal("0.500")
    assert tax.compute(w.company, w.std, Decimal("10.000"), at=future + datetime.timedelta(hours=1))["tax"] == Decimal("1.000")
    assert before["snapshot"]["rate"] == "0.0500"  # stored snapshots keep the old rate


def test_T29_retroactive_tax_rule_refused(w):
    with pytest.raises(BusinessError):
        tax.propose_rule(w.u["accountant"], w.company, w.std, "VAT", "0.05", False, timezone.now() - datetime.timedelta(days=2))


def test_T30_exempt_zero_out_of_scope_distinct(w):
    for code in ("ZERO", "EXEMPT", "OUT_OF_SCOPE"):
        _rule(w, inclusive=False, cls=TaxClass.objects.get(company=w.company, code=code))
    z = tax.compute(w.company, TaxClass.objects.get(company=w.company, code="ZERO"), Decimal("10"))
    e = tax.compute(w.company, TaxClass.objects.get(company=w.company, code="EXEMPT"), Decimal("10"))
    o = tax.compute(w.company, TaxClass.objects.get(company=w.company, code="OUT_OF_SCOPE"), Decimal("10"))
    assert z["tax"] == e["tax"] == o["tax"] == Decimal("0.000")
    assert {z["snapshot"]["treatment"], e["snapshot"]["treatment"], o["snapshot"]["treatment"]} == {"zero_rated", "exempt", "out_of_scope"}
    assert z["snapshot"]["status"] == "active"  # zero-rated is a taxable supply at 0%


# ---------- T31–T34 ledger ----------
def test_T31_unbalanced_entry_refused(w):
    with pytest.raises(BusinessError) as e:
        ledger.post_event(w.company, "test", 1, "x", [L("cash", debit="10"), L("bank", credit="9.999")])
    assert e.value.code == "je_unbalanced"
    with pytest.raises(BusinessError):
        ledger.create_manual(w.u["accountant"], w.company, timezone.localdate(), "bad", [L("cash", debit="1")])


def test_T31_db_trigger_blocks_unbalanced_post_even_via_sql(w):
    je = ledger.create_manual(w.u["accountant"], w.company, timezone.localdate(), "m", [L("cash", debit="5"), L("bank", credit="5")])
    JournalLine.objects.filter(entry=je).first()
    JournalLine.objects.create(entry=je, account=ledger.account_for(w.company, "cash"), debit=Decimal("1"))
    with pytest.raises(DatabaseError), transaction.atomic():
        JournalEntry.objects.filter(pk=je.pk).update(state="posted")


def test_T32_posted_entry_cannot_be_edited_or_deleted_even_by_owner(w):
    je = ledger.post_event(w.company, "test", 7, "x", [L("cash", debit="10"), L("bank", credit="10")])
    with pytest.raises(DatabaseError), transaction.atomic():
        JournalLine.objects.filter(entry=je).update(debit=Decimal("99"))
    with pytest.raises(DatabaseError), transaction.atomic():
        JournalEntry.objects.filter(pk=je.pk).delete()
    with pytest.raises(DatabaseError), transaction.atomic():
        JournalEntry.objects.filter(pk=je.pk).update(memo="changed")
    rev = ledger.reverse(w.u["finance_manager"], je, "wrong account")
    je.refresh_from_db()
    assert je.state == "reversed" and rev.reversal_of_id == je.pk
    assert ledger.balance(w.company, "cash") == 0
    with pytest.raises(BusinessError):
        ledger.reverse(w.u["finance_manager"], je, "again")


def test_manual_journal_maker_checker(w):
    je = ledger.create_manual(w.u["accountant"], w.company, timezone.localdate(), "accrual", [L("rent", debit="100"), L("accrued", credit="100")])
    with pytest.raises(PermissionDeniedError):
        ledger.approve_manual(w.u["accountant"], je)
    ledger.approve_manual(w.u["finance_manager"], je)
    with pytest.raises(BusinessError):  # finance manager approved; a creator may not post own entry
        ledger.post_manual(w.u["accountant"], je)
    ledger.post_manual(w.u["finance_manager"], je)
    je.refresh_from_db()
    assert je.state == "posted" and je.number.startswith("JE-")


def test_T33_closed_period_refuses_posting_until_approved_reopen(w):
    period = ledger.get_period(w.company, timezone.localdate())
    ledger.close_period(w.u["finance_manager"], period)
    with pytest.raises(BusinessError) as e:
        ledger.post_event(w.company, "test", 9, "x", [L("cash", debit="1"), L("bank", credit="1")])
    assert e.value.code == "period_closed"
    with pytest.raises(PermissionDeniedError):
        ledger.reopen_period(w.u["finance_manager"], period, "late invoice")
    ledger.reopen_period(w.u["owner"], period, "late supplier invoice", hours=1)
    assert ledger.post_event(w.company, "test", 9, "x", [L("cash", debit="1"), L("bank", credit="1")]).state == "posted"


def test_posting_is_idempotent_per_source_event(w):
    a = ledger.post_event(w.company, "order", 1, "captured", [L("cash", debit="1"), L("bank", credit="1")])
    b = ledger.post_event(w.company, "order", 1, "captured", [L("cash", debit="1"), L("bank", credit="1")])
    assert a.pk == b.pk and JournalEntry.objects.filter(source_type="order").count() == 1


def test_T34_trial_balance_and_inventory_reconcile(w):
    sku = make_sku(w, "TB1", cost="0.500")
    stock(w, sku, 100, "0.500")
    today = timezone.localdate()
    tb = reports.trial_balance(w.u["finance_manager"], w.company, today.replace(day=1), today)
    assert tb["balanced"] and tb["totals"]["period_debit"] == Decimal("50.000")
    rec = reports.inventory_valuation_vs_gl(w.u["finance_manager"], w.company)
    assert rec["reconciled"] and rec["subledger_value"] == Decimal("50.000")
    bs = reports.balance_sheet(w.u["finance_manager"], w.company, today)
    assert bs["balanced"]


# ---------- T35 ----------
def test_T35_acc05_management_pnl():
    r = reports.management_pnl("75000", "2250", "56250", "4500", "1950", "1050", "2700", "750", "3500")
    assert r["revenue"] == Decimal("77250") and r["gross_after_cogs"] == Decimal("21000")
    assert r["operating_profit"] == Decimal("6550") and r["operating_margin_pct"] == Decimal("8.48")
