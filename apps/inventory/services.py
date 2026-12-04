"""Inventory domain services (INV-01..04). All stock changes go through _move()."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.core.errors import BusinessError, ConflictError
from apps.core.money import D, q
from apps.core.services import audit, get_setting, next_number
from apps.iam.authz import require, require_not_self
from apps.ledger.services import Line, post_event

from .models import (CycleCount, CycleCountLine, Location, Lot, Reservation, StockAdjustment, StockAdjustmentLine,
                     StockLevel, StockMove, StockQuant, Transfer, TransferLine, Valuation, Warehouse)


class OutOfStock(BusinessError):
    status = 409

    def __init__(self, sku_code, requested, available):
        super().__init__("out_of_stock", f"Insufficient stock for {sku_code}: requested {requested}, available {available}",
                         f"الكمية غير متوفرة للصنف {sku_code}: المطلوب {requested} والمتاح {available}")
        self.available = available


def default_location(warehouse, kind="sellable"):
    if kind == "transit":
        return named_location(warehouse, "TRANSIT-IN", "transit")
    loc = Location.objects.filter(warehouse=warehouse, kind=kind).order_by("-is_default", "id").first()
    if loc is None:
        loc = Location.objects.create(warehouse=warehouse, code=kind.upper(), kind=kind, is_default=True)
    return loc


def named_location(warehouse, code, kind):
    loc, _ = Location.objects.get_or_create(warehouse=warehouse, code=code, defaults={"kind": kind})
    return loc


def outbound_location(warehouse):
    """Staging location for dispatched-but-undelivered goods (still owned, not sellable)."""
    return named_location(warehouse, "OUTBOUND", "transit")


def _level(sku, warehouse, lock=True):
    try:
        with transaction.atomic():
            StockLevel.objects.get_or_create(sku=sku, warehouse=warehouse)
    except IntegrityError:
        pass
    qs = StockLevel.objects.select_for_update() if lock else StockLevel.objects
    return qs.get(sku=sku, warehouse=warehouse)


def _valuation(company, sku):
    try:
        with transaction.atomic():
            Valuation.objects.get_or_create(company=company, sku=sku)
    except IntegrityError:
        pass
    return Valuation.objects.select_for_update().get(company=company, sku=sku)


def avg_cost(company, sku):
    v = Valuation.objects.filter(company=company, sku=sku).first()
    if not v or v.qty == 0:
        return Decimal(0)
    return v.value / v.qty


def _move(company, sku, location, qty, move_type, ref_type, ref_id, lot=None, unit_cost=None, actor=None,
          idem_key=None, reason="", valuation=True):
    """Apply one signed stock move. Returns the StockMove (existing one if idem_key was already applied).

    valuation=True  -> the move changes owned inventory (receipt/issue) and updates weighted average.
    valuation=False -> internal relocation; value is carried at the given unit_cost.
    """
    if qty == 0:
        raise BusinessError("zero_qty", "Quantity must not be zero", "الكمية يجب ألا تكون صفراً")
    if idem_key:
        existing = StockMove.objects.filter(idem_key=idem_key).first()
        if existing:
            return existing
    with transaction.atomic():
        if valuation:
            val = _valuation(company, sku)
            if qty > 0:
                unit_cost = D(unit_cost if unit_cost is not None else (val.value / val.qty if val.qty else 0))
                value = q(unit_cost * qty)
                val.qty += qty
                val.value += value
            else:
                if val.qty < -qty:
                    raise OutOfStock(sku.code, -qty, val.qty)
                unit_cost = val.value / val.qty if val.qty else Decimal(0)
                value = -q(unit_cost * -qty) if val.qty != -qty else -val.value  # last unit takes rounding residue
                val.qty += qty
                val.value += value
            val.save()
        else:
            unit_cost = D(unit_cost or 0)
            value = q(unit_cost * qty)
        quant, _ = StockQuant.objects.select_for_update().get_or_create(sku=sku, location=location, lot=lot)
        if quant.qty + qty < 0:
            raise OutOfStock(sku.code, -qty, quant.qty)
        quant.qty += qty
        quant.save(update_fields=["qty"])
        if location.kind == "sellable":
            level = _level(sku, location.warehouse)
            level.on_hand_sellable += qty
            level.save(update_fields=["on_hand_sellable"])
        move = StockMove.objects.create(company=company, sku=sku, location=location, lot=lot, qty=qty,
                                        unit_cost=unit_cost, value=value, move_type=move_type, ref_type=ref_type,
                                        ref_id=str(ref_id), idem_key=idem_key, created_by=actor, reason=reason)
    return move


def get_or_create_lot(company, sku, code, expiry=None, supplier=None, manufacture=None):
    if not code:
        if sku.track_lot or sku.track_expiry:
            raise BusinessError("lot_required", f"Lot/expiry required for {sku.code}", f"رقم الدفعة/الصلاحية مطلوب للصنف {sku.code}")
        return None
    lot, created = Lot.objects.get_or_create(sku=sku, code=code, defaults={
        "company": company, "expiry_date": expiry, "supplier": supplier, "manufacture_date": manufacture})
    if not created and expiry and lot.expiry_date and lot.expiry_date != expiry:
        raise BusinessError("lot_expiry_mismatch", f"Lot {code} already exists with another expiry", "الدفعة موجودة بتاريخ صلاحية مختلف")
    if sku.track_expiry and lot.expiry_date is None:
        raise BusinessError("expiry_required", f"Expiry required for {sku.code}", f"تاريخ الصلاحية مطلوب للصنف {sku.code}")
    return lot


# ---------------- availability & reservations ----------------

def expired_sellable_qty(sku, warehouse, today=None):
    today = today or timezone.localdate()
    return StockQuant.objects.filter(sku=sku, location__warehouse=warehouse, location__kind="sellable",
                                     lot__isnull=False).filter(Q(lot__expiry_date__lt=today) | Q(lot__blocked=True)) \
        .aggregate(s=Sum("qty"))["s"] or 0


def available(sku, warehouse, level=None):
    level = level or StockLevel.objects.filter(sku=sku, warehouse=warehouse).first()
    if level is None:
        return 0
    avail = level.on_hand_sellable - level.reserved - expired_sellable_qty(sku, warehouse)
    if get_setting("inventory.safety_stock_reduces_available"):
        avail -= sku.safety_stock
    return max(avail, 0)


def available_all(sku):
    return sum(available(sku, wh) for wh in Warehouse.objects.filter(company=sku.company, active=True))


def reserve(company, sku, warehouse, qty, order_line=None, ttl_minutes=None):
    """Atomic reservation (INV-02, T01): row lock on StockLevel then conditional check."""
    if qty <= 0:
        raise BusinessError("bad_qty", "Quantity must be positive", "الكمية يجب أن تكون موجبة")
    ttl = ttl_minutes if ttl_minutes is not None else get_setting("inventory.reservation_ttl_minutes")
    with transaction.atomic():
        level = _level(sku, warehouse, lock=True)
        avail = available(sku, warehouse, level)
        if avail < qty:
            raise OutOfStock(sku.code, qty, avail)
        level.reserved += qty
        level.save(update_fields=["reserved"])
        return Reservation.objects.create(company=company, sku=sku, warehouse=warehouse, qty=qty, order_line=order_line,
                                          expires_at=timezone.now() + timezone.timedelta(minutes=int(ttl)) if ttl else None)


def release(reservation, reason, status="released"):
    """Idempotent: releases at most once (T03)."""
    with transaction.atomic():
        r = Reservation.objects.select_for_update().get(pk=reservation.pk)
        if r.status != "active":
            return False
        level = _level(r.sku, r.warehouse, lock=True)
        level.reserved -= r.qty
        level.save(update_fields=["reserved"])
        r.status = status
        r.released_reason = reason
        r.closed_at = timezone.now()
        r.save()
    return True


def expire_reservations(now=None):
    now = now or timezone.now()
    count = 0
    for r in Reservation.objects.filter(status="active", expires_at__lt=now).only("id"):
        if release(r, "ttl_expired", status="expired"):
            count += 1
    return count


def extend_reservation(reservation, minutes=None):
    Reservation.objects.filter(pk=reservation.pk, status="active").update(expires_at=None if minutes is None else
                                                                          timezone.now() + timezone.timedelta(minutes=minutes))


def fefo_allocate(sku, warehouse, qty, today=None):
    """Pick plan by First-Expiry-First-Out over sellable, unexpired, unblocked quants (INV-03, T21).

    FEFO is a picking rule only; valuation is weighted average.
    """
    today = today or timezone.localdate()
    quants = (StockQuant.objects.select_for_update(of=("self",)).filter(sku=sku, location__warehouse=warehouse, location__kind="sellable", qty__gt=0)
              .filter(Q(lot__isnull=True) | (Q(lot__blocked=False) & (Q(lot__expiry_date__isnull=True) | Q(lot__expiry_date__gte=today))))
              .select_related("lot", "location").order_by("lot__expiry_date", "lot__id", "id"))
    plan, remaining = [], qty
    for quant in quants:
        take = min(quant.qty, remaining)
        plan.append((quant.location, quant.lot, take))
        remaining -= take
        if remaining == 0:
            break
    if remaining:
        raise OutOfStock(sku.code, qty, qty - remaining)
    return plan


def consume_reservation_to_outbound(company, reservation, ref_type, ref_id, actor=None):
    """Dispatch reserved goods: FEFO pick from sellable to OUTBOUND staging (no valuation change).

    Returns allocations [{location_id, lot_id, qty, unit_cost}]. Idempotent per reservation.
    """
    with transaction.atomic():
        r = Reservation.objects.select_for_update().get(pk=reservation.pk)
        if r.status == "consumed":
            return None
        if r.status != "active":
            raise ConflictError("reservation_inactive", "Reservation is no longer active", "الحجز لم يعد فعالاً")
        level = _level(r.sku, r.warehouse, lock=True)
        level.reserved -= r.qty
        level.save(update_fields=["reserved"])
        outbound = outbound_location(r.warehouse)
        allocations = []
        for i, (loc, lot, take) in enumerate(fefo_allocate(r.sku, r.warehouse, r.qty)):
            cost = avg_cost(company, r.sku)
            _move(company, r.sku, loc, -take, "pick", ref_type, ref_id, lot=lot, unit_cost=cost, actor=actor,
                  idem_key=f"pick:{ref_type}:{ref_id}:res{r.pk}:{i}:out", valuation=False)
            _move(company, r.sku, outbound, take, "pick", ref_type, ref_id, lot=lot, unit_cost=cost, actor=actor,
                  idem_key=f"pick:{ref_type}:{ref_id}:res{r.pk}:{i}:in", valuation=False)
            allocations.append({"lot_id": lot.pk if lot else None, "qty": take})
        r.status = "consumed"
        r.closed_at = timezone.now()
        r.save()
    return allocations


def issue_from_outbound(company, warehouse, sku, allocations, ref_type, ref_id, actor=None, key=""):
    """Delivery: goods leave ownership. Weighted-average cost is recognised. Returns cost value."""
    outbound = outbound_location(warehouse)
    cost = Decimal(0)
    for i, a in enumerate(allocations):
        lot = Lot.objects.get(pk=a["lot_id"]) if a["lot_id"] else None
        mv = _move(company, sku, outbound, -a["qty"], "sale", ref_type, ref_id, lot=lot, actor=actor,
                   idem_key=f"deliver:{ref_type}:{ref_id}:{key}:{i}")
        cost += -mv.value
    return cost


def return_outbound_to_stock(company, warehouse, sku, allocations, ref_type, ref_id, actor=None, key=""):
    """Failed delivery returned to the warehouse: back to sellable (no valuation change)."""
    outbound = outbound_location(warehouse)
    sellable = default_location(warehouse, "sellable")
    for i, a in enumerate(allocations):
        lot = Lot.objects.get(pk=a["lot_id"]) if a["lot_id"] else None
        _move(company, sku, outbound, -a["qty"], "return", ref_type, ref_id, lot=lot, actor=actor,
              idem_key=f"rts:{ref_type}:{ref_id}:{key}:{i}:out", valuation=False, unit_cost=avg_cost(company, sku))
        _move(company, sku, sellable, a["qty"], "return", ref_type, ref_id, lot=lot, actor=actor,
              idem_key=f"rts:{ref_type}:{ref_id}:{key}:{i}:in", valuation=False, unit_cost=avg_cost(company, sku))


# ---------------- transfers (T19) ----------------

def create_transfer(actor, company, source, destination, lines):
    require(actor, "inventory.transfer.create", company=company, warehouse=source)
    if source == destination:
        raise BusinessError("same_warehouse", "Source and destination must differ", "يجب أن يختلف المخزن المصدر عن الوجهة")
    with transaction.atomic():
        t = Transfer.objects.create(company=company, number=next_number(company, "TRF"), source=source,
                                    destination=destination, created_by=actor)
        for sku, qty in lines:
            TransferLine.objects.create(transfer=t, sku=sku, qty=qty)
        audit("inventory.transfer.create", "Transfer", t.pk, actor=actor, company=company)
    return t


def dispatch_transfer(actor, transfer):
    require(actor, "inventory.transfer.create", company=transfer.company, warehouse=transfer.source)
    with transaction.atomic():
        t = Transfer.objects.select_for_update().get(pk=transfer.pk)
        if t.status != "draft":
            return t  # idempotent
        transit = default_location(t.destination, "transit")
        total = Decimal(0)
        for line in t.lines.select_related("sku"):
            level = _level(line.sku, t.source, lock=True)
            if available(line.sku, t.source, level) < line.qty:
                raise OutOfStock(line.sku.code, line.qty, available(line.sku, t.source, level))
            allocs = []
            for i, (loc, lot, take) in enumerate(fefo_allocate(line.sku, t.source, line.qty)):
                cost = avg_cost(t.company, line.sku)
                _move(t.company, line.sku, loc, -take, "transfer_out", "transfer", t.pk, lot=lot, unit_cost=cost,
                      actor=actor, idem_key=f"trf:{t.pk}:out:{line.pk}:{i}", valuation=False)
                _move(t.company, line.sku, transit, take, "transfer_out", "transfer", t.pk, lot=lot, unit_cost=cost,
                      actor=actor, idem_key=f"trf:{t.pk}:transit:{line.pk}:{i}", valuation=False)
                allocs.append({"lot_id": lot.pk if lot else None, "qty": take, "unit_cost": str(cost)})
                total += q(cost * take)
            line.allocations = allocs
            line.save(update_fields=["allocations"])
        t.status = "in_transit"
        t.save(update_fields=["status"])
        post_event(t.company, "transfer", t.pk, "dispatch", [
            Line("inventory_transit", debit=total, warehouse_code=t.destination.code),
            Line("inventory", credit=total, warehouse_code=t.source.code)], actor=actor, memo=f"Transfer {t.number} dispatched")
        audit("inventory.transfer.dispatch", "Transfer", t.pk, actor=actor, company=t.company)
    return t


def receive_transfer(actor, transfer):
    require(actor, "inventory.transfer.receive", company=transfer.company, warehouse=transfer.destination)
    with transaction.atomic():
        t = Transfer.objects.select_for_update().get(pk=transfer.pk)
        if t.status == "received":
            return t  # idempotent (T19: increase B exactly once)
        if t.status != "in_transit":
            raise BusinessError("bad_state", "Transfer is not in transit", "التحويل ليس قيد النقل")
        transit = default_location(t.destination, "transit")
        dest = default_location(t.destination, "sellable")
        total = Decimal(0)
        for line in t.lines.select_related("sku"):
            for i, a in enumerate(line.allocations):
                lot = Lot.objects.get(pk=a["lot_id"]) if a["lot_id"] else None
                cost = D(a["unit_cost"])
                _move(t.company, line.sku, transit, -a["qty"], "transfer_in", "transfer", t.pk, lot=lot, unit_cost=cost,
                      actor=actor, idem_key=f"trf:{t.pk}:transit_out:{line.pk}:{i}", valuation=False)
                _move(t.company, line.sku, dest, a["qty"], "transfer_in", "transfer", t.pk, lot=lot, unit_cost=cost,
                      actor=actor, idem_key=f"trf:{t.pk}:in:{line.pk}:{i}", valuation=False)
                total += q(cost * a["qty"])
        t.status = "received"
        t.received_by = actor
        t.save()
        post_event(t.company, "transfer", t.pk, "receive", [
            Line("inventory", debit=total, warehouse_code=t.destination.code),
            Line("inventory_transit", credit=total, warehouse_code=t.destination.code)], actor=actor,
            memo=f"Transfer {t.number} received")
        audit("inventory.transfer.receive", "Transfer", t.pk, actor=actor, company=t.company)
    return t


# ---------------- cycle counts (T20) ----------------

def open_count(actor, company, warehouse, skus, blind=True):
    require(actor, "inventory.count.create", company=company, warehouse=warehouse)
    with transaction.atomic():
        c = CycleCount.objects.create(company=company, number=next_number(company, "CNT"), warehouse=warehouse,
                                      blind=blind, created_by=actor)
        for sku in skus:
            quants = StockQuant.objects.filter(sku=sku, location__warehouse=warehouse, location__kind="sellable")
            if not quants.exists():
                CycleCountLine.objects.create(count=c, sku=sku, location=default_location(warehouse), expected_qty=0)
            for qt in quants:
                CycleCountLine.objects.create(count=c, sku=sku, location=qt.location, lot=qt.lot, expected_qty=qt.qty)
    return c


def submit_count(actor, count, counted):
    """counted: {line_id: qty}."""
    require(actor, "inventory.count.create", company=count.company, warehouse=count.warehouse)
    with transaction.atomic():
        c = CycleCount.objects.select_for_update().get(pk=count.pk)
        if c.status != "open":
            raise BusinessError("bad_state", "Count already submitted", "تم تقديم الجرد مسبقاً")
        for line in c.lines.all():
            if line.pk in counted:
                line.counted_qty = int(counted[line.pk])
                line.save(update_fields=["counted_qty"])
        c.status = "submitted"
        c.save(update_fields=["status"])
    return c


def approve_count(actor, count):
    require(actor, "inventory.count.approve", company=count.company)
    require_not_self(actor, count.created_by, "inventory.count.approve")
    with transaction.atomic():
        c = CycleCount.objects.select_for_update().get(pk=count.pk)
        if c.status != "submitted":
            raise BusinessError("bad_state", "Count is not submitted", "الجرد غير مقدم")
        loss = Decimal(0)
        for line in c.lines.select_related("sku", "location", "lot"):
            if line.counted_qty is None or line.variance == 0:
                continue
            mv = _move(c.company, line.sku, line.location, line.variance, "count", "count", c.pk, lot=line.lot,
                       actor=actor, idem_key=f"cnt:{c.pk}:{line.pk}", reason="cycle count variance")
            loss -= mv.value  # positive when stock was lost
        if loss:
            post_event(c.company, "count", c.pk, "variance", [
                Line("inventory_loss", debit=loss, warehouse_code=c.warehouse.code),
                Line("inventory", credit=loss, warehouse_code=c.warehouse.code)], actor=actor,
                memo=f"Cycle count {c.number} variance")
        c.status = "approved"
        c.approved_by = actor
        c.save()
        audit("inventory.count.approve", "CycleCount", c.pk, actor=actor, company=c.company, after={"value_loss": loss})
    return c


# ---------------- adjustments / opening stock ----------------

def create_adjustment(actor, company, warehouse, kind, lines, reason="", reference="", perm="inventory.adjust.request"):
    require(actor, perm, company=company, warehouse=warehouse)
    with transaction.atomic():
        adj = StockAdjustment.objects.create(company=company, number=next_number(company, "ADJ"), warehouse=warehouse,
                                             kind=kind, reason=reason, reference=reference, requested_by=actor)
        for ln in lines:
            StockAdjustmentLine.objects.create(adjustment=adj, location=ln.get("location") or default_location(warehouse),
                                               sku=ln["sku"], lot_code=ln.get("lot", ""), expiry_date=ln.get("expiry"),
                                               qty=int(ln["qty"]), unit_cost=D(ln.get("unit_cost", 0)))
        audit("inventory.adjustment.create", "StockAdjustment", adj.pk, actor=actor, company=company, after={"kind": kind})
    return adj


def approve_adjustment(actor, adjustment):
    require(actor, "inventory.count.approve", company=adjustment.company)
    require_not_self(actor, adjustment.requested_by, "inventory.adjustment.approve")
    with transaction.atomic():
        adj = StockAdjustment.objects.select_for_update().get(pk=adjustment.pk)
        if adj.status != "draft":
            return adj
        total_in, total_out = Decimal(0), Decimal(0)
        for ln in adj.lines.select_related("sku", "location"):
            lot = get_or_create_lot(adj.company, ln.sku, ln.lot_code, ln.expiry_date) if (ln.lot_code or ln.qty > 0) else None
            mtype = {"opening": "opening", "damage": "damage"}.get(adj.kind, "adjustment")
            mv = _move(adj.company, ln.sku, ln.location, ln.qty, mtype, "adjustment", adj.pk, lot=lot,
                       unit_cost=ln.unit_cost if ln.qty > 0 else None, actor=actor, idem_key=f"adj:{adj.pk}:{ln.pk}")
            if mv.value > 0:
                total_in += mv.value
            else:
                total_out += -mv.value
        if adj.kind == "opening" and total_in:
            post_event(adj.company, "adjustment", adj.pk, "opening", [Line("inventory", debit=total_in),
                       Line("opening_equity", credit=total_in)], actor=actor, memo=f"Opening stock {adj.number}")
        else:
            lines = []
            if total_in:
                lines += [Line("inventory", debit=total_in), Line("inventory_loss", credit=total_in)]
            if total_out:
                lines += [Line("inventory_loss", debit=total_out), Line("inventory", credit=total_out)]
            if lines:
                post_event(adj.company, "adjustment", adj.pk, adj.kind, lines, actor=actor, memo=f"Adjustment {adj.number}")
        adj.status = "approved"
        adj.approved_by = actor
        adj.save()
        audit("inventory.adjustment.approve", "StockAdjustment", adj.pk, actor=actor, company=adj.company)
    return adj


# ---------------- recall trace (T22) ----------------

def recall_trace(actor, lot):
    require(actor, "inventory.recall.view", company=lot.company)
    from apps.sales.models import Order
    receipts = StockMove.objects.filter(lot=lot, move_type__in=["receipt", "opening"]).values("ref_type", "ref_id", "qty")
    sale_moves = StockMove.objects.filter(lot=lot, move_type="sale", ref_type="shipment")
    ship_ids = set(sale_moves.values_list("ref_id", flat=True))
    orders = Order.objects.filter(shipments__id__in=[int(s) for s in ship_ids]).distinct().select_related("customer")
    audit("inventory.recall.trace", "Lot", lot.pk, actor=actor, company=lot.company)
    return {
        "lot": lot.code, "sku": lot.sku.code, "expiry": lot.expiry_date,
        "supplier": lot.supplier.name_en if lot.supplier else None,
        "received": list(receipts),
        "orders": [{"order": o.number, "customer_id": o.customer_id, "phone": o.contact_phone,
                    "qty": -sum(m.qty for m in sale_moves.filter(ref_id__in=[str(s.id) for s in o.shipments.all()]))}
                   for o in orders],
        "on_hand": StockQuant.objects.filter(lot=lot).aggregate(s=Sum("qty"))["s"] or 0,
    }
