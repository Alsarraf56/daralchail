"""T04–T10, T14–T16, T46, T47, T49, T50: checkout, payment verification, idempotency, revenue recognition."""
import datetime
import threading
import uuid
from decimal import Decimal

import pytest
from django.db import connection
from django.utils import timezone

from apps.core.errors import BusinessError
from apps.inventory import services as inv
from apps.ledger import services as ledger
from apps.ledger.models import JournalEntry
from apps.payments import services as pay
from apps.payments.models import GatewayEvent, PaymentAttempt, Refund, SandboxTransaction
from apps.payments.providers import SandboxProvider
from apps.pricing import services as pricing
from apps.sales import services as sales
from tests.conftest import build_world, make_sku, stock
from tests.helpers import fulfil_and_deliver, order, pay_order


def _sku25(w, code="S25", cost="0.750"):
    sku = make_sku(w, code, unit_price="1.000", pack=0, carton=0, cost=cost)
    stock(w, sku, 100, cost)
    return sku


def test_T14_prepayment_is_liability_not_revenue(w):
    sku = _sku25(w)
    o = order(w, [(sku.units["unit"].pk, 25)])
    assert (o.subtotal, o.shipping_fee, o.total) == (Decimal("25.000"), Decimal("0.750"), Decimal("25.750"))
    attempt, _, _ = pay_order(o)
    o.refresh_from_db()
    assert attempt.status == "captured" and o.payment_status == "captured" and o.status == "confirmed"
    assert ledger.balance(w.company, "clearing.sandbox") == Decimal("25.750")
    assert ledger.balance(w.company, "customer_advances") == Decimal("25.750")
    assert ledger.balance(w.company, "sales.web") == 0 and ledger.balance(w.company, "delivery_revenue") == 0


def test_T15_delivery_recognises_revenue_and_cogs(w):
    sku = _sku25(w)
    o = order(w, [(sku.units["unit"].pk, 25)])
    pay_order(o)
    fulfil_and_deliver(w, o)
    assert o.status == "completed" and o.fulfillment_status == "delivered"
    assert ledger.balance(w.company, "sales.web") == Decimal("25.000")
    assert ledger.balance(w.company, "delivery_revenue") == Decimal("0.750")
    assert ledger.balance(w.company, "cogs") == Decimal("18.750")
    assert ledger.balance(w.company, "customer_advances") == 0
    for je in JournalEntry.objects.filter(company=w.company):
        assert sum(l.debit for l in je.lines.all()) == sum(l.credit for l in je.lines.all())
    inv_ = o.invoices.get()
    assert inv_.total == Decimal("25.750") and inv_.number.startswith("INV-") and o.number.startswith("DAC-")


def test_T16_gateway_settlement_clears_transaction(w):
    sku = _sku25(w)
    o = order(w, [(sku.units["unit"].pk, 25)])
    attempt, _, _ = pay_order(o)
    csv_bytes = f"kind,provider_ref,gross,fee,net\npayment,{attempt.provider_ref},25.750,0.650,25.100\n".encode()
    st = pay.import_settlement(w.u["finance_manager"], w.company, "sandbox", "PAYOUT-1", timezone.localdate(), csv_bytes)
    assert st.status == "reconciled" and st.net == Decimal("25.100")
    assert ledger.balance(w.company, "bank") == Decimal("25.100")
    assert ledger.balance(w.company, "gateway_fees") == Decimal("0.650")
    assert ledger.balance(w.company, "clearing.sandbox", match_key=f"sandbox:{attempt.provider_ref}") == 0
    with pytest.raises(BusinessError):
        pay.import_settlement(w.u["finance_manager"], w.company, "sandbox", "PAYOUT-1", timezone.localdate(), csv_bytes)


def test_T05_duplicate_and_reordered_webhooks(w):
    sku = _sku25(w)
    o = order(w, [(sku.units["unit"].pk, 25)])
    attempt, body, headers = pay_order(o)
    status, res = pay.handle_webhook("sandbox", body, headers)  # same event again
    assert res["code"] == "duplicate_ignored"
    prov = SandboxProvider()
    late_body, late_headers = prov.build_webhook(attempt.provider_ref, "payment.pending")  # older event arrives late
    pay.handle_webhook("sandbox", late_body, late_headers)
    o.refresh_from_db()
    attempt.refresh_from_db()
    assert attempt.status == "captured" and o.payment_status == "captured" and o.amount_paid == Decimal("25.750")
    assert JournalEntry.objects.filter(source_type="payment_attempt").count() == 1
    assert PaymentAttempt.objects.filter(order=o).count() == 1


def test_T06_customer_never_returns_reconciliation_job(w):
    sku = _sku25(w)
    o = order(w, [(sku.units["unit"].pk, 25)])
    attempt, _, _ = pay_order(o, deliver_webhook=False)  # paid at provider; no webhook, no redirect
    o.refresh_from_db()
    assert o.payment_status == "pending"
    PaymentAttempt.objects.filter(pk=attempt.pk).update(created_at=timezone.now() - datetime.timedelta(minutes=10))
    assert pay.reconcile_pending() == 1
    o.refresh_from_db()
    assert o.payment_status == "captured" and o.status == "confirmed"


def test_T07_amount_mismatch_not_accepted(w):
    sku = _sku25(w)
    o = order(w, [(sku.units["unit"].pk, 25)])
    attempt = pay.start_payment(o)
    SandboxTransaction.objects.filter(provider_ref=attempt.provider_ref).update(amount=Decimal("1.000"), status="captured")
    body, headers = SandboxProvider().build_webhook(attempt.provider_ref, "payment.captured")
    pay.handle_webhook("sandbox", body, headers)
    attempt.refresh_from_db()
    o.refresh_from_db()
    assert attempt.status == "mismatch" and o.payment_status != "captured" and o.needs_resolution
    assert ledger.balance(w.company, "clearing.sandbox") == 0


def test_T08_bad_signature_rejected_and_logged(w):
    from apps.core.models import AuditEvent
    sku = _sku25(w)
    o = order(w, [(sku.units["unit"].pk, 25)])
    attempt = pay.start_payment(o)
    body, headers = SandboxProvider().simulate_customer_payment(attempt.provider_ref)
    headers["X-Sandbox-Signature"] = "0" * 64
    status, res = pay.handle_webhook("sandbox", body, headers)
    assert status == 400 and res["code"] == "invalid_signature"
    assert not GatewayEvent.objects.exists()
    assert AuditEvent.objects.filter(action="payments.webhook.bad_signature", outcome="denied").exists()
    stale = dict(headers, **{"X-Sandbox-Timestamp": str(int(timezone.now().timestamp()) - 3600)})
    stale["X-Sandbox-Signature"] = SandboxProvider().sign(body, int(stale["X-Sandbox-Timestamp"]))
    assert pay.handle_webhook("sandbox", body, stale)[0] == 400  # replay outside tolerance


def test_T09_refund_timeout_then_retry_no_double_refund(w):
    sku = _sku25(w)
    o = order(w, [(sku.units["unit"].pk, 25)])
    pay_order(o)
    SandboxProvider.fail_next_refund_with_timeout = True
    sales.cancel_order(w.u["sales_manager"], o, "customer request")
    r = Refund.objects.get(order=o)
    assert r.status == "requested"
    with pytest.raises(BusinessError):
        pay.approve_refund(w.u["customer_support"], r)  # no permission
    pay.approve_refund(w.u["finance_manager"], r)
    r.refresh_from_db()
    assert r.status == "pending"  # timeout: NOT treated as success
    o.refresh_from_db()
    assert o.amount_refunded == 0
    pay.retry_pending_refunds()
    pay.retry_pending_refunds()
    r.refresh_from_db()
    o.refresh_from_db()
    tx = SandboxTransaction.objects.get(provider_ref=r.attempt.provider_ref)
    assert r.status == "succeeded" and tx.refunded == Decimal("25.750") and o.amount_refunded == Decimal("25.750")
    assert o.payment_status == "refunded" and ledger.balance(w.company, "customer_advances") == 0


def test_T10_price_change_after_confirmation(w):
    sku = _sku25(w)
    o = order(w, [(sku.units["unit"].pk, 25)])
    pay_order(o)
    pricing.set_price(w.u["sales_manager"], w.general, sku.units["unit"], "1.200")
    o.refresh_from_db()
    assert o.lines.get().list_price == Decimal("1.000") and o.total == Decimal("25.750")
    o2 = order(w, [(sku.units["unit"].pk, 25)])
    assert o2.lines.get().list_price == Decimal("1.200") and o2.subtotal == Decimal("30.000")


def test_T04_late_payment_after_reservation_expired_and_sold_out(w):
    sku = make_sku(w, "LATE4", unit_price="8.000", pack=0, carton=0)
    stock(w, sku, 1)
    o1 = order(w, [(sku.units["unit"].pk, 1)])
    attempt = pay.start_payment(o1)
    from apps.inventory.models import Reservation
    for r in Reservation.objects.filter(order_line__order=o1):
        inv.release(r, "ttl", status="expired")
    o2 = order(w, [(sku.units["unit"].pk, 1)])  # someone else takes the last piece
    pay_order(o2)
    body, headers = SandboxProvider().simulate_customer_payment(attempt.provider_ref)
    pay.handle_webhook("sandbox", body, headers)
    o1.refresh_from_db()
    assert o1.payment_status == "captured" and o1.needs_resolution and o1.status == "pending"
    assert inv.available(sku, w.wh) == 0
    from apps.inventory.models import StockLevel
    assert StockLevel.objects.get(sku=sku, warehouse=w.wh).reserved == 1  # only o2 holds stock: no oversell
    with pytest.raises(BusinessError):
        sales.start_picking(w.u["warehouse_manager"], o1)


def test_T46_forged_price_and_hidden_sku(w):
    sku = _sku25(w)
    hidden = make_sku(w, "HID", unit_price="1.000", pack=0, carton=0, status="hidden")
    stock(w, hidden, 10)
    q = sales.build_quote(w.company, [(sku.units["unit"].pk, 25)], zone=w.zone)
    assert q["total"] == Decimal("25.750")  # server price, the API ignores any client price field
    with pytest.raises(BusinessError) as e:
        order(w, [(hidden.units["unit"].pk, 10)])
    assert e.value.code == "item_not_sellable"
    with pytest.raises(BusinessError):
        order(w, [(sku.units["unit"].pk, 0)])


def test_order_idempotency(w):
    sku = _sku25(w)
    k = uuid.uuid4().hex
    a = order(w, [(sku.units["unit"].pk, 10)], key=k)
    b = order(w, [(sku.units["unit"].pk, 10)], key=k)
    assert a.pk == b.pk and inv.available(sku, w.wh) == 90


def test_T47_failure_inside_payment_processing_is_recoverable(w, monkeypatch):
    sku = _sku25(w)
    o = order(w, [(sku.units["unit"].pk, 25)])
    attempt = pay.start_payment(o)
    body, headers = SandboxProvider().simulate_customer_payment(attempt.provider_ref)
    real = sales.on_payment_captured

    def boom(*a, **k):
        raise RuntimeError("ledger/ERP unavailable")
    monkeypatch.setattr(sales, "on_payment_captured", boom)
    status, _ = pay.handle_webhook("sandbox", body, headers)
    assert status == 500
    attempt.refresh_from_db()
    o.refresh_from_db()
    assert attempt.status == "pending" and o.payment_status == "pending"  # whole transaction rolled back
    assert not JournalEntry.objects.filter(source_type="payment_attempt").exists()
    assert GatewayEvent.objects.get().status == "failed"
    monkeypatch.setattr(sales, "on_payment_captured", real)
    pay.retry_failed_events()
    pay.retry_failed_events()
    o.refresh_from_db()
    assert o.payment_status == "captured" and JournalEntry.objects.filter(source_type="payment_attempt").count() == 1


def test_T49_free_shipping_not_eligible_by_weight_or_zone(w):
    light = make_sku(w, "LIGHT", unit_price="1.000", pack=0, carton=0, weight="0.1")
    heavy = make_sku(w, "HEAVY", unit_price="1.000", pack=0, carton=0, weight="1.0")
    stock(w, light, 100)
    stock(w, heavy, 100)
    assert sales.build_quote(w.company, [(light.units["unit"].pk, 35)], zone=w.zone)["shipping_fee"] == Decimal("0.000")
    q = sales.build_quote(w.company, [(heavy.units["unit"].pk, 35)], zone=w.zone)  # 35 kg > 25 kg limit
    assert q["shipping_fee"] == Decimal("0.750") and q["shipping_rule"] == "free_not_eligible_weight_or_zone"
    q = sales.build_quote(w.company, [(light.units["unit"].pk, 35)], zone=w.remote)
    assert q["shipping_fee"] == Decimal("1.250")  # remote zone: not free + 0.500 surcharge
    assert sales.build_quote(w.company, [(light.units["unit"].pk, 10)], zone=w.zone)["shipping_fee"] == Decimal("1.000")
    with pytest.raises(BusinessError) as e:
        sales.build_quote(w.company, [(light.units["unit"].pk, 6)], zone=w.zone)
    assert e.value.code == "below_min_order"


def test_T50_order_split_across_two_warehouses(w):
    sku = make_sku(w, "SPLIT", unit_price="1.000", pack=0, carton=0, cost="0.500")
    stock(w, sku, 6, "0.500", wh=w.wh)
    stock(w, sku, 10, "0.500", wh=w.wh2)
    o = order(w, [(sku.units["unit"].pk, 12)])
    pay_order(o)
    ships = fulfil_and_deliver(w, o)
    assert len(ships) == 2 and sorted(s.lines.get().qty_base for s in ships) == [6, 6]
    assert inv.available(sku, w.wh) == 0 and inv.available(sku, w.wh2) == 4
    assert o.invoices.count() == 2 and sum(i.total for i in o.invoices.all()) == o.total
    assert ledger.balance(w.company, "cogs") == Decimal("6.000") and o.status == "completed"


@pytest.mark.django_db(transaction=True)
def test_T13_last_coupon_use_concurrently():
    from apps.pricing.models import Coupon
    w = build_world()
    sku = _sku25(w, "CPN13")
    Coupon.objects.create(company=w.company, code="LAST", kind="amount", value=Decimal("1"), max_uses=1,
                          valid_from=timezone.now() - datetime.timedelta(hours=1))
    results, barrier = [], threading.Barrier(2)

    def buy():
        try:
            barrier.wait()
            order(w, [(sku.units["unit"].pk, 10)], coupons=["LAST"])
            results.append("ok")
        except BusinessError as e:
            results.append(e.code)
        finally:
            connection.close()
    ts = [threading.Thread(target=buy) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == ["coupon_exhausted", "ok"]
    c = Coupon.objects.get(code="LAST")
    assert c.reserved_count == 1 and c.uses_count == 0
