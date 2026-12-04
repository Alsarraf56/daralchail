"""Order lifecycle (STO-04/05, ORD-01, PRI-01, INV-02, ACC-02 revenue recognition at delivery).

Four independent state machines: status / payment_status / fulfillment_status / invoice.status.
Prices, discounts, tax and shipping are ALWAYS computed here, never taken from the client (T46).
"""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.catalog.models import SellUnit
from apps.core.errors import BusinessError, ConflictError
from apps.core.money import D, q
from apps.core.services import audit, enqueue, get_setting, next_number
from apps.iam.authz import has_perm, require
from apps.inventory import services as inv
from apps.inventory.models import Reservation, Warehouse
from apps.ledger.services import Line, post_event
from apps.pricing import services as pricing
from apps.shipping import services as ship
from apps.shipping.models import Shipment, ShipmentLine
from apps.tax import services as tax
from apps.tax.models import TaxClass

from .models import Customer, Invoice, InvoiceLine, Order, OrderEvent, OrderLine

TRANSITIONS = {
    "status": {
        "draft": {"pending", "cancelled"},
        "pending": {"confirmed", "cancelled"},
        "confirmed": {"processing", "cancelled"},
        "processing": {"completed", "cancelled"},
        "completed": set(),
        "cancelled": set(),
    },
    "payment_status": {
        "unpaid": {"pending", "captured", "failed"},
        "pending": {"captured", "failed", "authorized", "unpaid"},
        "failed": {"pending", "captured"},
        "authorized": {"captured", "failed"},
        "captured": {"partially_refunded", "refunded", "chargeback"},
        "partially_refunded": {"partially_refunded", "refunded", "chargeback"},
        "refunded": set(),
        "chargeback": set(),
    },
    "fulfillment_status": {
        "unallocated": {"reserved"},
        "reserved": {"picking", "unallocated"},
        "picking": {"packed", "reserved", "dispatched"},
        "packed": {"dispatched"},
        "dispatched": {"delivered", "failed", "dispatched"},
        "failed": {"dispatched", "returned"},
        "delivered": {"returned"},
        "returned": set(),
    },
}


def transition(order, field, to, actor=None, reason="", override=False):
    current = getattr(order, field)
    if current == to:
        return False
    if to not in TRANSITIONS[field][current] and not override:
        raise ConflictError("bad_transition", f"{field}: {current} -> {to} is not allowed",
                            f"الانتقال من {current} إلى {to} غير مسموح")
    setattr(order, field, to)
    order.save(update_fields=[field])
    OrderEvent.objects.create(order=order, actor=actor if getattr(actor, "pk", None) else None, field=field,
                              from_value=current, to_value=to, reason=reason[:300], override=override)
    return True


# ---------------- quote ----------------

def _sellable_unit(company, sell_unit_id, at):
    su = SellUnit.objects.select_related("sku__product", "sku__tax_class").filter(pk=sell_unit_id, sku__company=company).first()
    if su is None:
        raise BusinessError("item_not_found", "Item not found", "الصنف غير موجود", status=404)
    p = su.sku.product
    published = p.status == "active" or (p.status == "scheduled" and p.publish_at and p.publish_at <= at)
    if not (su.sellable and su.sku.active and published and not p.category.restricted):
        raise BusinessError("item_not_sellable", f"{su.sku.code} is not available for sale", f"الصنف {su.sku.code} غير متاح للبيع")
    return su


def build_quote(company, items, customer=None, zone=None, coupon_codes=(), channel="web", at=None, strict=True):
    """items: [(sell_unit_id, qty)] — any client-sent price is ignored by design."""
    at = at or timezone.now()
    if not items:
        raise BusinessError("cart_empty", "Cart is empty", "السلة فارغة")
    max_qty = int(get_setting("orders.max_qty_per_line", company))
    lines, merch, weight = [], Decimal(0), Decimal(0)
    for su_id, qty in items:
        qty = int(qty)
        su = _sellable_unit(company, su_id, at)
        limit = su.max_qty or max_qty
        if qty < max(su.min_qty, 1) or qty > limit:
            raise BusinessError("bad_qty", f"Quantity for {su.sku.code} must be between {su.min_qty} and {limit}",
                                f"الكمية للصنف {su.sku.code} يجب أن تكون بين {su.min_qty} و{limit}")
        price, item = pricing.resolve_price(su, qty, customer, channel, at)
        if price is None:
            raise BusinessError("item_unpriced", f"{su.sku.code} has no price", f"لا يوجد سعر للصنف {su.sku.code}")
        amount = q(price * qty)
        qty_base = qty * su.factor
        lines.append({"sell_unit": su, "sku": su.sku, "qty": qty, "qty_base": qty_base, "list_price": price,
                      "price_source": f"{item.price_list.kind}:{item.price_list_id}", "amount": amount,
                      "available": inv.available_all(su.sku) >= qty_base})
        merch += amount
        weight += D(su.sku.weight_kg) * qty_base
    applied = pricing.validate_coupons(company, list(coupon_codes), merch, customer, at)
    discount = sum((a for _, a, _ in applied), Decimal(0))
    free_ship = any(f for _, _, f in applied)
    allocs = pricing.allocate_discount([ln["amount"] for ln in lines], discount)
    tax_total, net_total = Decimal(0), Decimal(0)
    for ln, d in zip(lines, allocs):
        ln["discount"] = d
        ln["net_amount"] = ln["amount"] - d
        t = tax.compute(company, ln["sku"].tax_class, ln["net_amount"], at)
        ln["tax_amount"], ln["tax_snapshot"], ln["gross_amount"], ln["tax_base"] = t["tax"], t["snapshot"], t["gross"], t["base"]
        tax_total += t["tax"]
        net_total += ln["net_amount"]
    shipping = ship.shipping_fee(company, net_total, weight, zone, free_ship) if (zone is not None or strict) else {"fee": Decimal(0), "reason": "no_zone"}
    ship_class = TaxClass.objects.filter(company=company, code="SHIPPING").first()
    ship_tax = tax.compute(company, ship_class, shipping["fee"], at, is_shipping=True) if ship_class else {"tax": Decimal(0), "base": shipping["fee"], "gross": shipping["fee"]}
    total = sum((ln["gross_amount"] for ln in lines), Decimal(0)) + ship_tax["gross"]
    return {"lines": lines, "merchandise": merch, "discount": discount, "coupons": applied, "net_merchandise": net_total,
            "shipping_fee": ship_tax["base"], "shipping_tax": ship_tax["tax"], "shipping_rule": shipping["reason"],
            "tax_total": tax_total + ship_tax["tax"], "total": q(total), "weight_kg": weight,
            "currency": company.currency_id, "all_available": all(ln["available"] for ln in lines)}


# ---------------- place order ----------------

def _reserve_line(company, line, qty_base, ttl=None):
    """Allocate a line across warehouses by priority (T50: may produce multiple reservations)."""
    remaining = qty_base
    for wh in Warehouse.objects.filter(company=company, active=True).order_by("priority", "id"):
        if remaining == 0:
            break
        avail = inv.available(line.sku, wh)
        take = min(avail, remaining)
        if take <= 0:
            continue
        try:
            inv.reserve(company, line.sku, wh, take, order_line=line, ttl_minutes=ttl)
            remaining -= take
        except inv.OutOfStock:
            continue
    if remaining:
        raise inv.OutOfStock(line.sku.code, qty_base, qty_base - remaining)


def place_order(company, items, contact, address_snapshot, zone, idempotency_key, customer=None, slot_id=None,
                coupon_codes=(), channel="web", actor=None, notes="", terms_version="", terms_accepted=False):
    if not idempotency_key or len(idempotency_key) > 80:
        raise BusinessError("idempotency_key_required", "Idempotency key is required", "مفتاح عدم التكرار مطلوب")
    existing = Order.objects.filter(company=company, idempotency_key=idempotency_key).first()
    if existing:
        return existing
    if channel == "web" and not terms_accepted:
        raise BusinessError("terms_required", "Please accept the terms of sale", "يرجى قبول شروط البيع")
    if channel != "web":
        require(actor, "sales.order.create", company=company)
    if customer is None:
        customer = Customer.objects.create(company=company, name=contact["name"], phone=contact["phone"],
                                           email=contact.get("email", ""), is_guest=True)
    quote = build_quote(company, items, customer, zone, coupon_codes, "manual" if channel in ("phone", "whatsapp") else channel)
    try:
        with transaction.atomic():
            order = Order.objects.create(
                company=company, number=next_number(company, "ORDER"), customer=customer, channel=channel,
                status="pending", subtotal=quote["merchandise"], discount_total=quote["discount"],
                shipping_fee=quote["shipping_fee"], shipping_tax=quote["shipping_tax"], tax_total=quote["tax_total"],
                total=quote["total"], contact_name=contact["name"], contact_phone=contact["phone"],
                contact_email=contact.get("email", ""), address=address_snapshot, zone=zone, notes=notes[:500],
                weight_kg=quote["weight_kg"], shipping_rule=quote["shipping_rule"], idempotency_key=idempotency_key,
                terms_version=terms_version, terms_accepted_at=timezone.now() if terms_accepted else None,
                created_by=actor if getattr(actor, "pk", None) else None, currency_id=company.currency_id)
            for ln in quote["lines"]:
                su, sku = ln["sell_unit"], ln["sku"]
                ol = OrderLine.objects.create(
                    order=order, sku=sku, sell_unit=su, name_ar=f"{sku.product.name_ar} {sku.variant_label_ar}".strip(),
                    name_en=f"{sku.product.name_en} {sku.variant_label_en}".strip(), unit=su.unit, factor=su.factor,
                    qty=ln["qty"], qty_base=ln["qty_base"], list_price=ln["list_price"], price_source=ln["price_source"],
                    discount=ln["discount"], net_amount=ln["net_amount"], tax_amount=ln["tax_amount"],
                    tax_snapshot=ln["tax_snapshot"], gross_amount=ln["gross_amount"],
                    cost_snapshot=inv.avg_cost(company, sku))
                _reserve_line(company, ol, ol.qty_base)
            pricing.reserve_coupons(order, quote["coupons"])
            if slot_id:
                order.slot = {k: str(v) for k, v in ship.book_slot(company, slot_id).items()}
                order.save(update_fields=["slot"])
            transition(order, "fulfillment_status", "reserved", actor, "stock reserved at checkout")
            OrderEvent.objects.create(order=order, field="status", from_value="", to_value="pending", reason=f"created via {channel}",
                                      actor=actor if getattr(actor, "pk", None) else None)
            audit("sales.order.create", "Order", order.pk, actor=actor, company=company, after={"total": order.total, "channel": channel})
    except IntegrityError:
        existing = Order.objects.filter(company=company, idempotency_key=idempotency_key).first()
        if existing:
            return existing
        raise
    return order


def reservation_shortfall(order):
    """Base units per line that are not covered by active or consumed reservations."""
    short = {}
    for line in order.lines.all():
        held = line.reservations.filter(status__in=["active", "consumed"]).aggregate(s=Sum("qty"))["s"] or 0
        if held < line.qty_base:
            short[line.pk] = line.qty_base - held
    return short


# ---------------- payment hooks (called by payments.services) ----------------

def on_payment_captured(attempt, actor=None):
    """Idempotent. Records the prepayment liability and confirms the order (or flags it for resolution)."""
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=attempt.order_id)
        post_event(order.company, "payment_attempt", attempt.pk, "captured", [
            Line(f"clearing.{attempt.provider}", debit=attempt.amount, match_key=f"{attempt.provider}:{attempt.provider_ref}",
                 partner_type="gateway", partner_id=attempt.provider),
            Line("customer_advances", credit=attempt.amount, partner_type="customer", partner_id=order.customer_id)],
            memo=f"Prepayment for {order.number} via {attempt.provider}")
        already = order.payment_attempts.filter(status="captured").exclude(pk=attempt.pk).exists()
        if not already:
            order.amount_paid += attempt.amount
            order.save(update_fields=["amount_paid"])
            transition(order, "payment_status", "captured", actor, f"captured {attempt.provider_ref}")
        else:  # duplicate charge on the same order (PAY-02): keep money, flag for refund
            order.amount_paid += attempt.amount
            order.needs_resolution, order.resolution_reason = True, "duplicate_charge"
            order.save(update_fields=["amount_paid", "needs_resolution", "resolution_reason"])
            enqueue("alert.payment", {"order": order.number, "reason": "duplicate_charge"})
            return order
        # late payment: order cancelled/expired -> try to re-reserve, never oversell (T04)
        short = reservation_shortfall(order)
        if order.status == "cancelled" or short:
            try:
                with transaction.atomic():
                    for line in order.lines.filter(pk__in=list(short)):
                        _reserve_line(order.company, line, short[line.pk])
                if order.status == "cancelled":
                    raise inv.OutOfStock("order", 0, 0)  # cancelled orders are not revived automatically
            except inv.OutOfStock:
                order.needs_resolution, order.resolution_reason = True, "paid_after_reservation_lost"
                order.save(update_fields=["needs_resolution", "resolution_reason"])
                audit("sales.order.late_payment", "Order", order.pk, company=order.company, outcome="error",
                      reason="payment captured but stock no longer reserved; refund or backorder decision needed")
                enqueue("alert.payment", {"order": order.number, "reason": "paid_after_reservation_lost"})
                return order
            transition(order, "fulfillment_status", "reserved", actor, "re-reserved after late payment") \
                if order.fulfillment_status == "unallocated" else None
        Reservation.objects.filter(order_line__order=order, status="active").update(expires_at=None)
        pricing.finalize_coupons(order, consume=True)
        transition(order, "status", "confirmed", actor, "payment captured")
        order.confirmed_at = timezone.now()
        order.save(update_fields=["confirmed_at"])
        enqueue("notify.order_confirmed", {"order": order.number}, dedupe_key=f"confirm:{order.pk}")
    return order


def confirm_cash_on_delivery(order, actor=None):
    """COD: no money yet. The order is confirmed now, stock stays reserved (no expiry) and coupons are consumed;
    the cash is recorded after delivery (payments.record_cod_collection). Caller holds the order row lock."""
    if order.status != "pending":
        return order
    Reservation.objects.filter(order_line__order=order, status="active").update(expires_at=None)
    pricing.finalize_coupons(order, consume=True)
    transition(order, "status", "confirmed", actor, "cash on delivery")
    order.confirmed_at = timezone.now()
    order.save(update_fields=["confirmed_at"])
    enqueue("notify.order_confirmed", {"order": order.number}, dedupe_key=f"confirm:{order.pk}")
    return order


def on_payment_failed(attempt, actor=None):
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=attempt.order_id)
        if order.payment_status in ("unpaid", "pending"):
            transition(order, "payment_status", "failed", actor, attempt.last_error or "payment failed")
    return order


# ---------------- cancellation & expiry ----------------

def cancel_order(actor, order, reason, system=False):
    if not system:
        if not (has_perm(actor, "sales.order.cancel", company=order.company)
                or (getattr(actor, "customer", None) and actor.customer.pk == order.customer_id and order.payment_status in ("unpaid", "failed"))):
            require(actor, "sales.order.cancel", company=order.company)
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.status == "cancelled":
            return order
        if order.shipments.filter(status__in=["dispatched", "delivered"]).exists():
            raise ConflictError("already_dispatched", "Dispatched orders cannot be cancelled; use a return",
                                "لا يمكن إلغاء طلب تم شحنه؛ استخدم المرتجعات")
        for r in Reservation.objects.filter(order_line__order=order, status="active"):
            inv.release(r, f"order cancelled: {reason}")
        order.shipments.filter(status__in=["pending", "picking", "packed"]).update(status="cancelled")
        pricing.finalize_coupons(order, consume=False)
        if order.slot:
            ship.release_slot(order.slot.get("slot_id", ""))
        transition(order, "status", "cancelled", actor, reason)
        if order.fulfillment_status in ("reserved", "picking", "packed"):
            transition(order, "fulfillment_status", "unallocated", actor, "cancelled", override=True)
        order.cancelled_at = timezone.now()
        order.save(update_fields=["cancelled_at"])
        if order.payment_attempts.filter(provider="cod", status="pending").update(status="cancelled") and \
                order.payment_status == "pending":
            transition(order, "payment_status", "unpaid", actor, "cash on delivery cancelled")
        refundable = order.amount_paid - order.amount_refunded
        if refundable > 0:
            from apps.payments import services as pay
            pay.request_refund(actor, order, refundable, f"Order cancelled: {reason}", kind="advance", system=True)
        audit("sales.order.cancel", "Order", order.pk, actor=actor if getattr(actor, "pk", None) else None,
              company=order.company, reason=reason)
    return order


def expire_unpaid_orders(now=None):
    """Job: cancel pending web orders whose reservation TTL passed without payment (T03)."""
    now = now or timezone.now()
    count = 0
    expired_ids = set(Reservation.objects.filter(status="active", expires_at__lt=now, order_line__isnull=False)
                      .values_list("order_line__order_id", flat=True))
    for order in Order.objects.filter(pk__in=expired_ids, status="pending", payment_status__in=["unpaid", "failed", "pending"]):
        if order.payment_status == "pending":
            from apps.payments import services as pay
            pay.reconcile_order(order)  # ask the provider before cancelling (T06)
            order.refresh_from_db()
            if order.payment_status == "captured":
                continue
        cancel_order(None, order, "payment window expired", system=True)
        count += 1
    inv.expire_reservations(now)
    return count


# ---------------- fulfilment ----------------

def start_picking(actor, order):
    require(actor, "sales.order.fulfil", company=order.company)
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.status not in ("confirmed", "processing"):
            raise ConflictError("not_confirmed", "Order is not confirmed (unpaid?)", "الطلب غير مؤكد (غير مدفوع؟)")
        if order.needs_resolution:
            raise ConflictError("needs_resolution", "Order needs resolution before fulfilment", "الطلب يحتاج معالجة قبل التجهيز")
        by_wh = {}
        for r in Reservation.objects.filter(order_line__order=order, status="active").select_related("warehouse"):
            by_wh.setdefault(r.warehouse, []).append(r)
        shipments = []
        for wh, reservations in by_wh.items():
            s = Shipment.objects.filter(order=order, warehouse=wh).exclude(status="cancelled").first()
            if s is None:
                s = Shipment.objects.create(company=order.company, number=next_number(order.company, "SHIP"), order=order,
                                            warehouse=wh, status="picking")
                for r in reservations:
                    ShipmentLine.objects.create(shipment=s, order_line=r.order_line, qty_base=r.qty, reservation=r)
            shipments.append(s)
        if order.status == "confirmed":
            transition(order, "status", "processing", actor, "picking started")
        transition(order, "fulfillment_status", "picking", actor, "picking started")
    return shipments


def pack(actor, shipment, cartons=1):
    require(actor, "sales.order.fulfil", company=shipment.company, warehouse=shipment.warehouse)
    if shipment.status != "picking":
        return shipment
    weight = sum((D(l.order_line.sku.weight_kg) * l.qty_base for l in shipment.lines.select_related("order_line__sku")), Decimal(0))
    shipment.status, shipment.cartons, shipment.weight_kg = "packed", cartons, weight
    shipment.save(update_fields=["status", "cartons", "weight_kg"])
    return shipment


def dispatch(actor, shipment, carrier=None, agent=None):
    require(actor, "sales.order.fulfil", company=shipment.company, warehouse=shipment.warehouse)
    with transaction.atomic():
        s = Shipment.objects.select_for_update().get(pk=shipment.pk)
        if s.status == "dispatched":
            return s
        if s.status not in ("packed", "picking", "failed"):
            raise ConflictError("bad_state", f"Shipment in {s.status} cannot be dispatched", "لا يمكن شحن هذه الشحنة")
        if s.status != "failed":
            for line in s.lines.select_related("reservation"):
                allocs = inv.consume_reservation_to_outbound(s.company, line.reservation, "shipment", s.pk, actor)
                if allocs is not None:
                    line.allocations = allocs
                    line.save(update_fields=["allocations"])
        if carrier is not None:
            s.carrier = carrier
        s.agent = agent or s.agent
        s.attempts += 1
        s.status = "dispatched"
        s.save()
        ship.book_with_carrier(s, actor)
        order = Order.objects.select_for_update().get(pk=s.order_id)
        _sync_fulfilment(order, actor)
    return s


def _sync_fulfilment(order, actor):
    statuses = set(order.shipments.exclude(status="cancelled").values_list("status", flat=True))
    if not statuses:
        return
    if statuses == {"delivered"} and not reservation_shortfall_open(order):
        target = "delivered"
    elif "failed" in statuses:
        target = "failed"
    elif statuses <= {"dispatched", "delivered"}:
        target = "dispatched"
    else:
        return
    if order.fulfillment_status != target:
        transition(order, "fulfillment_status", target, actor, "shipment update", override=order.fulfillment_status == "picking")


def reservation_shortfall_open(order):
    return Reservation.objects.filter(order_line__order=order, status="active").exists()


def _can_deliver(actor, shipment):
    if has_perm(actor, "sales.order.deliver", company=shipment.company):
        return True
    return has_perm(actor, "shipping.shipment.own", company=shipment.company) and shipment.agent_id == getattr(actor, "pk", None)


def deliver(actor, shipment, proof=""):
    """Control transfers to the customer: issue stock (COGS), issue invoice, recognise revenue."""
    if not _can_deliver(actor, shipment):
        require(actor, "sales.order.deliver", company=shipment.company)
    with transaction.atomic():
        s = Shipment.objects.select_for_update().get(pk=shipment.pk)
        if s.status == "delivered":
            return s
        if s.status != "dispatched":
            raise ConflictError("bad_state", "Only dispatched shipments can be delivered", "يمكن تسليم الشحنات المرسلة فقط")
        order = Order.objects.select_for_update().get(pk=s.order_id)
        company = order.company
        first_invoice = not order.invoices.exists()
        invoice = Invoice.objects.create(company=company, number=next_number(company, "INVOICE"), order=order, shipment=s,
                                         status="posted", issued_at=timezone.now(), currency_id=order.currency_id,
                                         customer_snapshot={"name": order.contact_name, "phone": order.contact_phone,
                                                            "address": order.address, "tax_number": order.customer.tax_number},
                                         company_snapshot={"legal_name_ar": company.legal_name_ar, "legal_name_en": company.legal_name_en,
                                                           "license": company.commercial_license_no, "tax_no": company.tax_registration_no,
                                                           "approved": company.legal_data_approved,
                                                           "phone": company.phone, "email": company.email})
        sales_cr, disc_dr, tax_cr, cogs, gross = Decimal(0), Decimal(0), Decimal(0), Decimal(0), Decimal(0)
        for sl in s.lines.select_related("order_line__sku"):
            ol = sl.order_line
            ratio = Decimal(sl.qty_base) / Decimal(ol.qty_base)
            full = sl.qty_base == ol.qty_base
            net = ol.net_amount if full else q(ol.net_amount * ratio)
            disc = ol.discount if full else q(ol.discount * ratio)
            tx = ol.tax_amount if full else q(ol.tax_amount * ratio)
            inclusive = ol.tax_snapshot.get("inclusive")
            base = net - tx if inclusive else net
            line_gross = base + tx
            cost = inv.issue_from_outbound(company, s.warehouse, ol.sku, sl.allocations, "shipment", s.pk, actor, key=str(sl.pk))
            InvoiceLine.objects.create(invoice=invoice, order_line=ol, name_ar=ol.name_ar, name_en=ol.name_en, unit=ol.unit,
                                       factor=ol.factor, qty_base=sl.qty_base, unit_price=ol.list_price, discount=disc,
                                       net_amount=base, tax_amount=tx, tax_snapshot=ol.tax_snapshot, gross_amount=line_gross,
                                       cogs=cost)
            ol.cogs_actual += cost
            ol.qty_base_delivered += sl.qty_base
            ol.save(update_fields=["cogs_actual", "qty_base_delivered"])
            sales_cr += base + disc
            disc_dr += disc
            tax_cr += tx
            cogs += cost
            gross += line_gross
        ship_fee = order.shipping_fee if first_invoice else Decimal(0)
        ship_tax = order.shipping_tax if first_invoice else Decimal(0)
        gross += ship_fee + ship_tax
        invoice.subtotal = sales_cr
        invoice.discount_total = disc_dr
        invoice.shipping_fee = ship_fee
        invoice.tax_total = tax_cr + ship_tax
        invoice.total = gross
        invoice.save()
        advance_left = order.amount_paid - order.amount_refunded - order.advance_applied
        from_advance = min(max(advance_left, Decimal(0)), gross)
        order.advance_applied += from_advance
        order.save(update_fields=["advance_applied"])
        channel_key = f"sales.{order.channel if order.channel in ('web', 'b2b', 'wholesale') else 'manual'}"
        post_event(company, "invoice", invoice.pk, "issue", [
            Line("customer_advances", debit=from_advance, partner_type="customer", partner_id=order.customer_id),
            Line("ar", debit=gross - from_advance, partner_type="customer", partner_id=order.customer_id, match_key=f"inv:{invoice.pk}"),
            Line("sales_discounts", debit=disc_dr, channel=order.channel),
            Line(channel_key, credit=sales_cr, channel=order.channel),
            Line("delivery_revenue", credit=ship_fee, channel=order.channel),
            Line("output_tax", credit=tax_cr + ship_tax)],
            memo=f"Invoice {invoice.number} / order {order.number}")
        post_event(company, "invoice", invoice.pk, "cogs", [
            Line("cogs", debit=cogs, warehouse_code=s.warehouse.code, channel=order.channel),
            Line("inventory", credit=cogs, warehouse_code=s.warehouse.code)], memo=f"COGS {invoice.number}")
        s.status, s.delivered_at, s.proof_of_delivery = "delivered", timezone.now(), proof[:200]
        s.save()
        _sync_fulfilment(order, actor)
        if order.fulfillment_status == "delivered" and order.status == "processing":
            transition(order, "status", "completed", actor, "all shipments delivered")
            order.completed_at = timezone.now()
            order.save(update_fields=["completed_at"])
        audit("sales.shipment.deliver", "Shipment", s.pk, actor=actor, company=company, after={"invoice": invoice.number})
    return s


def delivery_failed(actor, shipment, reason, return_to_stock=False):
    if not _can_deliver(actor, shipment):
        require(actor, "sales.order.deliver", company=shipment.company)
    with transaction.atomic():
        s = Shipment.objects.select_for_update().get(pk=shipment.pk)
        if s.status != "dispatched":
            raise ConflictError("bad_state", "Shipment is not out for delivery", "الشحنة ليست قيد التوصيل")
        s.status, s.failure_reason = "failed", reason[:200]
        s.save()
        order = Order.objects.select_for_update().get(pk=s.order_id)
        if return_to_stock:
            for sl in s.lines.select_related("order_line__sku"):
                inv.return_outbound_to_stock(s.company, s.warehouse, sl.order_line.sku, sl.allocations, "shipment", s.pk, actor, key=str(sl.pk))
            s.status = "returned"
            s.save(update_fields=["status"])
        _sync_fulfilment(order, actor)
    return s
