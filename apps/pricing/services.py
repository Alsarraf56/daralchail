"""Price resolution, margin guard and coupons (PRI-01..03, MKT-01)."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.errors import BusinessError
from apps.core.money import D, min_price_for_margin, q
from apps.core.services import audit, get_setting
from apps.iam.authz import has_perm, require, require_not_self

from .models import Coupon, CouponRedemption, MarginException, PriceHistory, PriceListItem

KIND_ORDER = {"contract": 0, "segment": 1, "general": 2}


def _price_items(at, channel):
    return (PriceListItem.objects.select_related("price_list")
            .filter(price_list__active=True, price_list__valid_from__lte=at)
            .filter(Q(price_list__valid_to__isnull=True) | Q(price_list__valid_to__gt=at))
            .filter(Q(price_list__channel="") | Q(price_list__channel=channel)))


def _pick(items, qty, customer):
    best = None
    for it in items:
        pl = it.price_list
        if it.min_qty > max(int(qty), 1):
            continue
        if pl.kind == "contract" and (customer is None or pl.customer_id != customer.pk):
            continue
        if pl.kind == "segment" and (customer is None or pl.segment != customer.segment):
            continue
        key = (KIND_ORDER[pl.kind], pl.priority, -it.min_qty)
        if best is None or key < best[0]:
            best = (key, it)
    if best is None:
        return None, None
    return best[1].price, best[1]


def resolve_price(sell_unit, qty=1, customer=None, channel="web", at=None):
    """Documented rule: valid contract price > customer segment price > general price.

    Inside a kind: the price list with the lowest priority number wins; inside a list the highest
    quantity tier whose min_qty <= qty applies. Returns (price, item) or (None, None) if unpriced.
    """
    at = at or timezone.now()
    return _pick(_price_items(at, channel).filter(sell_unit=sell_unit, min_qty__lte=max(int(qty), 1)), qty, customer)


def resolve_prices(sell_units, customer=None, channel="web", at=None):
    """Same rule as resolve_price, for many sell units in one query (listings). Each unit is priced at its min_qty.
    Returns {sell_unit_id: (price, item)}."""
    at = at or timezone.now()
    by_unit = {}
    for it in _price_items(at, channel).filter(sell_unit__in=[su.pk for su in sell_units]):
        by_unit.setdefault(it.sell_unit_id, []).append(it)
    return {su.pk: _pick(by_unit.get(su.pk, []), su.min_qty, customer) for su in sell_units}


def unit_cost_estimate(sku):
    """Cost per base unit used for margin checks: weighted average, else default supplier cost."""
    from apps.inventory.services import avg_cost
    c = avg_cost(sku.company, sku)
    if c:
        return c
    sp = sku.supplier_products.order_by("-is_default", "-valid_from").first()
    return D(sp.unit_cost) if sp else Decimal(0)


def min_allowed_price(sell_unit):
    sku = sell_unit.sku
    margin = D(sku.min_margin if sku.min_margin is not None else get_setting("pricing.default_min_margin", sku.company))
    cost = unit_cost_estimate(sku) * sell_unit.factor
    return min_price_for_margin(cost, margin) if cost else Decimal(0)


def set_price(actor, price_list, sell_unit, price, min_qty=1, compare_at=None):
    require(actor, "pricing.price.edit", company=price_list.company)
    price = q(D(price))
    floor = min_allowed_price(sell_unit)
    exception = None
    if price < floor:
        exception = (MarginException.objects.filter(sku=sell_unit.sku, approved_by__isnull=False, valid_to__gt=timezone.now(),
                                                    min_unit_price__lte=price / sell_unit.factor).order_by("-created_at").first())
        policy = get_setting("pricing.margin_policy", price_list.company)
        if exception is None and policy == "block":
            audit("pricing.below_margin", "SellUnit", sell_unit.pk, actor=actor, outcome="denied",
                  after={"price": price, "min": floor})
            raise BusinessError("below_min_margin", f"Price {price} is below the minimum {floor} for the required margin",
                                f"السعر {price} أقل من الحد الأدنى {floor} للهامش المطلوب",
                                field_errors={"price": [str(floor)]})
    with transaction.atomic():
        item = PriceListItem.objects.filter(price_list=price_list, sell_unit=sell_unit, min_qty=min_qty).first()
        old = item.price if item else None
        if item:
            item.price = price
            item.compare_at_price = compare_at
            item.save()
        else:
            item = PriceListItem.objects.create(price_list=price_list, sell_unit=sell_unit, min_qty=min_qty, price=price,
                                                compare_at_price=compare_at)
        PriceHistory.objects.create(item=item, old_price=old, new_price=price, changed_by=actor, margin_exception=exception)
        audit("pricing.price.set", "PriceListItem", item.pk, actor=actor, company=price_list.company,
              before={"price": old}, after={"price": price, "below_margin": price < floor})
    return item


def request_margin_exception(actor, sku, min_unit_price, reason, valid_to):
    require(actor, "pricing.price.edit", company=sku.company)
    return MarginException.objects.create(sku=sku, min_unit_price=q(min_unit_price), reason=reason, requested_by=actor,
                                          valid_to=valid_to)


def approve_margin_exception(actor, exc):
    require(actor, "pricing.margin.override", company=exc.sku.company)
    require_not_self(actor, exc.requested_by, "pricing.margin.override")
    exc.approved_by = actor
    exc.save(update_fields=["approved_by"])
    audit("pricing.margin_exception.approve", "SKU", exc.sku_id, actor=actor, after={"min_unit_price": exc.min_unit_price})
    return exc


# ---------------- coupons ----------------

def validate_coupons(company, codes, merchandise_subtotal, customer=None, at=None):
    """Returns list of (coupon, discount_amount, free_shipping). Enforces stacking rule (T12):
    more than one coupon is accepted only if every coupon is stackable; otherwise the request is refused."""
    at = at or timezone.now()
    codes = [c.strip() for c in codes if c and c.strip()]  # exact, case-sensitive: "Als" is not "ALS"
    if not codes:
        return []
    if len(set(codes)) != len(codes):
        raise BusinessError("coupon_duplicate", "Coupon entered twice", "تم إدخال الكوبون مرتين")
    coupons = []
    for code in codes:
        c = Coupon.objects.filter(company=company, code=code, active=True).first()
        if c is None or c.valid_from > at or (c.valid_to and c.valid_to <= at):
            raise BusinessError("coupon_invalid", f"Coupon {code} is not valid", f"الكوبون {code} غير صالح")
        if c.max_uses is not None and c.uses_count + c.reserved_count >= c.max_uses:
            raise BusinessError("coupon_exhausted", f"Coupon {code} has been fully used", f"الكوبون {code} مستنفد")
        if merchandise_subtotal < c.min_basket:
            raise BusinessError("coupon_min_basket", f"Coupon {code} requires a basket of {c.min_basket}",
                                f"الكوبون {code} يتطلب سلة بقيمة {c.min_basket}")
        if c.first_order_only and customer is not None and customer.orders.exclude(status__in=["draft", "cancelled"]).exists():
            raise BusinessError("coupon_first_order", "Coupon is for the first order only", "الكوبون للطلب الأول فقط")
        if c.max_uses_per_customer and customer is not None:
            used = CouponRedemption.objects.filter(coupon=c, customer=customer, status__in=["reserved", "consumed"]).count()
            if used >= c.max_uses_per_customer:
                raise BusinessError("coupon_customer_limit", "Coupon usage limit reached", "تم بلوغ حد استخدام الكوبون")
        coupons.append(c)
    if len(coupons) > 1 and not all(c.stackable for c in coupons):
        raise BusinessError("coupon_not_stackable", "These coupons cannot be combined", "لا يمكن الجمع بين هذه الكوبونات")
    coupons.sort(key=lambda c: c.priority)
    result, remaining = [], D(merchandise_subtotal)
    for c in coupons:
        if c.kind == "percent":
            amount = q(remaining * D(c.value) / 100)
        elif c.kind == "amount":
            amount = min(q(c.value), remaining)
        else:
            amount = Decimal(0)
        if c.budget is not None and c.spent + amount > c.budget:
            raise BusinessError("coupon_budget", f"Coupon {c.code} budget exhausted", "ميزانية الكوبون مستنفدة")
        remaining -= amount
        result.append((c, amount, c.kind == "free_shipping"))
    return result


def reserve_coupons(order, applied):
    """Called inside order creation transaction. Row-lock guarantees the last use is taken once (T13)."""
    for c, amount, _free in applied:
        locked = Coupon.objects.select_for_update().get(pk=c.pk)
        if locked.max_uses is not None and locked.uses_count + locked.reserved_count >= locked.max_uses:
            raise BusinessError("coupon_exhausted", f"Coupon {locked.code} has been fully used", f"الكوبون {locked.code} مستنفد",
                                status=409)
        locked.reserved_count += 1
        locked.spent += amount
        locked.save(update_fields=["reserved_count", "spent"])
        CouponRedemption.objects.create(coupon=locked, order=order, customer=order.customer, amount=amount)


def finalize_coupons(order, consume=True):
    for r in CouponRedemption.objects.select_for_update().filter(order=order, status="reserved"):
        c = Coupon.objects.select_for_update().get(pk=r.coupon_id)
        c.reserved_count -= 1
        if consume:
            c.uses_count += 1
        else:
            c.spent -= r.amount
        c.save(update_fields=["reserved_count", "uses_count", "spent"])
        r.status = "consumed" if consume else "released"
        r.save(update_fields=["status"])


def allocate_discount(line_amounts, discount):
    """Pro-rata allocation of an order-level discount across lines; residue goes to the largest line."""
    total = sum(line_amounts, Decimal(0))
    if not discount or not total:
        return [Decimal(0)] * len(line_amounts)
    alloc = [q(a * discount / total) for a in line_amounts]
    residue = discount - sum(alloc, Decimal(0))
    if residue:
        idx = max(range(len(line_amounts)), key=lambda i: line_amounts[i])
        alloc[idx] += residue
    return alloc


def can_see_cost(user, company=None):
    return has_perm(user, "field.cost.view", company=company)


# ---------------- coupon management (admin panel) ----------------

COUPON_CODE_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")


def create_coupon(actor, company, code, kind, value, min_basket="0", max_uses=None, max_uses_per_customer=None,
                  first_order_only=False, valid_to=None, show_in_banner=False):
    """Owner / marketing creates a discount code. Values are checked here, not only in the form."""
    require(actor, "pricing.coupon.manage", company=company)
    code = (code or "").strip()  # kept exactly as typed (small and capital letters)
    if not (3 <= len(code) <= 40) or not set(code) <= COUPON_CODE_CHARS:
        raise BusinessError("coupon_code_format", "Code: 3-40 letters/digits (A-Z, a-z, 0-9, - _)",
                            "الكود: من 3 إلى 40 حرف إنجليزي أو رقم (A-Z، a-z، 0-9، - _)", field_errors={"code": ["format"]})
    if kind not in dict(Coupon.KINDS):
        raise BusinessError("coupon_kind", "Unknown coupon type", "نوع الكوبون غير معروف")
    try:
        value, min_basket = D(value or "0"), D(min_basket or "0")
    except Exception:
        raise BusinessError("coupon_value", "Enter a valid number", "أدخل رقماً صحيحاً") from None
    if kind == "percent" and not (0 < value <= 100):
        raise BusinessError("coupon_value", "Percent must be between 0 and 100", "النسبة لازم تكون بين 0 و 100")
    if kind == "amount" and value <= 0:
        raise BusinessError("coupon_value", "Amount must be more than zero", "المبلغ لازم يكون أكبر من صفر")
    if kind == "free_shipping":
        value = Decimal(0)
    if min_basket < 0:
        raise BusinessError("coupon_value", "Minimum basket cannot be negative", "الحد الأدنى للسلة ما يكون بالسالب")
    if Coupon.objects.filter(company=company, code__iexact=code).exists():
        raise BusinessError("coupon_exists", "This code (or the same letters in another case) already exists",
                            "هذا الكود موجود من قبل (أو نفس الحروف بحالة مختلفة)")
    c = Coupon.objects.create(company=company, code=code, kind=kind, value=q(value), min_basket=q(min_basket),
                              max_uses=max_uses or None, max_uses_per_customer=max_uses_per_customer or None,
                              first_order_only=bool(first_order_only), valid_from=timezone.now(), valid_to=valid_to,
                              active=True, created_by=actor, show_in_banner=bool(show_in_banner))
    if c.show_in_banner:
        Coupon.objects.filter(company=company, show_in_banner=True).exclude(pk=c.pk).update(show_in_banner=False)
    audit("pricing.coupon.create", "Coupon", c.pk, actor=actor, company=company,
          after={"code": code, "kind": kind, "value": str(c.value), "min_basket": str(c.min_basket)})
    return c


def set_coupon_active(actor, coupon, active):
    require(actor, "pricing.coupon.manage", company=coupon.company)
    coupon.active = bool(active)
    coupon.save(update_fields=["active"])
    audit("pricing.coupon.activate" if active else "pricing.coupon.deactivate", "Coupon", coupon.pk, actor=actor,
          company=coupon.company)


def set_coupon_banner(actor, coupon, on):
    """Only one code is advertised in the site's top strip at a time."""
    require(actor, "pricing.coupon.manage", company=coupon.company)
    with transaction.atomic():
        if on:
            Coupon.objects.filter(company=coupon.company, show_in_banner=True).exclude(pk=coupon.pk).update(show_in_banner=False)
        coupon.show_in_banner = bool(on)
        coupon.save(update_fields=["show_in_banner"])
    audit("pricing.coupon.banner_on" if on else "pricing.coupon.banner_off", "Coupon", coupon.pk, actor=actor, company=coupon.company)


def banner_coupon(company, at=None):
    """The code shown in the top strip, only while customers can really use it."""
    at = at or timezone.now()
    c = (Coupon.objects.filter(company=company, show_in_banner=True, active=True, valid_from__lte=at)
         .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=at)).first())
    if c is None or (c.max_uses is not None and c.uses_count + c.reserved_count >= c.max_uses):
        return None
    if c.budget is not None and c.spent >= c.budget:
        return None
    return c
