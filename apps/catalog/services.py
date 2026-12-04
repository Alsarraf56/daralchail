"""Catalog read model for storefront and public API (published products, public prices only)."""
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.inventory.services import available_all
from apps.pricing.services import resolve_price, resolve_prices

from .models import Category, Product
from .search import expand, normalize


def published(company):
    now = timezone.now()
    return (Product.objects.filter(company=company, category__restricted=False, category__active=True)
            .filter(Q(status="active") | Q(status="scheduled", publish_at__lte=now)).select_related("brand"))


def _query(company, q="", category=None, brand=None, made_in_kuwait=False, unit=None, origin=None, sort="relevance",
           min_price=None, max_price=None, in_stock=False):
    """All filters and sorts run in SQL on the listing projection (price_from / in_stock)."""
    qs = published(company).select_related("brand", "category").prefetch_related("skus__sell_units", "media")
    if category:
        qs = qs.filter(category_id__in=category.descendant_ids())
    if brand:
        qs = qs.filter(brand_id=brand)
    if made_in_kuwait:
        qs = qs.filter(brand__made_in_kuwait=True)
    if origin:
        qs = qs.filter(origin_country=origin.upper()[:2])
    if unit in ("pack", "carton"):
        qs = qs.filter(skus__sell_units__unit=unit, skus__sell_units__sellable=True).distinct()
    if min_price is not None:
        qs = qs.filter(price_from__gte=Decimal(str(min_price)))
    if max_price is not None:
        qs = qs.filter(price_from__lte=Decimal(str(max_price)))
    if in_stock:
        qs = qs.filter(in_stock=True)
    qs = qs.filter(price_from__isnull=False)
    for token in normalize(q).split()[:8]:
        cond = Q()
        for alt in expand(token):
            cond |= Q(search_text__icontains=alt)
        qs = qs.filter(cond)
    order = {"new": ("-created_at", "id"), "name": ("name_ar", "id"), "price_asc": ("price_from", "id"),
             "price_desc": ("-price_from", "id")}.get(sort, ("-in_stock", "-updated_at", "id"))
    return qs.order_by(*order)


def search_page(company, page=1, size=24, **kw):
    """Paginated search: one page of cards is built per request regardless of catalogue size."""
    qs = _query(company, **kw)
    total = qs.count()
    cards_ = cards(qs[(page - 1) * size: page * size])
    return [c for c in cards_ if c["price"] is not None], total


def search(company, limit=200, **kw):
    found, _ = search_page(company, page=1, size=limit, **kw)
    return found


def cards(products, customer=None, listing=True):
    """Cards for many products with one price query (listings, carousels)."""
    products = list(products)
    units = [u for p in products for s in p.skus.all() if s.active for u in s.sell_units.all() if u.sellable]
    prices = resolve_prices(units, customer)
    return [card(p, customer, listing, prices) for p in products]


def card(p, customer=None, listing=False, prices=None):
    """Public product card. NEVER contains cost, margin or supplier data (UX-01).
    listing=True uses the stock projection (refreshed after every stock change); the product page and the
    checkout quote always use live availability."""
    sku = next((s for s in p.skus.all() if s.active), None)
    if sku is None:
        return {"product": p, "price": None}
    units = []
    for su in sorted([u for u in sku.sell_units.all() if u.sellable], key=lambda u: u.factor):
        price, item = prices[su.pk] if prices is not None else resolve_price(su, su.min_qty, customer)
        if price is None:
            continue
        units.append({"id": su.pk, "unit": su.unit, "factor": su.factor, "price": price,
                      "unit_price": (price / su.factor).quantize(Decimal("0.001")),
                      "compare_at": item.compare_at_price if item and item.compare_at_price and item.compare_at_price > price else None})
    base = units[0] if units else None
    stock = (6 if p.in_stock else 0) if listing else available_all(sku)
    media = list(p.media.all())
    return {"product": p, "sku": sku, "units": units, "price": base["price"] if base else None,
            "unit_price": base["unit_price"] if base else None, "in_stock": stock > 0, "low_stock": 0 < stock <= 5,
            "image": (media[0].image.url if media and media[0].image else (media[0].image_url if media else "")),
            "alt_ar": media[0].alt_ar if media else p.name_ar, "alt_en": media[0].alt_en if media else p.name_en}


def card_json(c, lang="ar"):
    p = c["product"]
    return {"id": str(p.public_id), "slug": p.slug, "name_ar": p.name_ar, "name_en": p.name_en,
            "brand": p.brand.name_en if p.brand else None, "category": p.category.slug, "image": c.get("image"),
            "price": str(c["price"]) if c["price"] is not None else None, "unit_price": str(c.get("unit_price") or ""),
            "in_stock": c.get("in_stock"), "low_stock": c.get("low_stock"),
            "units": [{"sell_unit_id": u["id"], "unit": u["unit"], "factor": u["factor"], "price": str(u["price"]),
                       "unit_price": str(u["unit_price"]), "compare_at": str(u["compare_at"]) if u["compare_at"] else None}
                      for u in c.get("units", [])]}


def category_tree(company):
    cats = list(Category.objects.filter(company=company, active=True, restricted=False).order_by("sort", "id"))
    children = {}
    for c in cats:
        children.setdefault(c.parent_id, []).append(c)
    return [{"cat": c, "children": children.get(c.id, [])} for c in children.get(None, [])]
