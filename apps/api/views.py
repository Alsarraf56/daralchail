"""REST API v1 (API-01). Public routes expose published data only; admin routes require staff session + MFA +
server-side permission checks in the service layer. Objects are always looked up inside the caller's company."""
import datetime
import uuid

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes, throttle_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from apps.catalog import services as catalog
from apps.catalog.models import SKU, Category, Product
from apps.core.errors import BusinessError, NotFoundError, PermissionDeniedError
from apps.core.models import AuditEvent
from apps.core.money import D
from apps.core.services import audit, default_company
from apps.iam.authz import has_perm, mask, require
from apps.imports import services as imports
from apps.imports.models import ImportJob
from apps.inventory import services as inv
from apps.inventory.models import CycleCount, Transfer, Warehouse
from apps.ledger import services as ledger
from apps.ledger.models import Account, JournalEntry
from apps.payments import services as pay
from apps.payments.models import Refund
from apps.purchasing import services as pur
from apps.purchasing.models import POLine, PurchaseOrder, Supplier
from apps.reports import services as reports
from apps.returns import services as ret
from apps.returns.models import ReturnRequest
from apps.sales import services as sales
from apps.sales.models import Cart, CartLine, Invoice, Order
from apps.shipping import services as ship
from apps.shipping.models import DeliveryZone, Shipment
from apps.tax import services as tax
from apps.tax.models import TaxClass, TaxRule


class IsStaff(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_staff and request.user.is_active)


class IsAuthenticated(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)


class WebhookThrottle(AnonRateThrottle):
    rate = "600/min"


def _company(request):
    u = request.user
    return u.company if getattr(u, "is_authenticated", False) and getattr(u, "company", None) else default_company()


def _page(request, items, size_default=24):
    try:
        page = max(int(request.GET.get("page", 1)), 1)
        size = min(max(int(request.GET.get("page_size", size_default)), 1), 100)
    except ValueError:
        raise BusinessError("bad_pagination", "Invalid page", "رقم صفحة غير صالح")
    total = len(items) if isinstance(items, list) else items.count()
    return items[(page - 1) * size: page * size], {"page": page, "page_size": size, "total": total}


def _ser_order(o, staff=False):
    data = {"id": str(o.public_id), "number": o.number, "status": o.status, "payment_status": o.payment_status,
            "fulfillment_status": o.fulfillment_status, "currency": o.currency_id, "subtotal": str(o.subtotal),
            "discount": str(o.discount_total), "shipping_fee": str(o.shipping_fee), "tax": str(o.tax_total), "total": str(o.total),
            "created_at": o.created_at.isoformat(), "needs_resolution": o.needs_resolution,
            "lines": [{"sku": l.sku.code, "name_ar": l.name_ar, "name_en": l.name_en, "unit": l.unit, "factor": l.factor,
                       "qty": l.qty, "unit_price": str(l.list_price), "discount": str(l.discount), "tax": str(l.tax_amount),
                       "total": str(l.gross_amount)} for l in o.lines.select_related("sku")],
            "invoices": [i.number for i in o.invoices.all()]}
    if staff:
        data["customer"] = {"id": o.customer_id, "name": o.contact_name, "phone": o.contact_phone}
    return data


# ======================= public catalog =======================

@api_view(["GET"])
def categories(request):
    tree = catalog.category_tree(_company(request))
    return Response({"results": [{"slug": n["cat"].slug, "name_ar": n["cat"].name_ar, "name_en": n["cat"].name_en,
                                  "children": [{"slug": c.slug, "name_ar": c.name_ar, "name_en": c.name_en} for c in n["children"]]}
                                 for n in tree]})


@api_view(["GET"])
def products(request):
    company = _company(request)
    cat = Category.objects.filter(company=company, slug=request.GET.get("category", "")).first() if request.GET.get("category") else None
    try:
        page = max(int(request.GET.get("page", 1)), 1)
        size = min(max(int(request.GET.get("page_size", 24)), 1), 100)
        min_p, max_p = request.GET.get("min_price") or None, request.GET.get("max_price") or None
        if min_p is not None:
            D(min_p)
        if max_p is not None:
            D(max_p)
        brand = int(request.GET["brand"]) if request.GET.get("brand") else None
    except (ValueError, ArithmeticError, TypeError):
        raise BusinessError("bad_filter", "Invalid filter value", "قيمة فلتر غير صالحة")
    cards, total = catalog.search_page(company, page=page, size=size, q=request.GET.get("q", "")[:100], category=cat, brand=brand,
                                       min_price=min_p, max_price=max_p, in_stock=request.GET.get("in_stock") == "1",
                                       made_in_kuwait=request.GET.get("made_in_kuwait") == "1", unit=request.GET.get("unit"),
                                       origin=request.GET.get("origin"), sort=request.GET.get("sort", "relevance"))
    return Response({"results": [catalog.card_json(c) for c in cards], "page": page, "page_size": size, "total": total})


@api_view(["GET"])
def autocomplete(request):
    cards, _ = catalog.search_page(_company(request), page=1, size=8, q=request.GET.get("q", "")[:60])
    return Response({"results": [{"slug": c["product"].slug, "name_ar": c["product"].name_ar, "name_en": c["product"].name_en} for c in cards]})


@api_view(["GET"])
def product_detail(request, slug):
    p = get_object_or_404(catalog.published(_company(request)), slug=slug)
    c = catalog.card(p)
    data = catalog.card_json(c)
    data.update({"description_ar": p.desc_ar, "description_en": p.desc_en, "warnings_ar": p.warnings_ar, "warnings_en": p.warnings_en,
                 "ingredients_ar": p.ingredients_ar, "ingredients_en": p.ingredients_en, "origin": p.origin_country})
    return Response(data)


@api_view(["GET"])
def zones(request):
    return Response({"results": [{"id": z.pk, "governorate_ar": z.governorate_ar, "governorate_en": z.governorate_en,
                                  "area_ar": z.area_ar, "area_en": z.area_en}
                                 for z in DeliveryZone.objects.filter(company=_company(request), active=True)]})


@api_view(["GET"])
def slots(request):
    return Response({"results": [{"id": s["id"], "date": s["date"], "start": s["start"], "end": s["end"]}
                                 for s in ship.available_slots(_company(request))]})


# ======================= carts & checkout =======================

def _cart(request, token):
    try:
        uuid.UUID(str(token))
    except ValueError:
        raise NotFoundError("not_found", "Cart not found", "السلة غير موجودة")
    return get_object_or_404(Cart, token=token, company=_company(request))


def _cart_json(cart):
    return {"token": str(cart.token), "coupons": cart.coupon_codes,
            "lines": [{"sell_unit_id": l.sell_unit_id, "qty": l.qty} for l in cart.lines.all()]}


@api_view(["POST"])
def cart_create(request):
    cust = getattr(request.user, "customer", None) if request.user.is_authenticated else None
    cart = Cart.objects.create(company=_company(request), customer=cust)
    return Response(_cart_json(cart), status=201)


@api_view(["GET"])
def cart_get(request, token):
    return Response(_cart_json(_cart(request, token)))


@api_view(["PATCH"])
def cart_lines(request, token):
    """Body: {sell_unit_id, qty}. qty=0 removes. Only ids and quantities are accepted — never prices."""
    cart = _cart(request, token)
    try:
        su_id, qty = int(request.data.get("sell_unit_id")), int(request.data.get("qty"))
    except (TypeError, ValueError):
        raise BusinessError("validation_error", "sell_unit_id and qty must be integers", "المعرف والكمية يجب أن تكون أرقاماً")
    if qty <= 0:
        CartLine.objects.filter(cart=cart, sell_unit_id=su_id).delete()
    else:
        sales._sellable_unit(cart.company, su_id, timezone.now())
        CartLine.objects.update_or_create(cart=cart, sell_unit_id=su_id, defaults={"qty": qty})
    if "coupons" in request.data:
        cart.coupon_codes = [str(c)[:40] for c in request.data.get("coupons") or []][:3]
    cart.save()
    return Response(_cart_json(cart))


def _items_from(request, company):
    if request.data.get("cart_token"):
        cart = _cart(request, request.data["cart_token"])
        return [(l.sell_unit_id, l.qty) for l in cart.lines.all()], cart
    items = request.data.get("items") or []
    try:
        return [(int(i["sell_unit_id"]), int(i["qty"])) for i in items][:100], None
    except (TypeError, ValueError, KeyError):
        raise BusinessError("validation_error", "items must be [{sell_unit_id, qty}]", "صيغة الأصناف غير صحيحة")


def _zone(company, zone_id):
    try:
        return DeliveryZone.objects.get(company=company, pk=int(zone_id), active=True)
    except (TypeError, ValueError, DeliveryZone.DoesNotExist):
        raise BusinessError("zone_required", "Choose a delivery area", "اختر منطقة التوصيل", field_errors={"zone_id": ["required"]})


def _quote_json(qt):
    return {"currency": qt["currency"], "merchandise": str(qt["merchandise"]), "discount": str(qt["discount"]),
            "shipping_fee": str(qt["shipping_fee"]), "shipping_rule": qt["shipping_rule"], "tax": str(qt["tax_total"]),
            "total": str(qt["total"]), "all_available": qt["all_available"],
            "lines": [{"sell_unit_id": l["sell_unit"].pk, "sku": l["sku"].code, "qty": l["qty"], "unit_price": str(l["list_price"]),
                       "discount": str(l["discount"]), "tax": str(l["tax_amount"]), "total": str(l["gross_amount"]),
                       "available": l["available"]} for l in qt["lines"]]}


@api_view(["POST"])
def checkout_quote(request):
    company = _company(request)
    items, cart = _items_from(request, company)
    coupons = request.data.get("coupons", cart.coupon_codes if cart else [])
    cust = getattr(request.user, "customer", None) if request.user.is_authenticated else None
    qt = sales.build_quote(company, items, cust, _zone(company, request.data.get("zone_id")), coupons or [])
    return Response(_quote_json(qt))


@api_view(["POST"])
def order_create(request):
    company = _company(request)
    key = request.headers.get("Idempotency-Key", "")
    items, cart = _items_from(request, company)
    zone = _zone(company, request.data.get("zone_id"))
    c = request.data.get("contact") or {}
    a = request.data.get("address") or {}
    errors = {}
    for f in ("name", "phone"):
        if not str(c.get(f, "")).strip():
            errors[f"contact.{f}"] = ["required"]
    for f in ("block", "street", "building"):
        if not str(a.get(f, "")).strip():
            errors[f"address.{f}"] = ["required"]
    if errors:
        raise BusinessError("validation_error", "Missing required fields", "حقول مطلوبة ناقصة", field_errors=errors)
    contact = {"name": str(c["name"])[:150], "phone": str(c["phone"])[:30], "email": str(c.get("email", ""))[:254]}
    address = {k: str(a.get(k, ""))[:100] for k in ("block", "street", "avenue", "building", "floor", "apartment", "notes")}
    address.update({"country": "KW", "zone_id": zone.pk, "governorate_ar": zone.governorate_ar, "governorate_en": zone.governorate_en,
                    "area_ar": zone.area_ar, "area_en": zone.area_en})
    cust = getattr(request.user, "customer", None) if request.user.is_authenticated else None
    o = sales.place_order(company, items, contact, address, zone, key, customer=cust, slot_id=request.data.get("slot_id") or None,
                          coupon_codes=request.data.get("coupons", cart.coupon_codes if cart else []) or [], channel="web",
                          terms_accepted=bool(request.data.get("terms_accepted")), terms_version="pending-approval")
    if cart:
        cart.lines.all().delete()
    return Response({**_ser_order(o), "access_token": str(o.access_token)}, status=201)


def _order_for(request, public_id):
    """Ownership: logged-in owner, or the guest access token, or staff with sales.order.view."""
    try:
        o = Order.objects.select_related("customer").get(public_id=public_id, company=_company(request))
    except (Order.DoesNotExist, ValueError, Exception):
        raise NotFoundError("not_found", "Order not found", "الطلب غير موجود")
    u = request.user
    if u.is_authenticated and getattr(getattr(u, "customer", None), "pk", None) == o.customer_id:
        return o
    if str(o.access_token) == (request.GET.get("token") or request.data.get("token") if hasattr(request, "data") else ""):
        return o
    if u.is_authenticated and has_perm(u, "sales.order.view", company=o.company):
        return o
    raise NotFoundError("not_found", "Order not found", "الطلب غير موجود")  # no existence leak


@api_view(["POST"])
def payment_attempt(request, public_id):
    o = _order_for(request, public_id)
    lang = "en" if request.data.get("lang") == "en" else "ar"
    attempt = pay.start_payment(o, request.data.get("method") or None, idempotency_key=request.headers.get("Idempotency-Key") or None,
                                ctx={"lang": lang, "base_url": request.build_absolute_uri("/"),
                                     "return_url": request.build_absolute_uri(f"/{lang}/order/{o.public_id}/paid/?token={o.access_token}")})
    return Response({"attempt_id": str(attempt.public_id), "redirect_url": attempt.redirect_url, "status": attempt.status,
                     "amount": str(attempt.amount), "currency": attempt.currency}, status=201)


@api_view(["GET"])
def order_status(request, public_id):
    o = _order_for(request, public_id)
    if o.payment_status == "pending":
        pay.reconcile_order(o)  # server-to-server check, never trust the return page
        o.refresh_from_db()
    return Response(_ser_order(o))


@api_view(["POST"])
@authentication_classes([])
@permission_classes([])
@throttle_classes([WebhookThrottle])
def webhook_payment(request, provider):
    status, body = pay.handle_webhook(provider, request.body, request.headers, url=request.build_absolute_uri())
    return Response(body, status=status)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([])
@throttle_classes([WebhookThrottle])
def webhook_delivery(request, provider):
    """No live courier is integrated; the endpoint authenticates and stores nothing until a carrier adapter is contracted."""
    audit("shipping.webhook.rejected", "Carrier", provider, outcome="denied", reason="no carrier integration configured")
    return Response({"code": "carrier_not_configured", "message_en": "Carrier integration not configured",
                     "message_ar": "تكامل شركة التوصيل غير مفعّل", "field_errors": {}, "correlation_id": None}, status=404)


# ======================= customer account =======================

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me_orders(request):
    cust = getattr(request.user, "customer", None)
    qs = Order.objects.filter(customer=cust).order_by("-created_at") if cust else Order.objects.none()
    page, meta = _page(request, qs, 20)
    return Response({"results": [_ser_order(o) for o in page], **meta})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def me_return(request, public_id):
    cust = getattr(request.user, "customer", None)
    o = get_object_or_404(Order, public_id=public_id, customer=cust)
    invoice = get_object_or_404(Invoice, order=o, number=request.data.get("invoice"))
    lines = []
    for item in request.data.get("lines", [])[:50]:
        il = get_object_or_404(invoice.lines, pk=int(item["invoice_line_id"]))
        lines.append((il, int(item["qty"]) * il.factor if item.get("in_sell_units") else int(item["qty"])))
    rr = ret.request_return(request.user, invoice, lines, str(request.data.get("reason", ""))[:300])
    return Response({"number": rr.number, "status": rr.status}, status=201)


# ======================= admin =======================

ADMIN = [IsStaff]


def _get(model, request, **kw):
    return get_object_or_404(model, company=request.user.company, **kw)


@api_view(["GET", "POST"])
@permission_classes(ADMIN)
def admin_products(request):
    company = request.user.company
    if request.method == "GET":
        require(request.user, "catalog.product.view", company=company)
        qs = SKU.objects.filter(company=company).select_related("product").order_by("code")
        if request.GET.get("q"):
            qs = qs.filter(product__search_text__icontains=request.GET["q"][:60])
        page, meta = _page(request, qs, 50)
        return Response({"results": [_admin_sku(request.user, s) for s in page], **meta})
    require(request.user, "catalog.product.create", company=company)
    d = request.data
    cat = get_object_or_404(Category, company=company, slug=d.get("category"))
    p = Product.objects.create(company=company, name_ar=d["name_ar"][:200], name_en=d["name_en"][:200], category=cat,
                               slug=str(d.get("slug") or uuid.uuid4().hex[:10])[:200], status="draft")
    sku = SKU.objects.create(company=company, product=p, code=str(d["sku"])[:60],
                             tax_class=get_object_or_404(TaxClass, company=company, code=d.get("tax_class", "STANDARD")))
    audit("catalog.product.create", "SKU", sku.pk, actor=request.user, company=company)
    return Response(_admin_sku(request.user, sku), status=201)


def _admin_sku(user, s):
    """Field-level masking (T36): cost/margin are removed server-side for users without field permissions."""
    from apps.pricing.services import unit_cost_estimate
    cost = unit_cost_estimate(s)
    data = {"sku": s.code, "name_ar": s.product.name_ar, "name_en": s.product.name_en, "status": s.product.status,
            "available": inv.available_all(s), "version": s.product.version}
    c = mask(user, "field.cost.view", cost, s.company)
    if c is not None:
        data["unit_cost"] = str(c)
    return data


@api_view(["GET", "PATCH"])
@permission_classes(ADMIN)
def admin_product(request, code):
    s = get_object_or_404(SKU, company=request.user.company, code=code)
    if request.method == "PATCH":
        require(request.user, "catalog.product.edit", company=s.company)
        p = s.product
        if int(request.data.get("version", -1)) != p.version:
            raise BusinessError("version_conflict", "Product was changed by someone else; reload", "تم تعديل المنتج من مستخدم آخر؛ أعد التحميل", status=409)
        before = {"name_ar": p.name_ar, "name_en": p.name_en, "status": p.status}
        for f in ("name_ar", "name_en", "desc_ar", "desc_en"):
            if f in request.data:
                setattr(p, f, str(request.data[f])[:5000])
        if "status" in request.data:
            require(request.user, "catalog.product.publish", company=s.company)
            if request.data["status"] not in dict(Product.STATUS):
                raise BusinessError("validation_error", "Invalid status", "حالة غير صالحة")
            p.status = request.data["status"]
        p.version += 1
        p.save()
        audit("catalog.product.edit", "Product", p.pk, actor=request.user, company=s.company, before=before,
              after={"name_ar": p.name_ar, "name_en": p.name_en, "status": p.status})
    else:
        require(request.user, "catalog.product.view", company=s.company)
    return Response(_admin_sku(request.user, s))


@api_view(["DELETE"])
@permission_classes(ADMIN)
def admin_product_delete(request, code):
    s = get_object_or_404(SKU, company=request.user.company, code=code)
    require(request.user, "catalog.product.publish", company=s.company)
    if s.stockmove_set.exists() or s.orderline_set.exists():
        raise BusinessError("has_history", "Products with stock or sales history can only be archived", "المنتج له حركات ويمكن أرشفته فقط", status=409)
    raise BusinessError("archive_instead", "Deletion is disabled; archive the product", "الحذف معطل؛ استخدم الأرشفة", status=409)


@api_view(["GET"])
@permission_classes(ADMIN)
def admin_stock(request):
    company = request.user.company
    r = reports.stock_report(request.user, company)
    if request.GET.get("format") == "csv":
        cols = ["sku", "name_en", "warehouse", "on_hand", "reserved", "available"] + (["avg_cost"] if has_perm(request.user, "field.cost.view", company=company) else [])
        audit("export.stock", "report", "stock", actor=request.user, company=company, after={"columns": cols})
        resp = HttpResponse(imports.to_csv(cols, [[row.get(c, "") for c in cols] for row in r["rows"]]), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="stock.csv"'
        return resp
    return Response(r)


@api_view(["POST"])
@permission_classes(ADMIN)
@parser_classes([MultiPartParser])
def admin_import_upload(request):
    f = request.FILES.get("file")
    if not f:
        raise BusinessError("file_required", "Upload a file", "ارفع ملفاً")
    wh = Warehouse.objects.filter(company=request.user.company, code=request.data.get("warehouse", "")).first()
    job = imports.upload(request.user, request.user.company, request.data.get("kind", "products"), request.data.get("mode", "create_only"),
                         f.read(imports.MAX_BYTES + 1), f.name, wh)
    return Response({"id": job.pk, "status": job.status, "sha256": job.sha256, "summary": job.summary}, status=201)


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_import_validate(request, pk):
    job = _get(ImportJob, request, pk=pk)
    require(request.user, "catalog.import.run" if job.kind != "opening_stock" else "inventory.import.run", company=job.company)
    job = imports.validate(job, request.user)
    return Response({"id": job.pk, "status": job.status, "total_rows": job.total_rows, "summary": job.summary, "errors": job.errors[:500]})


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_import_commit(request, pk):
    job = _get(ImportJob, request, pk=pk)
    if request.GET.get("sync") == "1" and job.total_rows <= 1000:  # small files may be applied inline
        job = imports.commit(job, request.user)
    else:
        job = imports.queue_commit(job, request.user)
    return Response({"id": job.pk, "status": job.status, "summary": job.summary, "duration_ms": job.duration_ms},
                    status=200 if job.status == "committed" else 202)


@api_view(["GET"])
@permission_classes(ADMIN)
def admin_import_status(request, pk):
    job = _get(ImportJob, request, pk=pk)
    require(request.user, "catalog.import.run" if job.kind != "opening_stock" else "inventory.import.run", company=job.company)
    return Response({"id": job.pk, "status": job.status, "total_rows": job.total_rows, "processed_rows": job.processed_rows,
                     "summary": job.summary, "errors": job.errors[:500], "duration_ms": job.duration_ms})


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_po_create(request):
    company = request.user.company
    supplier = _get(Supplier, request, code=request.data.get("supplier"))
    wh = _get(Warehouse, request, code=request.data.get("warehouse"))
    lines = [(_get(SKU, request, code=l["sku"]), int(l["qty"]), D(str(l["unit_cost"]))) for l in request.data.get("lines", [])[:200]]
    po = pur.create_po(request.user, company, supplier, wh, lines)
    if request.data.get("submit"):
        pur.submit_po(request.user, po)
    return Response({"id": po.pk, "number": po.number, "status": po.status, "total": str(po.total)}, status=201)


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_po_approve(request, pk):
    po = pur.approve_po(request.user, _get(PurchaseOrder, request, pk=pk))
    return Response({"number": po.number, "status": po.status})


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_receipt(request):
    po = _get(PurchaseOrder, request, pk=request.data.get("po_id"))
    lines = []
    for l in request.data.get("lines", [])[:200]:
        pl = get_object_or_404(POLine, po=po, pk=l["po_line_id"])
        exp = datetime.date.fromisoformat(l["expiry"]) if l.get("expiry") else None
        lines.append({"po_line": pl, "qty_accepted": int(l["qty_accepted"]), "qty_rejected": int(l.get("qty_rejected", 0)),
                      "lot": str(l.get("lot", ""))[:60], "expiry": exp, "reason": str(l.get("reason", ""))[:200]})
    grn = pur.receive(request.user, po, str(request.data.get("delivery_ref", ""))[:60], lines)
    return Response({"number": grn.number, "value": str(grn.value)}, status=201)


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_transfer(request):
    t = inv.create_transfer(request.user, request.user.company, _get(Warehouse, request, code=request.data["from"]),
                            _get(Warehouse, request, code=request.data["to"]),
                            [(_get(SKU, request, code=l["sku"]), int(l["qty"])) for l in request.data.get("lines", [])[:200]])
    if request.data.get("dispatch"):
        inv.dispatch_transfer(request.user, t)
    return Response({"id": t.pk, "number": t.number, "status": t.status}, status=201)


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_transfer_receive(request, pk):
    t = inv.receive_transfer(request.user, _get(Transfer, request, pk=pk))
    return Response({"number": t.number, "status": t.status})


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_count_approve(request, pk):
    c = inv.approve_count(request.user, _get(CycleCount, request, pk=pk))
    return Response({"number": c.number, "status": c.status})


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_return_decide(request, pk):
    rr = ret.decide(request.user, _get(ReturnRequest, request, pk=pk), bool(request.data.get("approve")), str(request.data.get("note", "")))
    return Response({"number": rr.number, "status": rr.status})


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_return_inspect(request, pk):
    rr = _get(ReturnRequest, request, pk=pk)
    cn = ret.inspect(request.user, rr, {int(k): v for k, v in (request.data.get("conditions") or {}).items()})
    return Response({"credit_note": cn.number, "total": str(cn.total)})


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_refund_approve(request, pk):
    r = pay.approve_refund(request.user, _get(Refund, request, pk=pk))
    return Response({"number": r.number, "status": r.status})


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_journal_create(request):
    company = request.user.company
    lines = []
    for l in request.data.get("lines", [])[:100]:
        lines.append(ledger.Line(account=get_object_or_404(Account, company=company, code=l["account"], is_group=False),
                                 debit=D(str(l.get("debit", "0"))), credit=D(str(l.get("credit", "0"))), memo=str(l.get("memo", ""))[:300]))
    date = datetime.date.fromisoformat(request.data.get("date")) if request.data.get("date") else timezone.localdate()
    je = ledger.create_manual(request.user, company, date, str(request.data.get("memo", ""))[:300], lines)
    return Response({"id": je.pk, "state": je.state}, status=201)


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_journal_action(request, pk, action):
    je = _get(JournalEntry, request, pk=pk)
    if action == "approve":
        je = ledger.approve_manual(request.user, je)
    elif action == "post":
        je = ledger.post_manual(request.user, je)
    elif action == "reverse":
        je = ledger.reverse(request.user, je, str(request.data.get("reason", "")))
    else:
        raise NotFoundError("not_found", "Unknown action", "إجراء غير معروف")
    return Response({"id": je.pk, "number": je.number, "state": je.state})


@api_view(["DELETE", "PATCH"])
@permission_classes(ADMIN)
def admin_journal_mutate(request, pk):
    """Explicitly refused (T32): posted entries are immutable; use reversal."""
    je = _get(JournalEntry, request, pk=pk)
    audit("ledger.journal.mutate", "JournalEntry", je.pk, actor=request.user, outcome="denied", reason=request.method)
    if je.state in ("posted", "reversed"):
        raise BusinessError("posted_immutable", "Posted entries cannot be edited or deleted; post a reversal",
                            "لا يمكن تعديل أو حذف قيد مرحّل؛ استخدم القيد العكسي", status=409)
    raise BusinessError("use_workflow", "Edit drafts through the journal workflow", "عدّل المسودات عبر مسار القيود", status=409)


REPORTS = {
    "trial-balance": lambda u, c, f, t, r: reports.trial_balance(u, c, f, t),
    "profit-and-loss": lambda u, c, f, t, r: reports.profit_and_loss(u, c, f, t),
    "balance-sheet": lambda u, c, f, t, r: reports.balance_sheet(u, c, t),
    "general-ledger": lambda u, c, f, t, r: reports.general_ledger(u, c, r.GET.get("account", "1020"), f, t),
    "ap-aging": lambda u, c, f, t, r: reports.aging(u, c, "ap", t),
    "ar-aging": lambda u, c, f, t, r: reports.aging(u, c, "ar", t),
    "inventory-vs-gl": lambda u, c, f, t, r: reports.inventory_valuation_vs_gl(u, c, t),
    "sales": lambda u, c, f, t, r: reports.sales_summary(u, c, f, t, r.GET.get("group_by", "day")),
    "stock": lambda u, c, f, t, r: reports.stock_report(u, c),
    "expiry": lambda u, c, f, t, r: reports.expiry_report(u, c),
    "reorder": lambda u, c, f, t, r: reports.reorder_suggestions(u, c),
    "below-margin": lambda u, c, f, t, r: reports.below_margin(u, c),
}


def report_dates(request):
    try:
        today = timezone.localdate()
        f = datetime.date.fromisoformat(request.GET["from"]) if request.GET.get("from") else today.replace(day=1)
        t = datetime.date.fromisoformat(request.GET["to"]) if request.GET.get("to") else today
    except ValueError:
        raise BusinessError("bad_date", "Dates must be YYYY-MM-DD", "صيغة التاريخ YYYY-MM-DD")
    return f, t


@api_view(["GET"])
@permission_classes(ADMIN)
def admin_report(request, name):
    if name not in REPORTS:
        raise NotFoundError("not_found", "Unknown report", "تقرير غير معروف")
    f, t = report_dates(request)
    data = REPORTS[name](request.user, request.user.company, f, t, request)
    fmt = request.GET.get("format")
    if fmt in ("csv", "xlsx"):
        require(request.user, "reports.export", company=request.user.company)
        rows = data.get("rows") or data.get("groups") or []
        if isinstance(rows, dict):
            rows = [dict(r, section=k) for k, v in rows.items() for r in v]
        cols = sorted({k for r in rows for k in r}) if rows else ["empty"]
        payload = (imports.to_csv if fmt == "csv" else imports.to_xlsx)(cols, [[r.get(c, "") for c in cols] for r in rows])
        audit("export.report", "report", name, actor=request.user, company=request.user.company, after={"format": fmt, "rows": len(rows)})
        resp = HttpResponse(payload, content_type="text/csv; charset=utf-8" if fmt == "csv" else
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f'attachment; filename="{name}-{f}-{t}.{fmt}"'
        return resp
    return Response(data)


@api_view(["GET"])
@permission_classes(ADMIN)
def admin_audit(request):
    require(request.user, "audit.view", company=request.user.company)
    qs = AuditEvent.objects.filter(company__in=[request.user.company, None]).order_by("-id")
    for f in ("action", "object_type", "object_id", "outcome"):
        if request.GET.get(f):
            qs = qs.filter(**{f: request.GET[f]})
    page, meta = _page(request, qs, 50)
    return Response({"results": [{"id": e.id, "at": e.at, "actor": e.actor_label, "action": e.action, "object": f"{e.object_type}:{e.object_id}",
                                  "outcome": e.outcome, "reason": e.reason, "correlation_id": e.correlation_id} for e in page], **meta})


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_tax_rule(request):
    company = request.user.company
    cls = _get(TaxClass, request, code=request.data.get("tax_class"))
    try:
        start = datetime.datetime.fromisoformat(request.data["valid_from"])
    except (KeyError, ValueError):
        raise BusinessError("validation_error", "valid_from must be ISO datetime", "تاريخ البداية غير صالح")
    if timezone.is_naive(start):
        start = timezone.make_aware(start)
    rule = tax.propose_rule(request.user, company, cls, str(request.data.get("name", "VAT"))[:100], D(str(request.data["rate"])),
                            bool(request.data.get("inclusive")), start, status=request.data.get("status", "active"),
                            legal_basis=str(request.data.get("legal_basis", ""))[:300])
    return Response({"id": rule.pk, "state": rule.state}, status=201)


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_tax_rule_approve(request, pk):
    rule = tax.approve_rule(request.user, _get(TaxRule, request, pk=pk))
    return Response({"id": rule.pk, "state": rule.state})


@api_view(["GET"])
@permission_classes(ADMIN)
def admin_orders(request):
    require(request.user, "sales.order.view", company=request.user.company)
    qs = Order.objects.filter(company=request.user.company).order_by("-created_at")
    for f in ("status", "payment_status", "fulfillment_status"):
        if request.GET.get(f):
            qs = qs.filter(**{f: request.GET[f]})
    page, meta = _page(request, qs, 50)
    pii = has_perm(request.user, "field.pii.view", company=request.user.company)
    out = []
    for o in page:
        d = _ser_order(o, staff=True)
        if not pii:
            d["customer"]["phone"] = d["customer"]["phone"][:4] + "****" + d["customer"]["phone"][-2:]
        out.append(d)
    return Response({"results": out, **meta})


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_order_action(request, number, action):
    o = _get(Order, request, number=number)
    if action == "cancel":
        sales.cancel_order(request.user, o, str(request.data.get("reason", "cancelled by staff"))[:300])
    elif action == "pick":
        sales.start_picking(request.user, o)
    else:
        raise NotFoundError("not_found", "Unknown action", "إجراء غير معروف")
    o.refresh_from_db()
    return Response(_ser_order(o, staff=True))


@api_view(["POST"])
@permission_classes(ADMIN)
def admin_shipment_action(request, pk, action):
    s = _get(Shipment, request, pk=pk)
    if action == "pack":
        sales.pack(request.user, s, int(request.data.get("cartons", 1)))
    elif action == "dispatch":
        sales.dispatch(request.user, s)
    elif action == "deliver":
        sales.deliver(request.user, s, str(request.data.get("proof", ""))[:200])
    elif action == "fail":
        sales.delivery_failed(request.user, s, str(request.data.get("reason", ""))[:200], bool(request.data.get("return_to_stock")))
    else:
        raise NotFoundError("not_found", "Unknown action", "إجراء غير معروف")
    s.refresh_from_db()
    return Response({"number": s.number, "status": s.status, "tracking": s.tracking_number})


# ======================= delivery agent & supplier portal (row-scoped) =======================

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def agent_shipments(request):
    require(request.user, "shipping.shipment.own", company=request.user.company)
    qs = Shipment.objects.filter(agent=request.user, status="dispatched").select_related("order")
    return Response({"results": [{"id": s.pk, "number": s.number, "tracking": s.tracking_number, "name": s.order.contact_name,
                                  "phone": s.order.contact_phone, "address": s.order.address} for s in qs]})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def supplier_pos(request):
    """Supplier portal (P1, read-only slice): only this supplier's POs, no sale prices or margins (T37)."""
    if not request.user.supplier_id:
        raise PermissionDeniedError("supplier.portal")
    qs = PurchaseOrder.objects.filter(supplier_id=request.user.supplier_id).exclude(status__in=["draft", "pending_approval", "rejected"])
    return Response({"results": [{"id": p.pk, "number": p.number, "status": p.status, "total": str(p.total)} for p in qs]})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def supplier_po(request, pk):
    if not request.user.supplier_id:
        raise PermissionDeniedError("supplier.portal")
    p = PurchaseOrder.objects.filter(pk=pk, supplier_id=request.user.supplier_id).first()
    if p is None:
        audit("supplier.po.denied", "PurchaseOrder", pk, actor=request.user, outcome="denied")
        raise NotFoundError("not_found", "Not found", "غير موجود")
    return Response({"number": p.number, "status": p.status, "lines": [{"sku": l.sku.code, "qty": l.qty, "unit_cost": str(l.unit_cost)}
                                                                       for l in p.lines.select_related("sku")]})


@api_view(["GET"])
@authentication_classes([])
@permission_classes([])
def health(request):
    from django.db import connection
    with connection.cursor() as c:
        c.execute("SELECT 1")
    from apps.core.models import OutboxEvent
    return Response({"status": "ok", "db": "ok", "outbox_pending": OutboxEvent.objects.filter(status="pending").count(),
                     "outbox_dead": OutboxEvent.objects.filter(status="dead").count()})
