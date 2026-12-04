"""Shipping fees, slots and carrier adapters (SHP-01/02)."""
import datetime
import uuid
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.errors import BusinessError
from apps.core.money import D, q
from apps.core.services import audit, get_setting

from .models import Holiday, SlotBooking, SlotTemplate


def shipping_fee(company, merchandise_after_discount, weight_kg, zone, free_shipping_coupon=False):
    """Documented rule (default policy, editable, NOT approved for publication):

    * below shipping.min_order -> order refused
    * the tier whose [from, to] contains the basket gives the fee
    * a 0.000 (free) tier applies only if weight <= shipping.free_max_weight_kg and the zone allows free
      shipping; otherwise the fee of the highest paid tier applies
    * zone.extra_fee is always added (remote areas)
    """
    amount = D(merchandise_after_discount)
    min_order = D(get_setting("shipping.min_order", company))
    if amount < min_order:
        raise BusinessError("below_min_order", f"Minimum order is {min_order} KWD", f"الحد الأدنى للطلب {min_order} د.ك",
                            field_errors={"subtotal": [str(min_order)]})
    tiers = get_setting("shipping.tiers", company)
    fee, paid_fees = None, []
    for t in tiers:
        lo, hi = D(t["from"]), (D(t["to"]) if t["to"] is not None else None)
        if D(t["fee"]) > 0:
            paid_fees.append(D(t["fee"]))
        if amount >= lo and (hi is None or amount <= hi):
            fee = D(t["fee"])
    if fee is None:
        fee = max(paid_fees) if paid_fees else Decimal(0)
    reason = "tier"
    free_ok = D(weight_kg) <= D(get_setting("shipping.free_max_weight_kg", company)) and (zone is None or zone.free_shipping_allowed)
    if fee == 0 and not free_ok:
        fee, reason = (min(paid_fees) if paid_fees else Decimal(0)), "free_not_eligible_weight_or_zone"
    if free_shipping_coupon and free_ok:
        fee, reason = Decimal(0), "coupon_free_shipping"
    extra = D(zone.extra_fee) if zone else Decimal(0)
    return {"fee": q(fee + extra), "reason": reason}


def available_slots(company, days=7, now=None):
    now = now or timezone.localtime()
    holidays = set(Holiday.objects.filter(company=company).values_list("date", flat=True))
    out = []
    for d in range(days):
        date = (now + datetime.timedelta(days=d)).date()
        if date in holidays:
            continue
        for t in SlotTemplate.objects.filter(company=company, weekday=date.weekday(), active=True).order_by("start"):
            start = timezone.make_aware(datetime.datetime.combine(date, t.start))
            if start - datetime.timedelta(hours=t.cutoff_hours) < now:
                continue
            booked = SlotBooking.objects.filter(template=t, date=date).values_list("booked", flat=True).first() or 0
            if booked < t.capacity:
                out.append({"id": f"{t.pk}:{date.isoformat()}", "date": date, "start": t.start, "end": t.end,
                            "remaining": t.capacity - booked})
    return out


def book_slot(company, slot_id):
    """Atomic capacity check; never promise an unavailable slot."""
    try:
        tid, ds = slot_id.split(":")
        template = SlotTemplate.objects.get(pk=int(tid), company=company, active=True)
        date = datetime.date.fromisoformat(ds)
    except (ValueError, SlotTemplate.DoesNotExist):
        raise BusinessError("slot_invalid", "Delivery slot is invalid", "موعد التوصيل غير صالح")
    if date not in {s["date"] for s in available_slots(company, days=14) if s["id"] == slot_id}:
        raise BusinessError("slot_unavailable", "Delivery slot is no longer available", "موعد التوصيل لم يعد متاحاً", status=409)
    with transaction.atomic():
        try:
            with transaction.atomic():
                SlotBooking.objects.get_or_create(template=template, date=date)
        except IntegrityError:
            pass
        b = SlotBooking.objects.select_for_update().get(template=template, date=date)
        if b.booked >= template.capacity:
            raise BusinessError("slot_full", "Delivery slot is full", "موعد التوصيل ممتلئ", status=409)
        b.booked += 1
        b.save(update_fields=["booked"])
    return {"slot_id": slot_id, "date": date, "start": template.start, "end": template.end}


def release_slot(slot_id):
    try:
        tid, ds = slot_id.split(":")
        with transaction.atomic():
            b = SlotBooking.objects.select_for_update().filter(template_id=int(tid), date=datetime.date.fromisoformat(ds)).first()
            if b and b.booked > 0:
                b.booked -= 1
                b.save(update_fields=["booked"])
    except ValueError:
        pass


# ---------- carrier adapters ----------

class CarrierUnavailable(Exception):
    pass


class CarrierAdapter:
    code = "base"

    def book(self, shipment):  # returns tracking number
        raise NotImplementedError


class ManualCarrier(CarrierAdapter):
    """Fallback: own driver / phone booking. Tracking is internal."""
    code = "manual"

    def book(self, shipment):
        return f"MAN-{shipment.number}"


class SandboxCarrier(CarrierAdapter):
    """Test double for a third-party courier API. Set SandboxCarrier.outage = True to simulate an outage."""
    code = "sandbox"
    outage = False

    def book(self, shipment):
        if SandboxCarrier.outage:
            raise CarrierUnavailable("sandbox carrier API unreachable")
        return f"SBX-{uuid.uuid4().hex[:10].upper()}"


ADAPTERS = {"manual": ManualCarrier, "sandbox": SandboxCarrier}


def book_with_carrier(shipment, actor=None):
    """Book a shipment; on adapter failure fall back to manual on the SAME shipment (T48)."""
    if shipment.tracking_number:
        return shipment  # idempotent
    adapter = ADAPTERS.get(shipment.carrier.adapter if shipment.carrier else "manual", ManualCarrier)()
    try:
        tracking, via = adapter.book(shipment), adapter.code
    except CarrierUnavailable as exc:
        audit("shipping.carrier.fallback", "Shipment", shipment.pk, actor=actor, outcome="error", reason=str(exc)[:200])
        tracking, via = ManualCarrier().book(shipment), "manual"
    shipment.tracking_number = tracking
    shipment.booked_via = via
    shipment.save(update_fields=["tracking_number", "booked_via"])
    return shipment
