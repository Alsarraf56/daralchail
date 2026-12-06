"""Server-rendered storefront (STO-01..10). Arabic RTL at /ar/, English LTR at /en/.
Every price, discount, tax and availability figure comes from the server-side quote; forms post only ids and quantities."""
import math
import uuid

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.http import Http404, HttpResponse, HttpResponsePermanentRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.catalog import services as catalog
from apps.catalog.models import Category, SlugRedirect
from apps.cms.models import Page, Redirect
from apps.cms.services import visible_blocks
from apps.core.errors import BusinessError
from apps.core.i18n import tr
from apps.core.services import audit, default_company, get_setting
from apps.iam import codes
from apps.iam.models import User
from apps.payments import services as pay
from apps.payments.models import PaymentAttempt
from apps.payments.providers import SandboxProvider
from apps.returns import services as ret
from apps.sales import services as sales
from apps.sales.models import Address, Cart, CartLine, Customer, Invoice, Order
from apps.shipping import services as ship
from apps.shipping.models import DeliveryZone

from .models import Favourite

PAGE_SIZE = 24
SORTS = ["relevance", "price_asc", "price_desc", "new", "name"]


def _company():
    return default_company()


def _customer(request):
    return getattr(request.user, "customer", None) if request.user.is_authenticated else None


def _cart(request, create=False):
    company = _company()
    token = request.session.get("cart_token")
    cart = Cart.objects.filter(token=token, company=company).first() if token else None
    if cart is None and create:
        cart = Cart.objects.create(company=company, customer=_customer(request))
        request.session["cart_token"] = str(cart.token)
    return cart


def _cart_count(request):
    cart = _cart(request)
    return cart.lines.aggregate(n=Sum("qty"))["n"] or 0 if cart else 0


def _zone(request):
    zid = request.session.get("zone_id")
    return DeliveryZone.objects.filter(pk=zid, company=_company(), active=True).first() if zid else None


GOVERNORATE_ORDER = ["Capital", "Hawalli", "Farwaniya", "Mubarak Al-Kabeer", "Ahmadi", "Jahra"]


def _zones(lang):
    """Active zones grouped by governorate (fixed order), areas sorted alphabetically in the page language."""
    zs = list(DeliveryZone.objects.filter(company=_company(), active=True))
    rank = {g: i for i, g in enumerate(GOVERNORATE_ORDER)}
    return sorted(zs, key=lambda z: (rank.get(z.governorate_en, 99), z.governorate_en,
                                     z.area_ar if lang == "ar" else z.area_en.lower()))


FAV_MAX = 200


def _fav_ids(request):
    """Product ids the visitor saved. A guest's session list moves into their account the first time they are signed in."""
    if hasattr(request, "_fav_ids"):
        return request._fav_ids
    cust, ses = _customer(request), request.session.get("favs") or []
    if cust is None:
        ids = set(ses)
    else:
        if ses:
            have = Favourite.objects.filter(customer=cust).count()
            valid = list(catalog.published(_company()).filter(pk__in=ses).values_list("pk", flat=True))[:max(FAV_MAX - have, 0)]
            Favourite.objects.bulk_create([Favourite(customer=cust, product_id=pid) for pid in valid], ignore_conflicts=True)
            request.session.pop("favs", None)
        ids = set(Favourite.objects.filter(customer=cust).values_list("product_id", flat=True))
    request._fav_ids = ids
    return ids


def ctx(request, **kw):
    company = _company()
    footer_pages = Page.objects.filter(company=company, show_in_footer=True).order_by("id")
    base = {"tree": catalog.category_tree(company), "cart_count": _cart_count(request), "footer_pages": footer_pages,
            "current_zone": _zone(request), "company": company, "fav_ids": _fav_ids(request), "sandbox": "sandbox" in pay.enabled_methods(company),
            "path_no_lang": "/" + "/".join(request.path.strip("/").split("/")[1:]) + ("/" if request.path.endswith("/") and request.path.strip("/").count("/") else "")}
    base["toast"] = request.session.pop("toast", "") if hasattr(request, "session") else ""
    base["promo"] = _promo(company, getattr(request, "lang", None) or (request.path.split("/")[1] if request.path.count("/") > 1 else "ar"))
    base.update(kw)
    return base


def _promo(company, lang):
    """Top-strip text for the advertised discount code (built from the code's real terms, nothing invented)."""
    from apps.pricing.services import banner_coupon
    c = banner_coupon(company)
    if c is None:
        return None
    ar = lang == "ar"
    v = f"{c.value.normalize():f}"
    if c.kind == "percent":
        offer = f"خصم {v}%" if ar else f"{v}% off"
    elif c.kind == "amount":
        offer = f"خصم {c.value} د.ك" if ar else f"{c.value} KWD off"
    else:
        offer = "توصيل مجاني" if ar else "free delivery"
    terms = []
    if c.min_basket > 0:
        terms.append(f"للطلبات من {c.min_basket} د.ك" if ar else f"on orders from {c.min_basket} KWD")
    if c.first_order_only:
        terms.append("لأول طلب" if ar else "first order only")
    if c.valid_to:
        d = timezone.localtime(c.valid_to)
        terms.append(f"حتى {d.day}/{d.month}" if ar else f"until {d.day}/{d.month}")
    return {"code": c.code, "offer": offer, "terms": " · ".join(terms)}


RECENT_MAX = 12


def _remember_view(request, pid):
    seen = [x for x in request.session.get("recent") or [] if x != pid]
    request.session["recent"] = [pid] + seen[:RECENT_MAX - 1]


def _recent_cards(request, exclude=None, limit=8):
    ids = [x for x in request.session.get("recent") or [] if x != exclude][:limit]
    if not ids:
        return []
    prods = {p.pk: p for p in catalog.published(_company()).filter(pk__in=ids).prefetch_related("skus__sell_units", "media")}
    return [c for c in catalog.cards([prods[i] for i in ids if i in prods], _customer(request)) if c["price"] is not None]


def _lang_link(lang, link):
    if not link:
        return f"/{lang}/"
    if link.startswith("/ar/") or link.startswith("/en/"):
        return link
    return f"/{lang}{link}"


def _prep_blocks(blocks, lang):
    for b in blocks:
        if "link" in b:
            b["href"] = _lang_link(lang, b["link"])
        for it in b.get("items", []) or []:
            if "link" in it:
                it["href"] = _lang_link(lang, it["link"])
    return blocks


def root(request):
    lang = request.COOKIES.get("dac_lang")
    if lang not in ("ar", "en"):  # no saved choice: follow the browser, English unless it prefers Arabic
        lang = "ar" if request.META.get("HTTP_ACCEPT_LANGUAGE", "").lower().startswith("ar") else "en"
    return redirect(f"/{lang}/")


# ---------------- catalogue ----------------

def _bestsellers(company, limit=8):
    from apps.sales.models import OrderLine
    ids = list(OrderLine.objects.filter(order__company=company, order__status__in=["confirmed", "processing", "completed"])
               .values("sku__product").annotate(n=Sum("qty_base")).order_by("-n").values_list("sku__product", flat=True)[:limit])
    prods = {p.pk: p for p in catalog.published(company).filter(pk__in=ids).prefetch_related("skus__sell_units", "media")}
    cards = catalog.cards([prods[i] for i in ids if i in prods])
    if len(cards) < limit:  # not enough sales history yet: fill with featured products, never invented numbers
        extra = catalog.published(company).exclude(pk__in=ids).order_by("id").prefetch_related("skus__sell_units", "media")[:limit - len(cards)]
        cards += catalog.cards(extra)
    return [c for c in cards if c["price"] is not None]


# Packshots without a backdrop for the 3D hero stage (written by scripts/gen_product_art.py).
HERO_CUTS = [f"/static/img/p/cut/{n}.svg" for n in (
    "liquid-detergent-naqaa", "facial-tissues-sana", "dishwashing-liquid-daralbait", "shampoo-for-normal-hair-khaleej")]


# Shown until the owner publishes a home page in the CMS: real categories and products only, no marketing claims.
DEFAULT_HOME_BLOCKS = [
    {"type": "hero", "default": True, "title_ar": "تسوّق أساسيات بيتك", "title_en": "Shop your home essentials",
     "cta_ar": "تسوّق الحين", "cta_en": "Shop now", "link": "/search/"},
    {"type": "category_grid"},
    {"type": "product_carousel", "source": "new", "title_ar": "وصل حديثاً", "title_en": "New arrivals", "limit": 8},
    {"type": "product_carousel", "source": "bestsellers", "title_ar": "الأكثر مبيعاً", "title_en": "Best sellers", "limit": 8},
]
SOON_PAGE_BLOCKS = [{"type": "text", "text_ar": "سيتم إضافة محتوى هذه الصفحة قريباً.", "text_en": "This page will be updated soon."}]
PENDING_PAGE_BLOCKS = [{"type": "text", "text_ar": "محتوى هذه الصفحة بانتظار الاعتماد.", "text_en": "This page's content is pending approval."}]


def home(request, lang):
    company = _company()
    page = Page.objects.filter(company=company, slug="home").first()
    import copy
    blocks = _prep_blocks((visible_blocks(page, lang) if page else []) or copy.deepcopy(DEFAULT_HOME_BLOCKS), lang)
    for b in blocks:
        if b.get("default") and b["type"] == "hero":  # subtitle = the store's real top categories, nothing invented
            names = [getattr(n["cat"], f"name_{lang}") for n in catalog.category_tree(company)][:4]
            b["subtitle_ar"] = b["subtitle_en"] = "، ".join(names) if lang == "ar" else ", ".join(names)
    for b in blocks:
        if b["type"] == "product_carousel":
            limit = min(int(b.get("limit", 8)), 16)
            if b.get("source") == "new":
                qs = catalog.published(company).order_by("-created_at").prefetch_related("skus__sell_units", "media")[:limit]
                b["cards"] = [c for c in catalog.cards(qs) if c["price"] is not None]
            else:
                b["cards"] = _bestsellers(company, limit)
    chips = [it.get(f"title_{lang}") or "" for b in blocks if b["type"] == "info_strip" for it in b.get("items", [])][:2]
    return render(request, "store/home.html", ctx(request, blocks=blocks, title=tr("title_home", lang), recent=_recent_cards(request),
                                                  hero_cuts=HERO_CUTS, hero_chips=[c for c in chips if c]))


def _listing(request, lang, category=None, title="", extra_filters=None, template="store/listing.html"):
    company = _company()
    g = request.GET
    try:
        page = max(int(g.get("page", 1)), 1)
        min_price = g.get("min_price") or None
        max_price = g.get("max_price") or None
        if min_price is not None:
            float(min_price)
        if max_price is not None:
            float(max_price)
    except ValueError:
        raise Http404
    sort = g.get("sort") if g.get("sort") in SORTS else "relevance"
    q = g.get("q", "")[:100]
    kw = dict(q=q, category=category, made_in_kuwait=g.get("made_in_kuwait") == "1", unit=g.get("unit") or None,
              min_price=min_price, max_price=max_price, in_stock=g.get("in_stock") == "1", sort=sort)
    kw.update(extra_filters or {})
    cards, total = catalog.search_page(company, page=page, size=PAGE_SIZE, **kw)
    pages = max(math.ceil(total / PAGE_SIZE), 1)
    qs_no_page = "&".join(f"{k}={v}" for k, v in g.items() if k != "page")
    return render(request, template, ctx(request, cards=cards, total=total, page=page, pages=pages, category=category, q=q,
                                         sort=sort, title=title, qs_no_page=qs_no_page, f=g))


def category(request, lang, slug):
    cat = Category.objects.filter(company=_company(), slug=slug, active=True, restricted=False).first()
    if cat is None:
        raise Http404
    return _listing(request, lang, category=cat, title=getattr(cat, f"name_{lang}"))


def search(request, lang):
    q = request.GET.get("q", "")[:100]
    return _listing(request, lang, title=tr("results_for", lang, q=q) if q else tr("all_products", lang))


def offers(request, lang):
    """Products with an active compare-at price (real, recorded discount — never a fabricated 'was' price)."""
    from apps.pricing.models import PriceListItem
    now = timezone.now()
    ids = set(PriceListItem.objects.filter(price_list__company=_company(), compare_at_price__isnull=False, price_list__active=True,
                                           price_list__valid_from__lte=now)
              .values_list("sell_unit__sku__product_id", flat=True))
    cards = [c for c in catalog.cards(catalog.published(_company()).filter(pk__in=ids).prefetch_related("skus__sell_units", "media")) if c["price"] is not None
             and any(u["compare_at"] for u in c["units"])]
    return render(request, "store/listing.html", ctx(request, cards=cards, total=len(cards), page=1, pages=1, title=tr("offers_title", lang),
                                                     empty_text=tr("no_offers", lang), hide_filters=True, f=request.GET))


def bundles(request, lang):
    return render(request, "store/simple.html", ctx(request, title=tr("bundles_coming", lang), body=tr("bundles_coming", lang)))


def product(request, lang, slug):
    company = _company()
    p = catalog.published(company).filter(slug=slug).select_related("brand", "category").prefetch_related(
        "skus__sell_units", "media", "alternatives", "complements").first()
    if p is None:
        r = SlugRedirect.objects.filter(company=company, old_slug=slug).select_related("product").first()
        if r:
            return HttpResponsePermanentRedirect(f"/{lang}/p/{r.product.slug}/")
        raise Http404
    c = catalog.card(p, _customer(request))
    for u in c["units"]:
        base = c["units"][0]["unit_price"] if c["units"] else None
        u["save_pct"] = int((1 - u["unit_price"] / base) * 100) if base and u["unit_price"] < base else 0
    alts = [x for x in (catalog.card(a) for a in p.alternatives.all()[:4]) if x["price"] is not None]
    comps = [x for x in (catalog.card(a) for a in p.complements.all()[:4]) if x["price"] is not None]
    reviews = p.reviews.filter(approved=True).order_by("-created_at")[:10]
    barcodes = [u.barcode for u in c["sku"].sell_units.all() if u.barcode] if c.get("sku") else []
    recent = _recent_cards(request, exclude=p.pk, limit=4)
    _remember_view(request, p.pk)
    return render(request, "store/product.html", ctx(request, c=c, p=p, alts=alts, comps=comps, reviews=reviews, barcodes=barcodes, recent=recent,
                                                     title=getattr(p, f"seo_title_{lang}") or getattr(p, f"name_{lang}"),
                                                     meta_desc=getattr(p, f"seo_desc_{lang}") or getattr(p, f"short_desc_{lang}")))


# ---------------- cart ----------------

def _quote(request, cart, zone=None, strict=False):
    items = [(l.sell_unit_id, l.qty) for l in cart.lines.all()] if cart else []
    if not items:
        return None, None
    try:
        return sales.build_quote(_company(), items, _customer(request), zone, cart.coupon_codes, strict=strict), None
    except BusinessError as exc:
        if exc.code.startswith("coupon"):
            cart.coupon_codes = []
            cart.save(update_fields=["coupon_codes"])
        # Cart page (non-strict): keep showing the lines and explain the problem instead of an "empty cart".
        # Below the minimum order with a zone chosen, quote without the delivery fee and show the minimum.
        retry_zone = None if (exc.code == "below_min_order" and not strict) else zone
        try:
            return sales.build_quote(_company(), items, _customer(request), retry_zone, cart.coupon_codes, strict=strict), exc
        except BusinessError as exc2:
            return None, exc2


def _free_delivery(company, quote, zone):
    """Progress to free delivery, computed from the owner's own shipping tiers (shown only if a free tier exists)."""
    if not quote or (zone is not None and not zone.free_shipping_allowed):
        return None
    from decimal import Decimal
    free = [Decimal(str(t["from"])) for t in get_setting("shipping.tiers", company) or [] if Decimal(str(t["fee"])) == 0]
    if not free:
        return None
    goal, have = min(free), quote["net_merchandise"]
    if goal <= 0:
        return None
    return {"goal": goal, "left": max(goal - have, Decimal("0")), "reached": have >= goal,
            "pct": min(int(have * 100 / goal), 100)}


def cart_view(request, lang):
    cart = _cart(request)
    quote, error = _quote(request, cart, _zone(request))
    zones = _zones(lang)
    return render(request, "store/cart.html", ctx(request, cart=cart, quote=quote, error=error, zones=zones, title=tr("cart", lang),
                                                  free=_free_delivery(_company(), quote, _zone(request)),
                                                  flash=request.session.pop("flash", "")))


@require_POST
def cart_add(request, lang):
    cart = _cart(request, create=True)
    try:
        su_id, qty = int(request.POST.get("sell_unit_id")), max(int(request.POST.get("qty", 1)), 1)
        sales._sellable_unit(cart.company, su_id, timezone.now())
    except (TypeError, ValueError):
        raise Http404
    except BusinessError as exc:
        request.session["flash"] = exc.message_ar if lang == "ar" else exc.message_en
        return redirect(request.POST.get("next") or f"/{lang}/cart/")
    _add_line(cart, su_id, qty)
    cart.save()
    request.session["toast"] = tr("added_to_cart", lang)
    nxt = request.POST.get("next", "")
    return redirect(nxt if nxt.startswith(f"/{lang}/") and not nxt.startswith("//") else f"/{lang}/cart/")


def _add_line(cart, su_id, qty):
    with transaction.atomic():
        line = CartLine.objects.select_for_update().filter(cart=cart, sell_unit_id=su_id).first()
        if line:
            line.qty = min(line.qty + qty, 999)
            line.save(update_fields=["qty"])
        else:
            CartLine.objects.create(cart=cart, sell_unit_id=su_id, qty=min(qty, 999))


# ---------------- favourites ----------------

def _safe_next(request, lang, default):
    nxt = request.POST.get("next", "")
    return nxt if nxt.startswith(f"/{lang}/") and not nxt.startswith("//") else default


@require_POST
def fav_toggle(request, lang):
    try:
        pid = int(request.POST.get("product_id"))
    except (TypeError, ValueError):
        raise Http404
    if not catalog.published(_company()).filter(pk=pid).exists():
        raise Http404
    ids, cust = _fav_ids(request), _customer(request)
    on = pid not in ids
    if on and len(ids) >= FAV_MAX:
        on = False
    elif cust is not None:
        if on:
            Favourite.objects.get_or_create(customer=cust, product_id=pid)
        else:
            Favourite.objects.filter(customer=cust, product_id=pid).delete()
    else:
        favs = [x for x in request.session.get("favs") or [] if x != pid]
        request.session["favs"] = ([pid] + favs) if on else favs
    if on:
        ids.add(pid)
    else:
        ids.discard(pid)
    if request.headers.get("Accept", "").startswith("application/json"):
        return JsonResponse({"on": on, "count": len(ids), "label": tr("fav_remove" if on else "fav_add", lang)})
    return redirect(_safe_next(request, lang, f"/{lang}/favourites/"))


def favourites(request, lang):
    ids, cust = _fav_ids(request), _customer(request)
    if cust is not None:
        order = list(Favourite.objects.filter(customer=cust).order_by("-created_at").values_list("product_id", flat=True))
    else:
        order = list(request.session.get("favs") or [])
    prods = {p.pk: p for p in catalog.published(_company()).filter(pk__in=ids).select_related("brand", "category")
             .prefetch_related("skus__sell_units", "media")}
    cards = [c for c in catalog.cards([prods[i] for i in order if i in prods], cust)]
    return render(request, "store/favourites.html", ctx(request, cards=cards, title=tr("favourites", lang),
                                                        guest=cust is None))


@require_POST
def cart_update(request, lang):
    cart = _cart(request)
    if cart is None:
        return redirect(f"/{lang}/cart/")
    step_pk, step = None, 0
    try:
        sp, sv = (request.POST.get("step") or "").split(":")
        step_pk, step = int(sp), (1 if sv == "+" else -1 if sv == "-" else 0)
    except ValueError:
        pass
    for line in cart.lines.all():
        if request.POST.get(f"remove_{line.pk}"):
            line.delete()
            continue
        try:
            qty = int(request.POST.get(f"qty_{line.pk}", line.qty))
        except ValueError:
            continue
        if line.pk == step_pk:
            qty += step
        if qty <= 0:
            line.delete()
        elif qty != line.qty:
            line.qty = min(qty, 999)
            line.save(update_fields=["qty"])
    if "zone_id" in request.POST:
        z = DeliveryZone.objects.filter(pk=request.POST.get("zone_id") or 0, company=cart.company, active=True).first()
        request.session["zone_id"] = z.pk if z else None
    code = request.POST.get("coupon", "").strip()[:40]
    if code:
        cart.coupon_codes = list(dict.fromkeys(cart.coupon_codes + [code]))[:3]
    if request.POST.get("clear_coupons"):
        cart.coupon_codes = []
    cart.save()
    return redirect(f"/{lang}/cart/")


# ---------------- checkout ----------------

ADDRESS_FIELDS = ("block", "street", "avenue", "building", "floor", "apartment", "notes")


def checkout(request, lang):
    cart = _cart(request)
    if cart is None or not cart.lines.exists():
        return redirect(f"/{lang}/cart/")
    company = _company()
    zones = _zones(lang)
    errors, data = {}, {}
    cust = _customer(request)
    saved = list(cust.addresses.select_related("zone").order_by("-is_default", "id")) if cust else []
    if cust:
        data = {"name": cust.name, "phone": cust.phone, "email": cust.email}
        pick = next((a for a in saved if str(a.pk) == request.GET.get("address")), saved[0] if saved else None)
        if pick:
            data.update({k: getattr(pick, k) for k in ADDRESS_FIELDS})
            data["zone_id"] = str(pick.zone_id)
    if request.method == "POST":
        data = {k: request.POST.get(k, "").strip()[:150] for k in ("name", "phone", "email", "zone_id", "slot_id", *ADDRESS_FIELDS)}
        for f in ("name", "phone", "zone_id", "block", "street", "building"):
            if not data.get(f):
                errors[f] = tr("required", lang)
        if not request.POST.get("terms"):
            errors["terms"] = tr("required", lang)
        methods = pay.enabled_methods(company)
        method = request.POST.get("pay_method") or (methods[0] if methods else "")
        if method not in methods:
            errors["pay_method"] = tr("required", lang)
        zone = DeliveryZone.objects.filter(pk=data.get("zone_id") or 0, company=company, active=True).first() if data.get("zone_id", "").isdigit() else None
        if data.get("zone_id") and zone is None:
            errors["zone_id"] = tr("required", lang)
        if not errors:
            request.session["zone_id"] = zone.pk
            contact = {"name": data["name"], "phone": data["phone"], "email": data.get("email", "")}
            address = {k: data.get(k, "") for k in ADDRESS_FIELDS}
            address.update({"country": "KW", "zone_id": zone.pk, "governorate_ar": zone.governorate_ar, "governorate_en": zone.governorate_en,
                            "area_ar": zone.area_ar, "area_en": zone.area_en})
            key = request.POST.get("idem") or uuid.uuid4().hex  # one key per rendered form: double submit → same order
            try:
                order = sales.place_order(company, [(l.sell_unit_id, l.qty) for l in cart.lines.all()], contact, address, zone, key,
                                          customer=cust, slot_id=data.get("slot_id") or None, coupon_codes=cart.coupon_codes,
                                          channel="web", terms_accepted=True, terms_version="pending-approval")
            except BusinessError as exc:
                errors["form"] = exc.message_ar if lang == "ar" else exc.message_en
            else:
                if request.POST.get("marketing"):  # separate, optional consent (STO-10)
                    if cust and not cust.marketing_consent:
                        cust.marketing_consent, cust.marketing_consent_at = True, timezone.now()
                        cust.save(update_fields=["marketing_consent", "marketing_consent_at"])
                    audit("marketing.consent", "Order", order.pk, company=company, after={"channel": "web", "phone": "masked"})
                if cust and request.POST.get("save_address") and cust.addresses.count() < 10:
                    exists = cust.addresses.filter(zone=zone, block=address["block"], street=address["street"],
                                                   building=address["building"]).exists()
                    if not exists:
                        Address.objects.create(customer=cust, zone=zone, is_default=not saved,
                                               **{k: (address.get(k) or "")[:ADDRESS_LIMITS[k]] for k in ADDRESS_FIELDS})
                cart.lines.all().delete()
                cart.coupon_codes = []
                cart.save()
                request.session.setdefault("my_orders", [])
                request.session["my_orders"] = (request.session["my_orders"] + [str(order.public_id)])[-20:]
                try:
                    attempt = pay.start_payment(order, method, idempotency_key=f"web:{key}", ctx=_pay_ctx(request, lang, order))
                except BusinessError as exc:
                    request.session["flash"] = exc.message_ar if lang == "ar" else exc.message_en
                    return redirect(f"/{lang}/order/{order.public_id}/?token={order.access_token}")
                return redirect(_pay_redirect(attempt, lang, order))
    zone = DeliveryZone.objects.filter(pk=data.get("zone_id") or request.session.get("zone_id") or 0, company=company).first() \
        if str(data.get("zone_id") or request.session.get("zone_id") or "").isdigit() else None
    quote, qerr = _quote(request, cart, zone, strict=bool(zone))
    if qerr and "form" not in errors:
        errors["form"] = qerr.message_ar if lang == "ar" else qerr.message_en
    slots = ship.available_slots(company)
    return render(request, "store/checkout.html", ctx(request, cart=cart, quote=quote, zones=zones, slots=slots, errors=errors, data=data,
                                                      saved_addresses=saved, pay_methods=_pay_methods(company, lang),
                                                      pay_method=request.POST.get("pay_method", ""),
                                                      zone=zone, idem=uuid.uuid4().hex, title=tr("checkout", lang),
                                                      min_order=get_setting("shipping.min_order", company)))


def _pay_methods(company, lang):
    from apps.payments.providers import PROVIDERS
    return [(c, PROVIDERS[c].name_ar if lang == "ar" else PROVIDERS[c].name_en) for c in pay.enabled_methods(company)]


def _pay_ctx(request, lang, order):
    """Absolute URLs the gateway sends the customer / its notifications back to."""
    return {"lang": lang,
            "return_url": request.build_absolute_uri(f"/{lang}/order/{order.public_id}/paid/?token={order.access_token}"),
            "base_url": request.build_absolute_uri("/")}


def _pay_redirect(attempt, lang, order):
    if attempt.provider == "sandbox":
        return attempt.redirect_url + f"&lang={lang}"
    if attempt.provider == "cod":
        return f"/{lang}/order/{order.public_id}/?token={order.access_token}"
    return attempt.redirect_url


def _order_access(request, public_id):
    try:
        o = Order.objects.get(public_id=public_id, company=_company())
    except (Order.DoesNotExist, ValueError):
        raise Http404
    cust = _customer(request)
    token = request.GET.get("token") or request.POST.get("token")
    if (cust and o.customer_id == cust.pk) or (token and token == str(o.access_token)) or str(o.public_id) in request.session.get("my_orders", []):
        return o
    raise Http404  # no existence leak


def order_view(request, lang, public_id):
    o = _order_access(request, public_id)
    if o.payment_status == "pending":
        pay.reconcile_order(o)  # T06: verify with the provider, never trust the return page alone
        o.refresh_from_db()
    returnable = []
    for inv_ in o.invoices.filter(status="posted"):
        for il in inv_.lines.all():
            if il.qty_base - il.returned_qty_base - il.pending_return_qty_base > 0:
                returnable.append((inv_, il))
    is_cod = o.status != "cancelled" and o.payment_status == "pending" and \
        o.payment_attempts.filter(provider="cod", status="pending").exists()
    return render(request, "store/order.html", ctx(request, o=o, title=f"{tr('order', lang)} {o.number}", returnable=returnable,
                                                   is_cod=is_cod, pay_methods=_pay_methods(o.company, lang),
                                                   track=order_tracking(o, lang),
                                                   token=request.GET.get("token", ""), flash=request.session.pop("flash", "")))


@require_POST
def order_retry_payment(request, lang, public_id):
    o = _order_access(request, public_id)
    methods = pay.enabled_methods(o.company)
    last = o.payment_attempts.order_by("-created_at").values_list("provider", flat=True).first()
    method = request.POST.get("pay_method") or (last if last in methods and last != "cod" else None)
    try:
        attempt = pay.start_payment(o, method, idempotency_key=f"retry:{request.POST.get('idem') or uuid.uuid4().hex}",
                                    ctx=_pay_ctx(request, lang, o))
    except BusinessError as exc:
        request.session["flash"] = exc.message_ar if lang == "ar" else exc.message_en
        return redirect(f"/{lang}/order/{o.public_id}/?token={o.access_token}")
    return redirect(_pay_redirect(attempt, lang, o))


def order_paid_return(request, lang, public_id):
    """The customer is back from the payment page. Never trusted: we ask the provider, then show the order."""
    o = _order_access(request, public_id)
    for a in o.payment_attempts.filter(status__in=["pending", "created"]).exclude(provider="cod").order_by("-created_at")[:3]:
        pay.record_return(a, request.GET)
    return redirect(f"/{lang}/order/{o.public_id}/?token={o.access_token}")


@require_POST
def order_return(request, lang, public_id):
    o = _order_access(request, public_id)
    if not request.user.is_authenticated or not o.customer or o.customer.user_id != request.user.pk:
        request.session["flash"] = tr("login", lang)
        return redirect(f"/{lang}/account/login/?next=/{lang}/order/{o.public_id}/")
    lines, invoice = [], None
    for inv_ in o.invoices.filter(status="posted"):
        for il in inv_.lines.all():
            try:
                qty = int(request.POST.get(f"ret_{il.pk}", 0) or 0)
            except ValueError:
                qty = 0
            if qty > 0:
                invoice = invoice or inv_
                if inv_ == invoice:
                    lines.append((il, qty * il.factor))
    if not lines:
        return redirect(f"/{lang}/order/{o.public_id}/")
    try:
        rr = ret.request_return(request.user, invoice, lines, request.POST.get("reason", "")[:300])
        request.session["flash"] = tr("return_submitted", lang, n=rr.number)
    except BusinessError as exc:
        request.session["flash"] = exc.message_ar if lang == "ar" else exc.message_en
    return redirect(f"/{lang}/order/{o.public_id}/")


def invoice_pdf(request, lang, number):
    inv_ = get_object_or_404(Invoice, company=_company(), number=number, status__in=["posted", "credited"])
    _order_access(request, inv_.order.public_id)
    from apps.sales.pdf import invoice_pdf as render_pdf
    resp = HttpResponse(render_pdf(inv_, lang), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{inv_.number}.pdf"'
    return resp


# ---------------- sandbox gateway (clearly labelled; disabled outside sandbox mode) ----------------

def sandbox_gateway(request, ref):
    if not SandboxProvider.configured():  # never in production
        raise Http404
    lang = request.GET.get("lang") if request.GET.get("lang") in ("ar", "en") else "ar"
    request.lang = lang
    attempt = get_object_or_404(PaymentAttempt, provider="sandbox", provider_ref=ref)
    back = f"/{lang}/order/{attempt.order.public_id}/?token={attempt.order.access_token}"
    if request.method == "POST":
        outcome = "captured" if request.POST.get("outcome") == "captured" else "failed"
        body, headers = SandboxProvider().simulate_customer_payment(ref, outcome)
        pay.handle_webhook("sandbox", body, headers)  # the simulated provider notifies us server-to-server
        return redirect(back)
    return render(request, "store/sandbox_gateway.html", {"attempt": attempt, "lang": lang, "dir": "rtl" if lang == "ar" else "ltr",
                                                          "back": back})


# ---------------- account ----------------

def _rate_ok(request, name, limit=20, window=600):
    """Per-IP limit for code / reset forms (on top of the per-account limits in iam.codes)."""
    from django.core.cache import cache
    key = f"rl:{name}:{request.META.get('REMOTE_ADDR', '')}"
    n = cache.get(key, 0)
    if n >= limit:
        return False
    cache.set(key, n + 1, window)
    return True


def _start_verification(request, user, email, lang):
    request.session["verify_uid"] = user.pk
    codes.send_code(user, "verify", email, lang)


def account_login(request, lang):
    error = ""
    nxt = request.GET.get("next") or request.POST.get("next") or f"/{lang}/account/"
    if not nxt.startswith("/") or nxt.startswith("//"):
        nxt = f"/{lang}/account/"
    if request.method == "POST":
        ident = request.POST.get("username", "").strip()[:150]
        pw = request.POST.get("password", "")
        if "@" in ident:  # log in with the email address too
            cu = Customer.objects.filter(company=_company(), email__iexact=ident, user__isnull=False,
                                         user__is_staff=False).select_related("user").order_by("-email_verified_at").first()
            ident = cu.user.username if cu else ident
        user = authenticate(request, username=ident, password=pw)
        if user is not None and not user.is_staff:
            login(request, user)
            return redirect(nxt)
        pending = User.objects.filter(username__iexact=ident, is_active=False, is_staff=False, deactivated_at__isnull=True).first()
        cust = getattr(pending, "customer", None) if pending else None
        if pending and cust and not cust.email_verified_at and pending.check_password(pw) and codes.email_enabled():
            _start_verification(request, pending, cust.email, lang)  # account created but email never confirmed
            return redirect(f"/{lang}/account/verify/")
        error = tr("bad_login", lang)  # same message for unknown user, wrong password and staff (staff use /admin-panel/)
        audit("auth.login.failed", "User", ident[:60], outcome="denied", ip=request.META.get("REMOTE_ADDR"))
    return render(request, "store/login.html", ctx(request, error=error, next=nxt, title=tr("login", lang),
                                                   flash=request.session.pop("flash", "")))


def _drop_stale_pending(username="", email=""):
    """An unverified sign-up older than 30 minutes no longer blocks its username / email (no orders, never active)."""
    cutoff = timezone.now() - timezone.timedelta(minutes=30)
    qs = User.objects.filter(is_active=False, is_staff=False, deactivated_at__isnull=True, date_joined__lt=cutoff,
                             last_login__isnull=True, customer__email_verified_at__isnull=True, customer__orders__isnull=True)
    if username:
        for u in qs.filter(username__iexact=username):
            Customer.objects.filter(user=u).delete()
            u.delete()
    if email:
        for u in qs.filter(customer__email__iexact=email):
            Customer.objects.filter(user=u).delete()
            u.delete()


def account_register(request, lang):
    errors, data = {}, {}
    verify = codes.email_enabled()
    if request.method == "POST":
        data = {k: request.POST.get(k, "").strip()[:150] for k in ("username", "name", "phone", "email")}
        for f in ("username", "name", "phone") + (("email",) if verify else ()):
            if not data[f]:
                errors[f] = tr("required", lang)
        if data["email"]:
            from django.core.validators import validate_email
            try:
                validate_email(data["email"])
            except ValidationError:
                errors["email"] = _ar_en(lang, "البريد الإلكتروني غير صحيح", "Invalid email address")
        pw, pw2 = request.POST.get("password", ""), request.POST.get("password2", "")
        if pw != pw2:
            errors["password2"] = tr("password_confirm", lang)
        try:
            validate_password(pw)
        except ValidationError as exc:
            errors["password"] = " ".join(exc.messages)
        if not errors:
            _drop_stale_pending(data["username"], data["email"])
        if User.objects.filter(username__iexact=data.get("username")).exists():
            errors["username"] = tr("bad_login", lang) if lang == "en" else "اسم المستخدم مستخدم"
        if data["email"] and Customer.objects.filter(company=_company(), email__iexact=data["email"], user__isnull=False).exists():
            errors["email"] = _ar_en(lang, "هذا البريد مسجّل بحساب آخر — استخدم «نسيت كلمة المرور»",
                                     "This email already has an account — use “Forgot password”")
        if not errors:
            with transaction.atomic():
                u = User.objects.create_user(username=data["username"], password=pw, email=data.get("email", ""), company=_company(),
                                             is_active=not verify)
                Customer.objects.create(company=_company(), user=u, name=data["name"], phone=data["phone"], email=data.get("email", ""),
                                        locale=lang)
            if verify:
                _start_verification(request, u, data["email"], lang)
                return redirect(f"/{lang}/account/verify/")
            login(request, u, backend="django.contrib.auth.backends.ModelBackend")
            return redirect(f"/{lang}/account/")
    return render(request, "store/register.html", ctx(request, errors=errors, data=data, title=tr("register", lang), verify=verify))


def _mask(email):
    name, _, dom = (email or "").partition("@")
    return (name[:2] + "•••@" + dom) if dom else ""


def account_verify(request, lang):
    """Enter the 6-digit code emailed at sign-up."""
    uid = request.session.get("verify_uid")
    u = User.objects.filter(pk=uid, is_staff=False).first() if uid else None
    cust = getattr(u, "customer", None) if u else None
    if u is None or cust is None:
        return redirect(f"/{lang}/account/register/")
    if u.is_active and cust.email_verified_at:
        return redirect(f"/{lang}/account/")
    error, info = "", ""
    if request.method == "POST":
        if not _rate_ok(request, "verify"):
            error = _ar_en(lang, "محاولات كثيرة، حاول بعد قليل.", "Too many attempts, try again shortly.")
        elif request.POST.get("resend"):
            if codes.send_code(u, "verify", cust.email, lang):
                info = _ar_en(lang, "أرسلنا رمزاً جديداً.", "A new code was sent.")
            else:
                error = _ar_en(lang, "انتظر دقيقة قبل طلب رمز جديد.", "Please wait a minute before asking for a new code.")
        elif codes.check_code(u, "verify", request.POST.get("code", "")):
            with transaction.atomic():
                u.is_active = True
                u.save(update_fields=["is_active"])
                cust.email_verified_at = timezone.now()
                cust.save(update_fields=["email_verified_at"])
                audit("auth.email.verified", "User", u.pk, actor=u)
            request.session.pop("verify_uid", None)
            login(request, u, backend="django.contrib.auth.backends.ModelBackend")
            request.session["flash"] = _ar_en(lang, "تم تفعيل حسابك، أهلاً بك!", "Your account is verified — welcome!")
            return redirect(f"/{lang}/account/")
        else:
            error = _ar_en(lang, "الرمز غير صحيح أو انتهت صلاحيته.", "The code is wrong or has expired.")
    return render(request, "store/verify.html", ctx(request, error=error, info=info, masked=_mask(cust.email),
                                                    title=_ar_en(lang, "تفعيل الحساب", "Verify your account")))


def account_forgot(request, lang):
    """Ask for a reset code. The answer is the same whether or not the email has an account."""
    error = ""
    if request.method == "POST":
        email = request.POST.get("email", "").strip()[:150]
        if not _rate_ok(request, "forgot", limit=10):
            error = _ar_en(lang, "محاولات كثيرة، حاول بعد قليل.", "Too many attempts, try again shortly.")
        elif "@" not in email:
            error = _ar_en(lang, "اكتب بريدك الإلكتروني.", "Enter your email address.")
        else:
            cust = Customer.objects.filter(company=_company(), email__iexact=email, user__is_active=True,
                                           user__is_staff=False).select_related("user").first()
            if cust:
                codes.send_code(cust.user, "reset", cust.email, lang)
            request.session["reset_email"] = email
            return redirect(f"/{lang}/account/reset/")
    return render(request, "store/forgot.html", ctx(request, error=error, email_enabled=codes.email_enabled(),
                                                    title=_ar_en(lang, "نسيت كلمة المرور", "Forgot password")))


def account_reset(request, lang):
    email = request.session.get("reset_email", "")
    if not email:
        return redirect(f"/{lang}/account/forgot/")
    errors = {}
    if request.method == "POST":
        cust = Customer.objects.filter(company=_company(), email__iexact=email, user__is_active=True,
                                       user__is_staff=False).select_related("user").first()
        pw, pw2 = request.POST.get("password", ""), request.POST.get("password2", "")
        if not _rate_ok(request, "reset"):
            errors["code"] = _ar_en(lang, "محاولات كثيرة، حاول بعد قليل.", "Too many attempts, try again shortly.")
        elif pw != pw2:
            errors["password2"] = tr("password_confirm", lang)
        else:
            try:
                validate_password(pw, cust.user if cust else None)
            except ValidationError as exc:
                errors["password"] = " ".join(exc.messages)
        if not errors:
            if cust and codes.check_code(cust.user, "reset", request.POST.get("code", "")):
                u = cust.user
                with transaction.atomic():
                    u.set_password(pw)
                    u.session_version += 1  # signs out every other session
                    u.save(update_fields=["password", "session_version"])
                    if not cust.email_verified_at:
                        cust.email_verified_at = timezone.now()  # the code proved the mailbox
                        cust.save(update_fields=["email_verified_at"])
                    audit("auth.password.reset", "User", u.pk, actor=u)
                request.session.pop("reset_email", None)
                request.session["flash"] = _ar_en(lang, "تم تغيير كلمة المرور، سجّل دخولك بالكلمة الجديدة.",
                                                  "Password changed — log in with your new password.")
                return redirect(f"/{lang}/account/login/")
            errors["code"] = _ar_en(lang, "الرمز غير صحيح أو انتهت صلاحيته.", "The code is wrong or has expired.")
    return render(request, "store/reset.html", ctx(request, errors=errors, masked=_mask(email),
                                                   title=_ar_en(lang, "كلمة مرور جديدة", "New password")))


@require_POST
def account_logout(request, lang):
    logout(request)
    return redirect(f"/{lang}/")


def account(request, lang):
    if not request.user.is_authenticated:
        return redirect(f"/{lang}/account/login/")
    cust = _customer(request)
    orders = Order.objects.filter(customer=cust).order_by("-created_at")[:50] if cust else []
    addresses = cust.addresses.select_related("zone").order_by("-is_default", "id") if cust else []
    zones = _zones(lang)
    return render(request, "store/account.html", ctx(request, orders=orders, cust=cust, addresses=addresses, zones=zones,
                                                     title=tr("account", lang), flash=request.session.pop("flash", ""),
                                                     flash_error=request.session.pop("flash_error", "")))


TRACK_STEPS = [
    ("placed", "تم استلام الطلب", "Order placed"),
    ("confirmed", "تم تأكيد الطلب", "Confirmed"),
    ("preparing", "قيد التجهيز", "Preparing"),
    ("out", "خرج للتوصيل", "Out for delivery"),
    ("delivered", "تم التوصيل", "Delivered"),
]
FULFIL_STEP = {"reserved": 2, "picking": 2, "packed": 2, "dispatched": 3, "failed": 3, "delivered": 4, "returned": 4}


def order_tracking(o, lang, events=None):
    """Customer-facing progress, read from the real order/fulfilment status the team sets in the admin panel
    and the driver app (nothing is estimated or invented). Times come from the order's own event log."""
    if o.status == "cancelled":
        return {"cancelled": True, "steps": [], "current": None}
    idx = 0
    if o.status in ("confirmed", "processing", "completed") or o.confirmed_at:
        idx = 1
    idx = max(idx, FULFIL_STEP.get(o.fulfillment_status, 0))
    if o.status == "completed":
        idx = 4
    times = {0: o.created_at, 1: o.confirmed_at}
    evs = events if events is not None else o.events.filter(field__in=["status", "fulfillment_status"]).order_by("at")
    for e in evs:
        step = 1 if (e.field == "status" and e.to_value == "confirmed") else FULFIL_STEP.get(e.to_value) if e.field == "fulfillment_status" else None
        if step is not None and times.get(step) is None:
            times[step] = e.at
    steps = [{"key": k, "label": ar if lang == "ar" else en, "done": i <= idx, "current": i == idx,
              "at": times.get(i) if i <= idx else None} for i, (k, ar, en) in enumerate(TRACK_STEPS)]
    failed = o.fulfillment_status == "failed"
    return {"cancelled": False, "steps": steps, "current": steps[idx], "failed": failed, "pct": idx * 25}


def account_orders(request, lang):
    if not request.user.is_authenticated:
        return redirect(f"/{lang}/account/login/?next=/{lang}/account/orders/")
    cust = _customer(request)
    orders = list(Order.objects.filter(customer=cust).order_by("-created_at")
                  .prefetch_related("lines__sku__product__media")[:100]) if cust else []
    for o in orders:
        lines = list(o.lines.all())
        o.n_items = sum(ln.qty for ln in lines)
        thumbs = []
        for ln in lines[:4]:
            media = list(ln.sku.product.media.all())
            img = (media[0].image.url if media and media[0].image else (media[0].image_url if media else "")) or "/static/img/logo-mark.svg"
            thumbs.append({"src": img, "alt": ln.name_ar if lang == "ar" else ln.name_en})
        o.thumbs, o.more = thumbs, max(len(lines) - 4, 0)
        o.track = order_tracking(o, lang)
    return render(request, "store/orders.html", ctx(request, orders=orders, title=tr("my_orders", lang),
                                                    flash=request.session.pop("flash", "")))


@require_POST
def order_reorder(request, lang, public_id):
    """Put the lines of a past order back in the cart, at today's prices. Unavailable items are named, never silently dropped."""
    if not request.user.is_authenticated:
        return redirect(f"/{lang}/account/login/")
    o = get_object_or_404(Order, public_id=public_id, customer=_customer(request))
    cart, added, skipped, now = _cart(request, create=True), 0, [], timezone.now()
    for ln in o.lines.select_related("sell_unit"):
        try:
            sales._sellable_unit(cart.company, ln.sell_unit_id, now)
        except BusinessError:
            skipped.append(ln.name_ar if lang == "ar" else ln.name_en)
            continue
        _add_line(cart, ln.sell_unit_id, ln.qty)
        added += 1
    cart.save()
    msg = tr("reorder_done", lang) if added else tr("reorder_none", lang)
    if skipped:
        msg += " " + tr("reorder_skipped", lang, names="، ".join(skipped) if lang == "ar" else ", ".join(skipped))
    request.session["flash"] = msg
    return redirect(f"/{lang}/cart/" if added else f"/{lang}/account/orders/")


def _ar_en(lang, ar, en):
    return ar if lang == "ar" else en


PHONE_CHARS = set("+0123456789 ")


def _valid_phone(phone):
    digits = [c for c in phone if c.isdigit()]
    return set(phone) <= PHONE_CHARS and 7 <= len(digits) <= 15


@require_POST
def account_profile(request, lang):
    """Customer edits their own name, phone, e-mail and marketing consent (withdrawal is as easy as giving it)."""
    if not request.user.is_authenticated:
        return redirect(f"/{lang}/account/login/")
    cust = _customer(request)
    if cust is None:
        cust = Customer.objects.create(company=_company(), user=request.user, name=request.user.username, phone="", locale=lang)
    name = request.POST.get("name", "").strip()[:150]
    phone = request.POST.get("phone", "").strip()[:30]
    email = request.POST.get("email", "").strip()[:254]
    if not name or not _valid_phone(phone):
        request.session["flash_error"] = _ar_en(lang, "الاسم ورقم هاتف صحيح مطلوبان.", "Name and a valid phone number are required.")
        return redirect(f"/{lang}/account/#profile")
    if email:
        from django.core.validators import validate_email
        try:
            validate_email(email)
        except ValidationError:
            request.session["flash_error"] = _ar_en(lang, "البريد الإلكتروني غير صحيح.", "Invalid e-mail address.")
            return redirect(f"/{lang}/account/#profile")
    before = {"name": cust.name, "phone": "masked", "email": "masked"}
    consent = bool(request.POST.get("marketing"))
    with transaction.atomic():
        cust.name, cust.phone, cust.email = name, phone, email
        if consent != cust.marketing_consent:
            cust.marketing_consent, cust.marketing_consent_at = consent, timezone.now()
        cust.save()
        request.user.email = email
        request.user.save(update_fields=["email"])
        audit("customer.profile.update", "Customer", cust.pk, actor=request.user, company=cust.company, before=before,
              after={"name": name, "marketing_consent": consent})
    request.session["flash"] = _ar_en(lang, "تم حفظ بياناتك.", "Your details were saved.")
    return redirect(f"/{lang}/account/#profile")


@require_POST
def account_password(request, lang):
    if not request.user.is_authenticated:
        return redirect(f"/{lang}/account/login/")
    u = request.user
    new, new2 = request.POST.get("new_password", ""), request.POST.get("new_password2", "")
    if not u.check_password(request.POST.get("current_password", "")):
        request.session["flash_error"] = _ar_en(lang, "كلمة المرور الحالية غير صحيحة.", "Current password is incorrect.")
    elif new != new2:
        request.session["flash_error"] = tr("password_confirm", lang)
    else:
        try:
            validate_password(new, u)
        except ValidationError as exc:
            request.session["flash_error"] = " ".join(exc.messages)
        else:
            u.set_password(new)
            u.save()
            update_session_auth_hash(request, u)  # stay signed in here; other sessions are signed out
            audit("customer.password.change", "User", u.pk, actor=u)
            request.session["flash"] = _ar_en(lang, "تم تغيير كلمة المرور.", "Password changed.")
    return redirect(f"/{lang}/account/#password")


ADDRESS_INPUTS = ("label", "block", "street", "avenue", "building", "floor", "apartment", "notes")
ADDRESS_LIMITS = {"label": 40, "block": 20, "street": 100, "avenue": 60, "building": 40, "floor": 10, "apartment": 10, "notes": 300}


@require_POST
def account_address(request, lang):
    """Add, edit, delete or set the default delivery address (only the customer's own addresses)."""
    if not request.user.is_authenticated:
        return redirect(f"/{lang}/account/login/")
    cust = _customer(request)
    if cust is None:
        return redirect(f"/{lang}/account/")
    op = request.POST.get("op", "save")
    addr = None
    if request.POST.get("id"):
        addr = get_object_or_404(Address, pk=request.POST["id"], customer=cust)
    if op == "delete" and addr:
        was_default = addr.is_default
        addr.delete()
        if was_default:
            nxt = cust.addresses.order_by("id").first()
            if nxt:
                nxt.is_default = True
                nxt.save(update_fields=["is_default"])
        request.session["flash"] = _ar_en(lang, "تم حذف العنوان.", "Address deleted.")
        return redirect(f"/{lang}/account/#addresses")
    if op == "default" and addr:
        with transaction.atomic():
            cust.addresses.update(is_default=False)
            addr.is_default = True
            addr.save(update_fields=["is_default"])
        request.session["flash"] = _ar_en(lang, "تم تعيين العنوان الافتراضي.", "Default address set.")
        return redirect(f"/{lang}/account/#addresses")
    data = {k: request.POST.get(k, "").strip()[:ADDRESS_LIMITS[k]] for k in ADDRESS_INPUTS}
    zone = DeliveryZone.objects.filter(pk=request.POST.get("zone_id") or 0, company=_company(), active=True).first() \
        if str(request.POST.get("zone_id", "")).isdigit() else None
    if zone is None or not all(data[k] for k in ("block", "street", "building")):
        request.session["flash_error"] = _ar_en(lang, "المنطقة والقطعة والشارع والمبنى مطلوبة.", "Area, block, street and building are required.")
        return redirect(f"/{lang}/account/#addresses")
    if addr is None and cust.addresses.count() >= 10:
        request.session["flash_error"] = _ar_en(lang, "الحد الأقصى 10 عناوين.", "Up to 10 addresses.")
        return redirect(f"/{lang}/account/#addresses")
    with transaction.atomic():
        make_default = bool(request.POST.get("is_default")) or not cust.addresses.exists()
        if make_default:
            cust.addresses.update(is_default=False)
        if addr is None:
            addr = Address(customer=cust)
        for k, v in data.items():
            setattr(addr, k, v)
        addr.zone = zone
        addr.is_default = make_default or addr.is_default
        addr.save()
    request.session["flash"] = _ar_en(lang, "تم حفظ العنوان.", "Address saved.")
    return redirect(f"/{lang}/account/#addresses")


@require_POST
def account_data_request(request, lang):
    if not request.user.is_authenticated:
        return redirect(f"/{lang}/account/login/")
    kind = "delete" if request.POST.get("kind") == "delete" else "export"
    audit(f"privacy.request.{kind}", "User", request.user.pk, actor=request.user, reason="customer request via account page")
    from apps.core.services import enqueue
    enqueue("privacy.request", {"user": request.user.pk, "kind": kind})
    request.session["flash"] = tr("request_logged", lang)
    return redirect(f"/{lang}/account/")


# ---------------- content & SEO ----------------

def cms_page(request, lang, slug):
    page = Page.objects.filter(company=_company(), slug=slug).first()
    if page is None or page.kind == "home":
        raise Http404
    blocks = visible_blocks(page, lang)
    if not blocks:
        blocks = PENDING_PAGE_BLOCKS if page.kind == "legal" else ([] if page.slug == "contact" else SOON_PAGE_BLOCKS)
    blocks = _prep_blocks(blocks, lang)
    return render(request, "store/page.html", ctx(request, page=page, blocks=blocks, title=getattr(page, f"title_{lang}")))


@require_GET
def robots(request):
    base = settings.DAC["PUBLIC_BASE_URL"].rstrip("/")
    lines = ["User-agent: *", "Disallow: /admin-panel/", "Disallow: /django-admin/", "Disallow: /api/", "Disallow: /ar/cart/",
             "Disallow: /en/cart/", "Disallow: /ar/checkout/", "Disallow: /en/checkout/", "Disallow: /ar/account/", "Disallow: /en/account/",
             "Disallow: /ar/order/", "Disallow: /en/order/", "Disallow: /sandbox-gateway/", f"Sitemap: {base}/sitemap.xml"]
    if settings.DAC["ENVIRONMENT"] != "production":
        lines = ["User-agent: *", "Disallow: /"]  # never index staging/demo data
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")


@require_GET
def sitemap(request):
    base = settings.DAC["PUBLIC_BASE_URL"].rstrip("/")
    company = _company()
    urls = ["/", "/search/"]
    urls += [f"/c/{c.slug}/" for c in Category.objects.filter(company=company, active=True, restricted=False)]
    urls += [f"/p/{s}/" for s in catalog.published(company).values_list("slug", flat=True)[:45000]]
    urls += [f"/page/{s}/" for s in Page.objects.filter(company=company).exclude(kind="home").values_list("slug", flat=True)]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for u in urls:
        for lang in ("ar", "en"):
            out.append(f"<url><loc>{base}/{lang}{u}</loc>"
                       f'<xhtml:link rel="alternate" hreflang="ar" href="{base}/ar{u}"/>'
                       f'<xhtml:link rel="alternate" hreflang="en" href="{base}/en{u}"/></url>')
    out.append("</urlset>")
    return HttpResponse("\n".join(out), content_type="application/xml")


def cms_redirect_or_404(request, exception=None):
    """404 handler: honour CMS 301 redirects first (STO-09)."""
    r = Redirect.objects.filter(company=_company(), from_path=request.path).first()
    if r:
        return HttpResponsePermanentRedirect(r.to_path) if r.permanent else redirect(r.to_path)
    lang = getattr(request, "lang", "ar")
    try:
        c = ctx(request, title=tr("not_found_title", lang))
    except Exception:
        c = {"title": tr("not_found_title", lang)}
    return render(request, "store/404.html", c, status=404)


def server_error(request):
    lang = getattr(request, "lang", "ar")
    return render(request, "store/500.html", {"lang": lang, "dir": "rtl" if lang == "ar" else "ltr"}, status=500)


# ---- installable app (PWA): served from the site root so the service worker can control every page ----
_PWA_FILES = {
    "manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json", "public, max-age=3600"),
    "sw.js": ("sw.js", "text/javascript", "no-cache"),
    "offline.html": ("offline.html", "text/html; charset=utf-8", "public, max-age=3600"),
}


@require_GET
def pwa_file(request, name):
    fname, ctype, cache = _PWA_FILES[name]
    with open(settings.BASE_DIR / "static" / "pwa" / fname, "rb") as fh:
        resp = HttpResponse(fh.read(), content_type=ctype)
    resp["Cache-Control"] = cache
    if name == "sw.js":
        resp["Service-Worker-Allowed"] = "/"
    return resp
