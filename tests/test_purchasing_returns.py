"""T17, T18, T23–T25, T38, T40 + PO approval thresholds."""
import threading
from decimal import Decimal

import pytest
from django.db import connection

from apps.core.errors import BusinessError, PermissionDeniedError
from apps.inventory import services as inv
from apps.ledger.services import balance
from apps.purchasing import services as pur
from apps.purchasing.models import Receipt
from apps.returns import services as ret
from apps.sales.models import InvoiceLine
from tests.conftest import build_world, make_sku, stock
from tests.helpers import fulfil_and_deliver, order, pay_order


def _po(w, qty=100, cost="0.400", creator="purchasing_clerk"):
    sku = make_sku(w, f"PO{qty}{cost}", cost=cost)
    po = pur.create_po(w.u[creator], w.company, w.supplier, w.wh, [(sku, qty, cost)])
    pur.submit_po(w.u[creator], po)
    return sku, po


def test_T38_creator_cannot_approve_own_po(w):
    sku, po = _po(w, creator="purchasing_manager")
    with pytest.raises(BusinessError) as e:
        pur.approve_po(w.u["purchasing_manager"], po)
    assert e.value.code == "self_approval"
    with pytest.raises(PermissionDeniedError):
        pur.approve_po(w.u["purchasing_clerk"], po)


def test_po_amount_thresholds(w):
    _, small = _po(w, 100, "1.000")      # 100.000 -> purchasing manager may approve
    pur.approve_po(w.u["purchasing_manager"], small)
    _, mid = _po(w, 500, "1.000")        # 500.000 -> needs general manager
    with pytest.raises(BusinessError) as e:
        pur.approve_po(w.u["purchasing_manager"], mid)
    assert e.value.code == "approval_limit"
    pur.approve_po(w.u["general_manager"], mid)
    _, big = _po(w, 2000, "1.000")       # 2,000.000 -> owner
    with pytest.raises(BusinessError):
        pur.approve_po(w.u["general_manager"], big)
    pur.approve_po(w.u["owner"], big)


def test_T17_bill_100_vs_received_90_blocked(w):
    sku, po = _po(w)
    pur.approve_po(w.u["purchasing_manager"], po)
    line = po.lines.get()
    pur.receive(w.u["warehouse_manager"], po, "DN-1", [{"po_line": line, "qty_accepted": 90}])
    bill = pur.create_bill(w.u["accountant"], po, "SUP-INV-1", [(line, 100, "0.400")])
    assert bill.status == "variance"
    issue = bill.match_result["issues"][0]
    assert issue["type"] == "qty" and issue["difference"] == 10
    with pytest.raises(BusinessError) as e:
        pur.post_bill(w.u["finance_manager"], bill)
    assert e.value.code == "bill_not_matched"
    with pytest.raises(BusinessError):
        pur.create_bill(w.u["accountant"], po, "SUP-INV-1", [(line, 90, "0.400")])  # duplicate supplier invoice


def test_T18_partial_then_full_receipt_and_3way_match(w):
    sku, po = _po(w)
    pur.approve_po(w.u["purchasing_manager"], po)
    line = po.lines.get()
    g1 = pur.receive(w.u["warehouse_manager"], po, "DN-1", [{"po_line": line, "qty_accepted": 60}])
    g1b = pur.receive(w.u["warehouse_manager"], po, "DN-1", [{"po_line": line, "qty_accepted": 60}])  # re-sent GRN
    assert g1.pk == g1b.pk and Receipt.objects.count() == 1
    po.refresh_from_db()
    assert po.status == "partially_received" and inv.available(sku, w.wh) == 60
    pur.receive(w.u["warehouse_manager"], po, "DN-2", [{"po_line": line, "qty_accepted": 40}])
    po.refresh_from_db()
    assert po.status == "received" and inv.available(sku, w.wh) == 100
    assert balance(w.company, "grni") == Decimal("40.000") and balance(w.company, "inventory") == Decimal("40.000")
    with pytest.raises(BusinessError):
        pur.receive(w.u["warehouse_manager"], po, "DN-3", [{"po_line": line, "qty_accepted": 1}])  # over-receipt
    bill = pur.create_bill(w.u["accountant"], po, "SUP-INV-9", [(line, 100, "0.400")])
    assert bill.status == "matched"
    pur.post_bill(w.u["finance_manager"], bill)
    assert balance(w.company, "grni") == 0 and balance(w.company, "ap") == Decimal("40.000")


def test_T40_supplier_bank_change_needs_independent_approval(w):
    sku, po = _po(w)
    pur.approve_po(w.u["purchasing_manager"], po)
    line = po.lines.get()
    pur.receive(w.u["warehouse_manager"], po, "DN-1", [{"po_line": line, "qty_accepted": 100}])
    bill = pur.post_bill(w.u["finance_manager"], pur.create_bill(w.u["accountant"], po, "B-1", [(line, 100, "0.400")]))
    with pytest.raises(BusinessError) as e:
        pur.propose_payment(w.u["accountant"], bill, "40.000")
    assert e.value.code == "no_approved_bank"
    acc = pur.propose_bank_account(w.u["purchasing_manager"], w.supplier, "Bank A", "KW81CBKU0000000000001234560101", "Supplier One")
    with pytest.raises(PermissionDeniedError):
        pur.approve_bank_account(w.u["purchasing_manager"], acc)
    pur.approve_bank_account(w.u["finance_manager"], acc)
    p = pur.propose_payment(w.u["accountant"], bill, "40.000")
    # attacker changes the bank account after the payment was proposed
    new = pur.propose_bank_account(w.u["purchasing_manager"], w.supplier, "Bank B", "KW00XXXX0000000000009999999999", "Other")
    assert p.bank_account.status == "approved"
    pur.approve_bank_account(w.u["owner"], new)  # independent approval supersedes old account
    with pytest.raises(BusinessError) as e:
        pur.approve_payment(w.u["finance_manager"], p)
    assert e.value.code == "bank_account_not_approved"
    p2 = pur.propose_payment(w.u["accountant"], bill, "40.000")
    with pytest.raises(BusinessError):
        pur.approve_payment(w.u["accountant"], p2)  # maker cannot approve
    pur.approve_payment(w.u["finance_manager"], p2)
    p3 = pur.propose_payment(w.u["accountant"], bill, "1.000")
    with pytest.raises(BusinessError) as e:
        pur.approve_payment(w.u["finance_manager"], p3)
    assert e.value.code == "overpayment"  # prevents paying a bill twice
    pur.confirm_payment(w.u["finance_manager"], p2, "BANK-REF-1")
    assert balance(w.company, "ap") == 0 and balance(w.company, "bank") == Decimal("-40.000")


# ---------- returns ----------

def _delivered_discounted(w):
    from apps.pricing.models import Coupon
    from django.utils import timezone
    import datetime
    sku = make_sku(w, "RET", unit_price="2.000", pack=0, carton=0, cost="1.000")
    stock(w, sku, 50, "1.000")
    Coupon.objects.create(company=w.company, code="TEN", kind="percent", value=Decimal("10"),
                          valid_from=timezone.now() - datetime.timedelta(hours=1))
    o = order(w, [(sku.units["unit"].pk, 10)], coupons=["TEN"])
    pay_order(o)
    fulfil_and_deliver(w, o)
    return sku, o, o.invoices.get()


def test_T23_partial_return_uses_original_net_price(w):
    sku, o, invoice = _delivered_discounted(w)
    il = invoice.lines.get()
    assert il.net_amount == Decimal("18.000")  # 20.000 - 10% coupon
    from apps.pricing import services as pricing
    pricing.set_price(w.u["sales_manager"], w.general, sku.units["unit"], "5.000")  # today's price is irrelevant
    rr = ret.request_return(w.u["customer_support"], invoice, [(il, 3)], "damaged box")
    ret.decide(w.u["customer_support"], rr, True)
    cn = ret.inspect(w.u["warehouse_manager"], rr, {rr.lines.get().pk: "sellable"})
    assert cn.net_amount == Decimal("5.400") and cn.total == Decimal("5.400")
    assert inv.available(sku, w.wh) == 43
    assert balance(w.company, "sales_returns") == Decimal("-5.400")  # contra-revenue reduces income and balance(w.company, "cogs") == Decimal("7.000")
    from apps.payments.models import Refund
    r = Refund.objects.get(order=o)
    assert r.kind == "return" and r.amount == Decimal("5.400")
    from apps.payments import services as pay
    pay.approve_refund(w.u["finance_manager"], r)
    assert balance(w.company, "refund_liability") == 0


def test_T24_damaged_return_not_restocked(w):
    sku, o, invoice = _delivered_discounted(w)
    il = invoice.lines.get()
    rr = ret.request_return(w.u["customer_support"], invoice, [(il, 2)], "broken")
    ret.decide(w.u["customer_support"], rr, True)
    ret.inspect(w.u["warehouse_manager"], rr, {rr.lines.get().pk: "damaged"})
    assert inv.available(sku, w.wh) == 40  # not added to sellable stock
    assert balance(w.company, "inventory_loss") == Decimal("2.000")
    assert balance(w.company, "cogs") == Decimal("8.000")
    from apps.ledger.models import JournalEntry
    assert JournalEntry.objects.filter(source_type="credit_note", event_type="stock").count() == 1


def test_T25_over_return_refused_including_concurrent(w):
    sku, o, invoice = _delivered_discounted(w)
    il = invoice.lines.get()
    with pytest.raises(BusinessError):
        ret.request_return(w.u["customer_support"], invoice, [(il, 11)], "too many")
    ret.request_return(w.u["customer_support"], invoice, [(il, 6)], "first")
    with pytest.raises(BusinessError) as e:
        ret.request_return(w.u["customer_support"], invoice, [(il, 5)], "second")
    assert e.value.code == "return_exceeds_sold"


@pytest.mark.django_db(transaction=True)
def test_T25_concurrent_returns():
    w = build_world()
    sku, o, invoice = _delivered_discounted(w)
    il = invoice.lines.get()
    results, barrier = [], threading.Barrier(2)

    def req():
        try:
            barrier.wait()
            ret.request_return(w.u["customer_support"], invoice, [(il, 7)], "race")
            results.append("ok")
        except BusinessError as e:
            results.append(e.code)
        finally:
            connection.close()
    ts = [threading.Thread(target=req) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == ["ok", "return_exceeds_sold"]
    assert InvoiceLine.objects.get(pk=il.pk).pending_return_qty_base == 7
