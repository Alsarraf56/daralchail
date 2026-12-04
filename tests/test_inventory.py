"""T01–T03, T19–T22: reservations, UOM arithmetic, transfers, counts, FEFO, recall."""
import datetime
import threading
from decimal import Decimal

import pytest
from django.db import connection
from django.utils import timezone

from apps.core.errors import BusinessError
from apps.inventory import services as inv
from apps.inventory.models import Lot, Reservation, StockLevel, StockMove, StockQuant, Valuation
from apps.ledger.services import balance
from apps.sales import services as sales
from tests.conftest import build_world, make_sku, stock
from tests.helpers import fulfil_and_deliver, order, pay_order


@pytest.mark.django_db(transaction=True)
def test_T01_two_buyers_last_piece_concurrently():
    w = build_world()
    sku = make_sku(w, "LAST1", unit_price="8.000", pack=0, carton=0, cost="2.000")
    stock(w, sku, 1, "2.000")
    results, barrier = [], threading.Barrier(2)

    def buy():
        try:
            barrier.wait()
            o = order(w, [(sku.units["unit"].pk, 1)])
            results.append(("ok", o.pk))
        except BusinessError as e:
            results.append(("err", e.code))
        finally:
            connection.close()

    threads = [threading.Thread(target=buy) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(r[0] for r in results) == ["err", "ok"]
    assert [r[1] for r in results if r[0] == "err"] == ["out_of_stock"]
    lvl = StockLevel.objects.get(sku=sku, warehouse=w.wh)
    assert lvl.reserved == 1 and inv.available(sku, w.wh) == 0
    assert not StockQuant.objects.filter(qty__lt=0).exists()


def test_T02_uom_arithmetic_240(w):
    sku = make_sku(w, "UOM240", unit_price="0.700", pack=3, carton=12, cost="0.400")
    stock(w, sku, 240, "0.400")
    o = order(w, [(sku.units["carton"].pk, 2), (sku.units["pack"].pk, 3), (sku.units["unit"].pk, 5)])
    assert sum(l.qty_base for l in o.lines.all()) == 38
    assert inv.available(sku, w.wh) == 202
    pay_order(o)
    fulfil_and_deliver(w, o)
    q = StockQuant.objects.get(sku=sku, location__warehouse=w.wh, location__kind="sellable")
    assert q.qty == 202
    assert sum(m.qty for m in StockMove.objects.filter(sku=sku).exclude(location__code="OUTBOUND")) == 202
    v = Valuation.objects.get(sku=sku)
    assert v.qty == 202 and v.value == Decimal("80.800")  # 202 * 0.400, same ledger as the moves


def test_T03_unpaid_order_expiry_releases_once(w):
    sku = make_sku(w, "EXP3", unit_price="8.000", pack=0, carton=0)
    stock(w, sku, 5)
    o = order(w, [(sku.units["unit"].pk, 2)])
    assert inv.available(sku, w.wh) == 3
    later = timezone.now() + datetime.timedelta(hours=2)
    assert sales.expire_unpaid_orders(later) == 1
    assert sales.expire_unpaid_orders(later) == 0  # second run: nothing to release
    o.refresh_from_db()
    assert o.status == "cancelled" and inv.available(sku, w.wh) == 5
    r = Reservation.objects.get(order_line__order=o)
    assert r.status == "released" and not inv.release(r, "again")
    sales.cancel_order(w.u["sales_manager"], o, "again")  # idempotent
    assert StockLevel.objects.get(sku=sku, warehouse=w.wh).reserved == 0


def test_T19_transfer_A_to_B(w):
    sku = make_sku(w, "TRF19", cost="0.500")
    stock(w, sku, 100, "0.500")
    t = inv.create_transfer(w.u["warehouse_manager"], w.company, w.wh, w.wh2, [(sku, 40)])
    inv.dispatch_transfer(w.u["warehouse_manager"], t)
    assert inv.available(sku, w.wh) == 60 and inv.available(sku, w.wh2) == 0
    assert balance(w.company, "inventory_transit") == Decimal("20.000")
    inv.receive_transfer(w.u["warehouse_manager"], t)
    inv.receive_transfer(w.u["warehouse_manager"], t)  # duplicate receive is a no-op
    assert inv.available(sku, w.wh2) == 40 and inv.available(sku, w.wh) == 60
    assert balance(w.company, "inventory_transit") == 0 and balance(w.company, "inventory") == Decimal("50.000")
    assert Valuation.objects.get(sku=sku).qty == 100


def test_T20_cycle_count_variance_needs_approval(w):
    sku = make_sku(w, "CNT20", cost="0.500")
    stock(w, sku, 100, "0.500")
    c = inv.open_count(w.u["warehouse_manager"], w.company, w.wh, [sku])
    line = c.lines.get()
    inv.submit_count(w.u["warehouse_manager"], c, {line.pk: 95})
    with pytest.raises(BusinessError):  # counter cannot approve own count (and lacks permission)
        inv.approve_count(w.u["warehouse_manager"], c)
    assert inv.available(sku, w.wh) == 100
    inv.approve_count(w.u["finance_manager"], c)
    assert inv.available(sku, w.wh) == 95
    assert balance(w.company, "inventory_loss") == Decimal("2.500") and balance(w.company, "inventory") == Decimal("47.500")


def test_T21_fefo_skips_expired(w):
    sku = make_sku(w, "FEFO21", track_expiry=True, cost="0.500")
    today = timezone.localdate()
    stock(w, sku, 10, lot="LATE", expiry=today + datetime.timedelta(days=200))
    stock(w, sku, 10, lot="SOON", expiry=today + datetime.timedelta(days=20))
    stock(w, sku, 10, lot="OLD", expiry=today + datetime.timedelta(days=2))
    Lot.objects.filter(code="OLD").update(expiry_date=today - datetime.timedelta(days=1))  # now expired
    assert inv.available(sku, w.wh) == 20  # expired lot is never sellable
    plan = inv.fefo_allocate(sku, w.wh, 12)
    assert [(lot.code, qty) for _, lot, qty in plan] == [("SOON", 10), ("LATE", 2)]
    with pytest.raises(inv.OutOfStock):
        inv.fefo_allocate(sku, w.wh, 21)


def test_T22_lot_recall_trace(w):
    sku = make_sku(w, "RCL22", unit_price="8.000", track_expiry=True, cost="1.000")
    exp = timezone.localdate() + datetime.timedelta(days=90)
    stock(w, sku, 10, "1.000", lot="RC-1", expiry=exp)
    o = order(w, [(sku.units["unit"].pk, 3)])
    pay_order(o)
    fulfil_and_deliver(w, o)
    lot = Lot.objects.get(code="RC-1")
    trace = inv.recall_trace(w.u["finance_manager"], lot)
    assert trace["orders"] == [{"order": o.number, "customer_id": o.customer_id, "phone": o.contact_phone, "qty": 3}]
    assert trace["on_hand"] == 7
