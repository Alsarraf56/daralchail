"""Staff back-office (ADM-01..03). Session login + mandatory TOTP MFA (middleware), role-based menus, server-side checks."""
import datetime
import io
import json

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.catalog.models import SKU
from apps.cms import services as cms
from apps.cms.models import Page
from apps.core.errors import BusinessError, PermissionDeniedError
from apps.core.models import AuditEvent, Setting
from apps.core.money import D
from apps.core.services import DEFAULT_SETTINGS, audit, get_setting, set_setting
from apps.iam import services as iam
from apps.iam.authz import has_perm, require
from apps.iam.models import Role, User
from apps.iam.permissions import ROLE_NAMES

from .labels import label
from apps.imports import services as imports
from apps.imports.models import ImportJob
from apps.inventory import services as inv
from apps.inventory.models import Warehouse
from apps.ledger import services as ledger
from apps.ledger.models import Account
from apps.pricing import services as pricing
from apps.pricing.models import PriceList
from apps.purchasing import services as pur
from apps.purchasing.models import PurchaseOrder, Supplier
from apps.reports import services as reports
from apps.tax import services as tax
from apps.tax.models import TaxClass

from .resources import BY_SLUG, _bill_from_po, cell, visible_resources

MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15


def L(request, ar, en):
    return ar if getattr(request, "lang", "ar") == "ar" else en


def _lg(request):
    return "ar" if getattr(request, "lang", "ar") == "ar" else "en"


def staff_required(view):
    def wrapped(request, *a, **kw):
        if not (request.user.is_authenticated and request.user.is_staff):
            return redirect(f"/admin-panel/login/?next={request.path}")
        return view(request, *a, **kw)
    wrapped.__name__ = view.__name__
    return wrapped


def base_ctx(request, **kw):
    u = request.user
    menu = [(r.slug, L(request, r.ar, r.en)) for r in visible_resources(u)] if u.is_authenticated else []
    extra = []
    if u.is_authenticated:
        c = u.company
        for perm, slug, ar, en in [("purchasing.supplier.edit", "new/supplier", "مورد جديد", "New supplier"),
                                   ("purchasing.po.create", "new/po", "أمر شراء جديد", "New purchase order"),
                                   ("purchasing.bill.create", "new/bill", "إدخال فاتورة مورد", "Enter supplier bill"),
                                   ("inventory.stock.view", "stock", "كميات المنتجات", "Product stock"),
                                   ("inventory.transfer.create", "new/transfer", "تحويل مخزني جديد", "New transfer"),
                                   ("inventory.count.create", "new/count", "جرد جديد", "New cycle count"),
                                   ("inventory.adjust.request", "new/adjustment", "طلب تسوية", "Request adjustment"),
                                   ("ledger.journal.create", "new/journal", "قيد يدوي", "Manual journal"),
                                   ("pricing.price.edit", "new/price", "تعديل سعر", "Change price"),
                                   ("pricing.price.edit", "new/margin-exception", "طلب استثناء هامش", "Request margin exception"),
                                   ("purchasing.bank.propose", "new/bank-account", "حساب بنك مورد", "Supplier bank account"),
                                   ("tax.rule.propose", "new/tax-rule", "اقتراح قاعدة ضريبة", "Propose tax rule"),
                                   ("catalog.import.run", "imports", "الاستيراد", "Imports"),
                                   ("inventory.import.run", "imports", "الاستيراد", "Imports"),
                                   ("reports.sales", "reports", "التقارير", "Reports"),
                                   ("reports.finance", "reports", "التقارير", "Reports"),
                                   ("reports.inventory", "reports", "التقارير", "Reports"),
                                   ("cms.edit", "cms", "إدارة المحتوى", "CMS"),
                                   ("settings.manage", "company", "بيانات الشركة", "Company details"),
                                   ("settings.manage", "payments", "طرق الدفع", "Payment methods"),
                                   ("pricing.coupon.manage", "coupons", "أكواد الخصم", "Discount codes"),
                                   ("settings.manage", "settings", "الإعدادات", "Settings"),
                                   ("iam.user.manage", "users", "المستخدمون والصلاحيات", "Users & roles")]:
            if has_perm(u, perm, company=c) and slug not in [s for s, _ in extra]:
                extra.append((slug, L(request, ar, en)))
    ctx = {"menu": menu, "extra_menu": extra, "lang": getattr(request, "lang", "ar"), "dir": "rtl" if getattr(request, "lang", "ar") == "ar" else "ltr",
           "flash": request.session.pop("flash", None), "flash_error": request.session.pop("flash_error", None)}
    ctx.update(kw)
    return ctx


def _err(request, exc):
    if isinstance(exc, PermissionDeniedError):
        return L(request, "لا تملك صلاحية تنفيذ هذا الإجراء.", "You do not have permission for this action.")
    return exc.message_ar if getattr(request, "lang", "ar") == "ar" else exc.message_en


# ---------------- auth ----------------

def login_view(request):
    error = ""
    nxt = request.GET.get("next") or request.POST.get("next") or "/admin-panel/"
    if not nxt.startswith("/admin-panel/"):
        nxt = "/admin-panel/"
    if request.method == "POST":
        username = request.POST.get("username", "")[:150]
        since = timezone.now() - datetime.timedelta(minutes=LOCK_MINUTES)
        failures = AuditEvent.objects.filter(action="auth.staff_login.failed", object_id=username, at__gte=since).count()
        if failures >= MAX_FAILED_LOGINS:
            error = L(request, "تم إيقاف المحاولات مؤقتاً. حاول لاحقاً.", "Too many attempts. Try again later.")
            audit("auth.staff_login.locked", "User", username, outcome="denied", ip=request.META.get("REMOTE_ADDR"))
        else:
            user = authenticate(request, username=username, password=request.POST.get("password", ""))
            if user is not None and user.is_staff:
                login(request, user)  # session key rotated by Django; signal sets mfa_ok=False
                return redirect(f"/admin-panel/mfa/?next={nxt}")
            audit("auth.staff_login.failed", "User", username, outcome="denied", ip=request.META.get("REMOTE_ADDR"))
            error = L(request, "بيانات الدخول غير صحيحة.", "Incorrect login details.")
    return render(request, "admin/login.html", base_ctx(request, error=error, next=nxt))


def mfa_view(request):
    if not (request.user.is_authenticated and request.user.is_staff):
        return redirect("/admin-panel/login/")
    u = request.user
    nxt = request.GET.get("next") or request.POST.get("next") or "/admin-panel/"
    if not nxt.startswith("/admin-panel/"):
        nxt = "/admin-panel/"
    error, qr_svg, secret = "", "", ""
    if request.method == "POST":
        if iam.mfa_verify(u, request.POST.get("code", "")):
            request.session.cycle_key()
            request.session["mfa_ok"] = True
            request.session["sv"] = u.session_version
            return redirect(nxt)
        error = L(request, "الرمز غير صحيح.", "Invalid code.")
    if not u.mfa_enabled:
        uri = iam.mfa_begin(u)
        import qrcode
        import qrcode.image.svg
        buf = io.BytesIO()
        qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage).save(buf)
        qr_svg = buf.getvalue().decode()
        secret = u.mfa_secret  # shown only to the user themself, during enrolment
    return render(request, "admin/mfa.html", base_ctx(request, error=error, qr_svg=qr_svg, secret=secret, next=nxt, enrolled=u.mfa_enabled))


@require_POST
def logout_view(request):
    logout(request)
    return redirect("/admin-panel/login/")


def set_lang(request, lang):
    resp = redirect(request.GET.get("next") if (request.GET.get("next") or "").startswith("/admin-panel/") else "/admin-panel/")
    if lang in ("ar", "en"):
        resp.set_cookie("dac_lang", lang, max_age=31536000, samesite="Lax", httponly=True)
    return resp


# ---------------- dashboard ----------------

@staff_required
def dashboard(request):
    u = request.user
    today = timezone.localdate()
    try:
        f = datetime.date.fromisoformat(request.GET.get("from")) if request.GET.get("from") else today.replace(day=1)
        t = datetime.date.fromisoformat(request.GET.get("to")) if request.GET.get("to") else today
    except ValueError:
        f, t = today.replace(day=1), today
    data = reports.owner_dashboard(u, u.company, f, t)
    pending = []
    from .resources import RESOURCES
    for r in RESOURCES:
        if not has_perm(u, r.perm, company=u.company):
            continue
        for a in r.actions:
            if a.code in ("approve", "variance", "post", "confirm") and has_perm(u, a.perm, company=u.company):
                n = sum(1 for o in r.queryset(u)[:500] if a.when(o))
                if n:
                    pending.append((r.slug, L(request, r.ar, r.en), L(request, a.ar, a.en), n))
    low = []
    if has_perm(u, "inventory.stock.view", company=u.company):
        low = [row for row in reports.stock_report(u, u.company)["rows"] if row["below_reorder"]][:10]
    ledger_rows = [(label(k, _lg(request)), v, k.endswith("_pct")) for k, v in (data.get("ledger") or {}).items()]
    setup = _setup_checklist(request, u)
    return render(request, "admin/dashboard.html", base_ctx(request, d=data, ledger_rows=ledger_rows, pending=pending, low=low, f=f, t=t,
                                                            setup=setup))


def _setup_checklist(request, u):
    """Owner's 'finish setting up the store' list: each item links to the screen where it is filled in."""
    c = u.company
    items = []
    if has_perm(u, "settings.manage", company=c):
        items.append((bool(c.phone or c.email), "/admin-panel/company/",
                      L(request, "بيانات التواصل (هاتف، إيميل، عنوان) — تظهر في «اتصل بنا»", "Contact details (phone, email, address) — shown on Contact us")))
        items.append((c.legal_data_approved, "/admin-panel/company/",
                      L(request, "الاسم القانوني ورقم الرخصة واعتمادها — تظهر في الفواتير", "Legal name and licence, approved — shown on invoices")))
        items.append((bool(settings.DAC.get("EMAIL_ENABLED")), "/admin-panel/company/",
                      L(request, "خدمة البريد (رموز التفعيل ونسيت كلمة المرور) — تُضاف إعدادات SMTP في Render ← Environment",
                        "Email service (sign-up codes, forgot password) — add the SMTP settings in Render → Environment")))
    if has_perm(u, "cms.edit", company=c):
        for p in Page.objects.filter(company=c).exclude(slug="home").order_by("id"):
            done = cms.live_version(p) is not None and (p.kind != "legal" or p.approved_legal_text)
            items.append((done, f"/admin-panel/cms/{p.pk}/", L(request, f"صفحة «{p.title_ar}»", f"Page “{p.title_en}”")))
    return items


# ---------------- generic list / detail / action ----------------

@staff_required
def resource_list(request, slug):
    r = BY_SLUG.get(slug)
    if r is None:
        raise Http404
    require(request.user, r.perm, company=request.user.company)
    qs = r.queryset(request.user)
    q = request.GET.get("q", "").strip()[:80]
    if q and r.search:
        cond = Q()
        for f in r.search:
            cond |= Q(**{f"{f}__icontains": q})
        qs = qs.filter(cond)
    active = {}
    for f in r.filters:
        v = request.GET.get(f)
        if v not in (None, ""):
            qs = qs.filter(**{f: v in ("1", "true", "True") if v in ("1", "0", "true", "false", "True", "False") and f.startswith(("needs", "is_")) else v})
            active[f] = v
    if request.GET.get("export") == "csv":
        require(request.user, "reports.export", company=request.user.company)
        header = [L(request, ar, en) for _, ar, en in r.columns]
        rows = [[cell(o, c) for c, _, _ in r.columns] for o in qs[:50000]]
        audit("export.list", "resource", slug, actor=request.user, company=request.user.company, after={"rows": len(rows), "q": q, "filters": active})
        resp = HttpResponse(imports.to_csv(header, rows), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="{slug}-{timezone.localdate()}.csv"'
        return resp
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    rows = [(o, [cell(o, c, _lg(request)) for c, _, _ in r.columns]) for o in page.object_list]
    filter_choices = []
    for f in r.filters:
        field = r.model._meta.get_field(f)
        choices = [c for c, _ in field.choices] if field.choices else (["1", "0"] if field.get_internal_type() == "BooleanField" else
                                                                      list(qs.values_list(f, flat=True).distinct()[:30]))
        filter_choices.append((label(f, _lg(request)), f, [(c, label(c, _lg(request)) if not isinstance(c, bool) else ("✓" if c else "—"))
                                                            for c in choices], active.get(f, "")))
    qs_keep = "&".join(f"{k}={v}" for k, v in request.GET.items() if k != "page")
    return render(request, "admin/list.html", base_ctx(request, r=r, title=L(request, r.ar, r.en), headers=[L(request, ar, en) for _, ar, en in r.columns],
                                                       rows=rows, page=page, q=q, filter_choices=filter_choices, qs_keep=qs_keep,
                                                       can_export=has_perm(request.user, "reports.export", company=request.user.company),
                                                       new_link=_new_link(request, slug)))


# list page → its "create" form (shown only to users who may create)
NEW_FOR_LIST = {"suppliers": "supplier", "bills": "bill", "purchase-orders": "po", "transfers": "transfer", "counts": "count", "adjustments": "adjustment",
                "journals": "journal", "bank-accounts": "bank-account", "tax-rules": "tax-rule", "margin-exceptions": "margin-exception"}


def _new_link(request, slug):
    kind = NEW_FOR_LIST.get(slug)
    if not kind or not has_perm(request.user, FORMS[kind][2], company=request.user.company):
        return None
    return f"/admin-panel/new/{kind}/", L(request, FORMS[kind][0], FORMS[kind][1])


def _get_obj(request, r, pk):
    try:
        return r.queryset(request.user).get(pk=pk)
    except (r.model.DoesNotExist, ValueError):
        raise Http404  # other company / unknown → same answer


@staff_required
def resource_detail(request, slug, pk):
    r = BY_SLUG.get(slug)
    if r is None:
        raise Http404
    require(request.user, r.perm, company=request.user.company)
    obj = _get_obj(request, r, pk)
    u = request.user
    actions = [(a, L(request, a.ar, a.en), [(n, L(request, ar, en)) for n, ar, en in a.fields]) for a in r.actions
               if a.when(obj) and has_perm(u, a.perm, company=u.company)]
    fields = [(L(request, ar, en), cell(obj, c, _lg(request))) for c, ar, en in r.columns]
    history = AuditEvent.objects.filter(object_type=r.model.__name__, object_id=str(obj.pk)).order_by("-id")[:30]
    extra = {}
    if r.detail == "order":
        extra["lines"] = obj.lines.select_related("sku")
        extra["events"] = obj.events.order_by("id") if hasattr(obj, "events") else []
        extra["shipments"] = obj.shipments.all()
        extra["attempts"] = obj.payment_attempts.all()
        extra["show_pii"] = has_perm(u, "field.pii.view", company=u.company)
    if slug == "adjustments":
        extra["adj_lines"] = obj.lines.select_related("sku", "location")
    if slug == "returns":
        extra["ret_view_lines"] = obj.lines.select_related("invoice_line")
    if r.detail == "order":
        sl = obj.slot or {}
        extra["slot_text"] = f"{sl.get('date', '')} {str(sl.get('start', ''))[:5]}–{str(sl.get('end', ''))[:5]}" if sl else ""
    elif r.detail == "po":
        extra["po_lines"] = obj.lines.select_related("sku")
        extra["show_cost"] = has_perm(u, "field.cost.view", company=u.company)
    elif r.detail == "count":
        extra["count_lines"] = obj.lines.select_related("sku", "location")
        extra["show_expected"] = not obj.blind or has_perm(u, "inventory.count.approve", company=u.company)
    elif r.detail == "return":
        extra["return_lines"] = obj.lines.select_related("invoice_line")
    elif r.detail == "journal":
        extra["je_lines"] = obj.lines.select_related("account")
    elif r.detail == "shipment":
        extra["ship_lines"] = obj.lines.select_related("order_line__sku")
    return render(request, "admin/detail.html", base_ctx(request, r=r, obj=obj, title=f"{L(request, r.ar, r.en)} — {getattr(obj, 'number', None) or obj}", fields=fields,
                                                         actions=actions, history=history, **extra))


@staff_required
@require_POST
def resource_action(request, slug, pk, code):
    r = BY_SLUG.get(slug)
    if r is None:
        raise Http404
    obj = _get_obj(request, r, pk)
    action = next((a for a in r.actions if a.code == code), None)
    if action is None:
        raise Http404
    try:
        require(request.user, action.perm, company=request.user.company, obj_type=r.model.__name__, obj_id=str(obj.pk))
        if not action.when(obj):
            raise BusinessError("bad_state", "This action is not allowed in the current state", "هذا الإجراء غير مسموح في الحالة الحالية")
        action.run(request.user, obj, request.POST)
        request.session["flash"] = L(request, "تم تنفيذ الإجراء.", "Done.")
    except BusinessError as exc:
        request.session["flash_error"] = _err(request, exc)
    return redirect(f"/admin-panel/r/{slug}/{pk}/")


@staff_required
def shipment_packing_pdf(request, pk):
    from apps.sales.pdf import packing_list_pdf
    from apps.shipping.models import Shipment
    require(request.user, "sales.order.fulfil", company=request.user.company)
    s = get_object_or_404(Shipment, pk=pk, company=request.user.company)
    return HttpResponse(packing_list_pdf(s, getattr(request, "lang", "ar")), content_type="application/pdf")


# ---------------- create forms ----------------

def _parse_lines(text, n):
    """Textarea lines 'a, b, c' → list of tuples with n parts."""
    out = []
    for i, raw in enumerate((text or "").splitlines(), start=1):
        raw = raw.strip()
        if not raw:
            continue
        parts = [p.strip() for p in raw.replace("\t", ",").split(",")]
        if len(parts) < n:
            raise BusinessError("bad_line", f"Line {i}: expected {n} values", f"السطر {i}: يلزم {n} قيم")
        out.append(parts)
    if not out:
        raise BusinessError("no_lines", "Add at least one line", "أضف سطراً واحداً على الأقل")
    return out


def _sku(company, code):
    s = SKU.objects.filter(company=company, code=code).first()
    if s is None:
        raise BusinessError("sku_not_found", f"Unknown SKU {code}", f"صنف غير معروف {code}")
    return s


def _wh(company, code):
    w = Warehouse.objects.filter(company=company, code=code).first()
    if w is None:
        raise BusinessError("warehouse_not_found", f"Unknown warehouse {code}", f"مخزن غير معروف {code}")
    return w


FORMS = {
    "supplier": ("مورد جديد", "New supplier", "purchasing.supplier.edit",
                 [("code", "رمز المورد (حروف/أرقام، مثل SUP-1)", "Supplier code (e.g. SUP-1)", "text"),
                  ("name_ar", "الاسم بالعربي", "Name (Arabic)", "text"), ("name_en", "الاسم بالإنجليزي", "Name (English)", "text"),
                  ("contact_name", "الشخص المسؤول (اختياري)", "Contact person (optional)", "opt"),
                  ("phone", "الهاتف (اختياري)", "Phone (optional)", "opt"), ("email", "الإيميل (اختياري)", "E-mail (optional)", "opt"),
                  ("license_no", "رقم الرخصة التجارية (اختياري)", "Trade licence no. (optional)", "opt"),
                  ("payment_terms_days", "مدة السداد بالأيام (فاضي = 30، 0 = نقداً)", "Payment terms in days (0 = cash)", "opt")]),
    "bill": ("إدخال فاتورة مورد (على أمر شراء مستلَم)", "Enter supplier bill (against a received PO)", "purchasing.bill.create",
             [("po", "أمر الشراء المستلَم", "Received purchase order", "select:pos_to_bill"),
              ("supplier_invoice_ref", "رقم فاتورة المورد", "Supplier invoice no.", "text"), ("bill_date", "تاريخ الفاتورة", "Bill date", "date"),
              ("total_override", "إجمالي الفاتورة إن اختلف عن المستلَم (اختياري)", "Bill total if different from received (optional)", "opt")]),
    "po": ("أمر شراء جديد", "New purchase order", "purchasing.po.create",
           [("supplier", "رمز المورد", "Supplier code", "select:suppliers"), ("warehouse", "المخزن", "Warehouse", "select:warehouses"),
            ("lines", "الأسطر: SKU, الكمية بالحبة, تكلفة الحبة", "Lines: SKU, qty in pieces, unit cost", "textarea")]),
    "transfer": ("تحويل مخزني", "Stock transfer", "inventory.transfer.create",
                 [("from", "من مخزن", "From warehouse", "select:warehouses"), ("to", "إلى مخزن", "To warehouse", "select:warehouses"),
                  ("lines", "الأسطر: SKU, الكمية", "Lines: SKU, qty", "textarea")]),
    "count": ("جرد دوري", "Cycle count", "inventory.count.create",
              [("warehouse", "المخزن", "Warehouse", "select:warehouses"), ("skus", "رموز الأصناف (سطر لكل صنف)", "SKU codes (one per line)", "textarea")]),
    "adjustment": ("طلب تسوية مخزون", "Stock adjustment request", "inventory.adjust.request",
                   [("warehouse", "المخزن", "Warehouse", "select:warehouses"), ("kind", "النوع", "Kind", "select:adj_kinds"),
                    ("reason", "السبب", "Reason", "text"), ("lines", "الأسطر: SKU, الكمية (+/-), تكلفة الحبة", "Lines: SKU, qty (+/-), unit cost", "textarea")]),
    "journal": ("قيد يدوي (مسودة)", "Manual journal (draft)", "ledger.journal.create",
                [("date", "التاريخ", "Date", "date"), ("memo", "البيان", "Memo", "text"),
                 ("lines", "الأسطر: رمز الحساب, مدين, دائن, بيان", "Lines: account code, debit, credit, memo", "textarea")]),
    "price": ("تعديل سعر", "Change price", "pricing.price.edit",
              [("price_list", "قائمة الأسعار", "Price list", "select:price_lists"), ("sku", "SKU", "SKU", "text"),
               ("unit", "الوحدة (unit/pack/carton)", "Unit (unit/pack/carton)", "text"), ("price", "السعر", "Price", "text"),
               ("compare_at", "السعر قبل الخصم (اختياري، حقيقي فقط)", "Compare-at price (optional, genuine only)", "opt")]),
    "margin-exception": ("طلب استثناء هامش", "Margin exception request", "pricing.price.edit",
                         [("sku", "SKU", "SKU", "text"), ("min_unit_price", "أدنى سعر للحبة", "Min price per piece", "text"),
                          ("reason", "السبب", "Reason", "text"), ("valid_to", "حتى تاريخ", "Valid to", "date")]),
    "bank-account": ("حساب بنك مورد (يحتاج اعتماداً مستقلاً)", "Supplier bank account (needs independent approval)", "purchasing.bank.propose",
                     [("supplier", "المورد", "Supplier", "select:suppliers"), ("bank_name", "البنك", "Bank", "text"),
                      ("iban", "IBAN", "IBAN", "text"), ("account_name", "اسم الحساب", "Account name", "text")]),
    "tax-rule": ("اقتراح قاعدة ضريبة (لا تسري قبل الاعتماد)", "Propose tax rule (not effective before approval)", "tax.rule.propose",
                 [("tax_class", "الفئة الضريبية", "Tax class", "select:tax_classes"), ("name", "الاسم", "Name", "text"),
                  ("rate", "النسبة (0.05 = 5٪)", "Rate (0.05 = 5%)", "text"), ("inclusive", "شاملة للسعر (1/0)", "Price-inclusive (1/0)", "text"),
                  ("valid_from", "يسري من (مستقبلي)", "Valid from (future)", "date"), ("legal_basis", "السند القانوني", "Legal basis", "text")]),
}


def _options(company, kind):
    if kind == "suppliers":
        return [(s.code, f"{s.code} — {s.name_en}") for s in Supplier.objects.filter(company=company)]
    if kind == "warehouses":
        return [(w.code, f"{w.code} — {w.name_en}") for w in Warehouse.objects.filter(company=company)]
    if kind == "price_lists":
        return [(str(p.pk), f"{p.name} ({p.kind})") for p in PriceList.objects.filter(company=company, active=True)]
    if kind == "tax_classes":
        return [(t.code, f"{t.code} — {t.name_en}") for t in TaxClass.objects.filter(company=company)]
    if kind == "pos_to_bill":
        return [(str(p.pk), f"{p.number} — {p.supplier.name_ar} — {p.total} KWD") for p in
                PurchaseOrder.objects.filter(company=company, status__in=("partially_received", "received")).select_related("supplier").order_by("-id")]
    if kind == "adj_kinds":
        return [("damage", "damage"), ("loss", "loss"), ("found", "found"), ("opening", "opening"), ("correction", "correction")]
    return []


def _submit_form(u, c, kind, f):
    if kind == "supplier":
        code = (f.get("code") or "").strip().upper()[:30]
        if not code or not (f.get("name_ar") or "").strip() or not (f.get("name_en") or "").strip():
            raise BusinessError("required", "Code and both names are required", "الرمز والاسمين مطلوبين")
        if Supplier.objects.filter(company=c, code=code).exists():
            raise BusinessError("duplicate", "This supplier code already exists", "رمز المورد موجود مسبقاً")
        terms = int(f.get("payment_terms_days") or 30)
        if not 0 <= terms <= 365:
            raise ValueError("terms")
        s = Supplier.objects.create(company=c, code=code, name_ar=f["name_ar"].strip()[:200], name_en=f["name_en"].strip()[:200],
                                    contact_name=(f.get("contact_name") or "").strip()[:120], phone=(f.get("phone") or "").strip()[:30],
                                    email=(f.get("email") or "").strip()[:254], license_no=(f.get("license_no") or "").strip()[:60],
                                    payment_terms_days=terms)
        audit("purchasing.supplier.create", "Supplier", s.pk, actor=u, company=c, after={"code": code})
        return "/admin-panel/r/suppliers/"
    if kind == "bill":
        require(u, "purchasing.bill.create", company=c)
        po = PurchaseOrder.objects.get(company=c, pk=int(f.get("po")), status__in=("partially_received", "received"))
        _bill_from_po(u, po, f)
        return "/admin-panel/r/bills/"
    if kind == "po":
        lines = [(_sku(c, a), int(b), D(cst)) for a, b, cst in (p[:3] for p in _parse_lines(f.get("lines"), 3))]
        po = pur.create_po(u, c, Supplier.objects.get(company=c, code=f.get("supplier")), _wh(c, f.get("warehouse")), lines)
        return f"/admin-panel/r/purchase-orders/{po.pk}/"
    if kind == "transfer":
        t = inv.create_transfer(u, c, _wh(c, f.get("from")), _wh(c, f.get("to")),
                                [(_sku(c, a), int(b)) for a, b in (p[:2] for p in _parse_lines(f.get("lines"), 2))])
        return f"/admin-panel/r/transfers/{t.pk}/"
    if kind == "count":
        cc = inv.open_count(u, c, _wh(c, f.get("warehouse")), [_sku(c, p[0]) for p in _parse_lines(f.get("skus"), 1)])
        return f"/admin-panel/r/counts/{cc.pk}/"
    if kind == "adjustment":
        lines = [{"sku": _sku(c, a), "qty": int(b), "unit_cost": D(cst)} for a, b, cst in (p[:3] for p in _parse_lines(f.get("lines"), 3))]
        adj = inv.create_adjustment(u, c, _wh(c, f.get("warehouse")), f.get("kind") or "correction", lines, reason=(f.get("reason") or "")[:300])
        return f"/admin-panel/r/adjustments/{adj.pk}/"
    if kind == "journal":
        lines = []
        for p in _parse_lines(f.get("lines"), 3):
            acc = Account.objects.filter(company=c, code=p[0], is_group=False).first()
            if acc is None:
                raise BusinessError("account_not_found", f"Unknown account {p[0]}", f"حساب غير معروف {p[0]}")
            lines.append(ledger.Line(account=acc, debit=D(p[1] or "0"), credit=D(p[2] or "0"), memo=p[3] if len(p) > 3 else ""))
        d = datetime.date.fromisoformat(f.get("date")) if f.get("date") else timezone.localdate()
        je = ledger.create_manual(u, c, d, (f.get("memo") or "")[:300], lines)
        return f"/admin-panel/r/journals/{je.pk}/"
    if kind == "price":
        sku = _sku(c, f.get("sku", "").strip())
        su = sku.sell_units.filter(unit=(f.get("unit") or "unit").strip()).first()
        if su is None:
            raise BusinessError("unit_not_found", "Unknown unit", "وحدة غير معروفة")
        pl = get_object_or_404(PriceList, company=c, pk=f.get("price_list"))
        pricing.set_price(u, pl, su, D(f.get("price")), compare_at=D(f["compare_at"]) if f.get("compare_at") else None)
        return "/admin-panel/r/margin-exceptions/"
    if kind == "margin-exception":
        vt = timezone.make_aware(datetime.datetime.combine(datetime.date.fromisoformat(f.get("valid_to")), datetime.time(23, 59)))
        pricing.request_margin_exception(u, _sku(c, f.get("sku", "").strip()), D(f.get("min_unit_price")), (f.get("reason") or "")[:300], vt)
        return "/admin-panel/r/margin-exceptions/"
    if kind == "bank-account":
        pur.propose_bank_account(u, Supplier.objects.get(company=c, code=f.get("supplier")), f.get("bank_name", "")[:100],
                                 f.get("iban", "").replace(" ", "")[:40], f.get("account_name", "")[:150])
        return "/admin-panel/r/bank-accounts/"
    if kind == "tax-rule":
        start = timezone.make_aware(datetime.datetime.combine(datetime.date.fromisoformat(f.get("valid_from")), datetime.time(0, 0)))
        tax.propose_rule(u, c, TaxClass.objects.get(company=c, code=f.get("tax_class")), f.get("name", "VAT")[:100], D(f.get("rate")),
                         f.get("inclusive") == "1", start, legal_basis=f.get("legal_basis", "")[:300])
        return "/admin-panel/r/tax-rules/"
    raise Http404


@staff_required
def create_form(request, kind):
    if kind not in FORMS:
        raise Http404
    ar, en, perm, fields = FORMS[kind]
    require(request.user, perm, company=request.user.company)
    error = ""
    if request.method == "POST":
        try:
            with transaction.atomic():
                return redirect(_submit_form(request.user, request.user.company, kind, request.POST))
        except BusinessError as exc:
            error = _err(request, exc)
        except (ValueError, ArithmeticError, TypeError, Supplier.DoesNotExist, TaxClass.DoesNotExist, PurchaseOrder.DoesNotExist):
            error = L(request, "قيمة غير صالحة في النموذج.", "Invalid value in the form.")
    rendered = [(name, L(request, far, fen), typ, _options(request.user.company, typ.split(":")[1]) if typ.startswith("select:") else None,
                 request.POST.get(name, "")) for name, far, fen, typ in fields]
    return render(request, "admin/form.html", base_ctx(request, title=L(request, ar, en), fields=rendered, error=error))


# ---------------- reports ----------------

REPORT_LIST = [("trial-balance", "ميزان المراجعة", "Trial balance", "reports.finance"),
               ("profit-and-loss", "قائمة الدخل", "Profit & loss", "reports.finance"),
               ("balance-sheet", "الميزانية", "Balance sheet", "reports.finance"),
               ("general-ledger", "دفتر الأستاذ", "General ledger", "reports.finance"),
               ("ap-aging", "أعمار الدائنين", "AP aging", "reports.finance"),
               ("ar-aging", "أعمار المدينين", "AR aging", "reports.finance"),
               ("inventory-vs-gl", "المخزون مقابل الأستاذ", "Inventory vs GL", "reports.finance"),
               ("sales", "المبيعات", "Sales", "reports.sales"),
               ("stock", "المخزون", "Stock", "inventory.stock.view"),
               ("expiry", "قرب انتهاء الصلاحية", "Near expiry", "reports.inventory"),
               ("reorder", "اقتراحات إعادة الطلب", "Reorder suggestions", "reports.inventory"),
               ("below-margin", "أقل من الهامش", "Below margin", "pricing.price.view")]


@staff_required
def reports_view(request, name=None):
    u = request.user
    available = [(n, L(request, ar, en)) for n, ar, en, p in REPORT_LIST if has_perm(u, p, company=u.company)]
    if not available:
        raise PermissionDeniedError("reports")
    data, error = None, ""
    if name:
        from apps.api.views import REPORTS, report_dates
        if name not in REPORTS:
            raise Http404
        perm = next(p for n, _, _, p in REPORT_LIST if n == name)
        require(u, perm, company=u.company)
        try:
            f, t = report_dates(request)
            data = REPORTS[name](u, u.company, f, t, request)
        except BusinessError as exc:
            error = _err(request, exc)
    rows = (data or {}).get("rows") or (data or {}).get("groups") or []
    if isinstance(rows, dict):
        rows = [dict(r, section=k) for k, v in rows.items() for r in v]
    lg = _lg(request)
    keys = sorted({k for r in rows for k in r}) if rows else []
    cols = [(k, label(k, lg)) for k in keys]
    rows = [[(label(r.get(k), lg) if k in ("status", "state", "type", "kind", "section") and isinstance(r.get(k), str) else r.get(k))
             for k in keys] for r in rows]
    summary = {label(k, lg): (label(v, lg) if isinstance(v, str) and (v in ("ok", "balanced") or k == "report") else v)
               for k, v in (data or {}).items() if k not in ("rows", "groups") and not isinstance(v, (list, dict))}
    totals = {label(k, lg): v for k, v in ((data or {}).get("totals") or {}).items()}
    return render(request, "admin/reports.html", base_ctx(request, available=available, name=name, data=data, rows=rows, cols=cols,
                                                          summary=summary, totals=totals, error=error, qs=request.GET.urlencode(),
                                                          can_export=has_perm(u, "reports.export", company=u.company)))


# ---------------- imports ----------------

@staff_required
def imports_view(request):
    u = request.user
    if not (has_perm(u, "catalog.import.run", company=u.company) or has_perm(u, "inventory.import.run", company=u.company)):
        raise PermissionDeniedError("imports")
    error = ""
    if request.method == "POST":
        try:
            if request.POST.get("job"):
                job = get_object_or_404(ImportJob, pk=request.POST["job"], company=u.company)
                if request.POST.get("do") == "validate":
                    imports.validate(job, u)
                else:
                    imports.queue_commit(job, u)
                    request.session["flash"] = L(request, "تمت جدولة التنفيذ في الخلفية.", "Queued for background processing.")
            else:
                f = request.FILES.get("file")
                if not f:
                    raise BusinessError("file_required", "Upload a file", "ارفع ملفاً")
                wh = Warehouse.objects.filter(company=u.company, code=request.POST.get("warehouse", "")).first()
                job = imports.upload(u, u.company, request.POST.get("kind", "products"), request.POST.get("mode", "create_only"),
                                     f.read(imports.MAX_BYTES + 1), f.name, wh)
                imports.validate(job, u)
            return redirect("/admin-panel/imports/")
        except BusinessError as exc:
            error = _err(request, exc)
    jobs = ImportJob.objects.filter(company=u.company).order_by("-id")[:30]
    return render(request, "admin/imports.html", base_ctx(request, jobs=jobs, error=error,
                                                          warehouses=Warehouse.objects.filter(company=u.company)))


@staff_required
def import_template(request, kind):
    data = imports.product_template_csv() if kind == "products" else imports.stock_template_csv()
    resp = HttpResponse(data, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="template-{kind}.csv"'
    return resp


# ---------------- settings ----------------

@staff_required
def settings_view(request):
    u = request.user
    require(u, "settings.manage", company=u.company)
    error = ""
    if request.method == "POST":
        key = request.POST.get("key", "")
        if key not in DEFAULT_SETTINGS:
            raise Http404
        try:
            value = json.loads(request.POST.get("value", ""))
            eff = request.POST.get("effective_from")
            eff = timezone.make_aware(datetime.datetime.fromisoformat(eff)) if eff else None
            if type(value) is not type(DEFAULT_SETTINGS[key]) and not (isinstance(DEFAULT_SETTINGS[key], str) and isinstance(value, (int, float))):
                raise ValueError("type")
            if isinstance(DEFAULT_SETTINGS[key], str) and not isinstance(value, str):
                value = str(value)
            set_setting(key, value, u, company=u.company, effective_from=eff, reason=request.POST.get("reason", "")[:300])
            request.session["flash"] = L(request, "تم حفظ الإعداد مع سجل الإصدار.", "Setting saved with version history.")
            return redirect("/admin-panel/settings/")
        except (ValueError, json.JSONDecodeError):
            error = L(request, "قيمة غير صالحة (JSON بنفس نوع القيمة الافتراضية).", "Invalid value (JSON of the same type as the default).")
        except BusinessError as exc:
            error = _err(request, exc)
    rows = [(k, label(k, _lg(request)), json.dumps(get_setting(k, u.company), ensure_ascii=False), json.dumps(v, ensure_ascii=False),
             Setting.objects.filter(key=k, company=u.company).order_by("-version")[:5]) for k, v in DEFAULT_SETTINGS.items()]
    return render(request, "admin/settings.html", base_ctx(request, rows=rows, error=error))


# ---------------- product stock ----------------

STOCK_REASONS = [("correction", "جرد فعلي / تصحيح الكمية", "Physical count / correction"),
                 ("opening", "رصيد افتتاحي (بضاعة موجودة قبل النظام)", "Opening stock (goods held before the system)"),
                 ("damage", "تالف / منتهي", "Damaged / expired")]


def _stock_rows(company, wh, q="", status=""):
    from apps.catalog.models import SKU
    from apps.inventory.models import StockAdjustment, StockLevel
    skus = SKU.objects.filter(company=company).select_related("product").order_by("product__name_ar", "code")
    if q:
        skus = skus.filter(Q(code__icontains=q) | Q(product__name_ar__icontains=q) | Q(product__name_en__icontains=q) |
                           Q(sell_units__barcode=q)).distinct()
    levels = {lv.sku_id: lv for lv in StockLevel.objects.filter(warehouse=wh, sku__company=company)}
    pending = set(StockAdjustment.objects.filter(company=company, warehouse=wh, status="draft")
                  .values_list("lines__sku_id", flat=True))
    rows = []
    for sku in skus:
        lv = levels.get(sku.pk)
        on_hand = lv.on_hand_sellable if lv else 0
        reserved = lv.reserved if lv else 0
        avail = inv.available(sku, wh, lv) if lv else 0
        state = "out" if avail <= 0 else ("low" if avail <= sku.reorder_point else "ok")
        if status and status != state:
            continue
        rows.append({"sku": sku, "on_hand": on_hand, "reserved": reserved, "available": avail, "state": state,
                     "site": sku.product.in_stock, "pending": sku.pk in pending})
    return rows


@staff_required
def stock_view(request):
    """Per-product quantities, what the store shows, and a quick 'set actual quantity' request (maker ≠ checker)."""
    from apps.inventory.models import StockQuant
    u = request.user
    require(u, "inventory.stock.view", company=u.company)
    whs = list(Warehouse.objects.filter(company=u.company, active=True).order_by("id"))
    if not whs:
        raise Http404
    wh = next((w for w in whs if str(w.pk) == (request.POST.get("warehouse") or request.GET.get("warehouse") or "")), whs[0])
    show_cost = has_perm(u, "field.cost.view", company=u.company)
    can_request = has_perm(u, "inventory.adjust.request", company=u.company, warehouse=wh)
    error = ""
    if request.method == "POST":
        try:
            if not can_request:
                raise PermissionDeniedError("perm", "inventory.adjust.request")
            sku = get_object_or_404(SKU, pk=request.POST.get("sku"), company=u.company)
            reason = request.POST.get("reason", "correction")
            if reason not in [r[0] for r in STOCK_REASONS]:
                raise BusinessError("reason", "Choose a reason", "اختر السبب")
            raw = request.POST.get("actual", "").strip()
            if not raw.isdigit():
                raise BusinessError("qty", "Enter the actual quantity in pieces (0 or more)", "اكتب الكمية الفعلية بالحبة (صفر أو أكثر)")
            actual = int(raw)
            note = request.POST.get("note", "").strip()[:200]
            quants = list(StockQuant.objects.filter(sku=sku, location__warehouse=wh, location__kind="sellable", qty__gt=0)
                          .select_related("lot", "location").order_by("lot__expiry_date", "id"))
            on_hand = sum(qt.qty for qt in quants)
            delta = actual - on_hand
            if delta == 0:
                raise BusinessError("same", "The quantity is already correct", "الكمية صحيحة أصلاً، لا يوجد فرق")
            lines = []
            if delta > 0:
                cost_raw = request.POST.get("unit_cost", "").strip()
                cost = D(cost_raw) if (cost_raw and show_cost) else inv.avg_cost(u.company, sku)
                if cost <= 0:  # stock ran out: fall back to the last known incoming cost
                    from apps.inventory.models import StockMove
                    last = StockMove.objects.filter(company=u.company, sku=sku, qty__gt=0, unit_cost__gt=0).order_by("-id").first()
                    cost = D(last.unit_cost) if last else D(0)
                if cost <= 0:
                    raise BusinessError("cost", "Enter the unit cost (no cost on record for this item yet)",
                                        "اكتب تكلفة الحبة (لا توجد تكلفة سابقة لهذا الصنف)")
                lines.append({"sku": sku, "qty": delta, "unit_cost": cost})
            else:
                need = -delta  # take from the earliest-expiring lots first
                for qt in quants:
                    take = min(need, qt.qty)
                    lines.append({"sku": sku, "qty": -take, "location": qt.location, "lot": qt.lot.code if qt.lot else ""})
                    need -= take
                    if not need:
                        break
            kind = {"correction": "adjustment"}.get(reason, reason)
            adj = inv.create_adjustment(u, u.company, wh, kind, lines,
                                        reason=f"{reason}: {sku.code} {on_hand} → {actual}" + (f" — {note}" if note else ""))
            request.session["flash"] = L(request, f"تم إرسال طلب التعديل {adj.number} للاعتماد. الكمية تتغير بعد اعتماد شخص آخر.",
                                         f"Adjustment {adj.number} sent for approval. Stock changes once another person approves it.")
            return redirect(f"/admin-panel/stock/?warehouse={wh.pk}&q={request.GET.get('q', '')}")
        except BusinessError as exc:
            error = _err(request, exc)
        except PermissionDeniedError as exc:
            error = _err(request, exc)
    q = request.GET.get("q", "").strip()[:80]
    status = request.GET.get("status", "")
    rows = _stock_rows(u.company, wh, q, status if status in ("out", "low", "ok") else "")
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    counts = {"out": 0, "low": 0, "ok": 0}
    for r in (rows if not (q or status) else _stock_rows(u.company, wh)):
        counts[r["state"]] += 1
    return render(request, "admin/stock.html", base_ctx(request, whs=whs, wh=wh, page=page, q=q, status=status, error=error,
                                                        counts=counts, reasons=STOCK_REASONS, show_cost=show_cost,
                                                        can_request=can_request))


# ---------------- company details ----------------

COMPANY_FIELDS = [("legal_name_ar", 200), ("legal_name_en", 200), ("commercial_license_no", 60), ("tax_registration_no", 60),
                  ("address_ar", 500), ("address_en", 500), ("phone", 30), ("email", 254)]


@staff_required
def company_view(request):
    """Owner fills in the company's legal and contact data. Invoices snapshot it at issue time, so later edits never
    change documents already issued."""
    u = request.user
    require(u, "settings.manage", company=u.company)
    company = u.company
    error = ""
    if request.method == "POST":
        data = {f: request.POST.get(f, "").strip()[:n] for f, n in COMPANY_FIELDS}
        approved = request.POST.get("legal_data_approved") == "1"
        try:
            if not data["legal_name_ar"] or not data["legal_name_en"]:
                raise BusinessError("name", "Legal name is required", "الاسم القانوني بالعربي والإنجليزي مطلوب")
            if data["email"]:
                from django.core.exceptions import ValidationError
                from django.core.validators import validate_email
                try:
                    validate_email(data["email"])
                except ValidationError:
                    raise BusinessError("email", "Invalid email", "البريد الإلكتروني غير صالح")
            if data["phone"] and not all(ch.isdigit() or ch in "+ -" for ch in data["phone"]):
                raise BusinessError("phone", "Invalid phone", "رقم الهاتف غير صالح")
            if approved and not (data["commercial_license_no"] and "pending" not in data["legal_name_en"].lower()
                                 and "بانتظار" not in data["legal_name_ar"]):
                raise BusinessError("approve", "Enter the real legal name and licence number before approving",
                                    "اكتب الاسم القانوني الفعلي ورقم الرخصة قبل الاعتماد")
            before = {f: getattr(company, f) for f, _ in COMPANY_FIELDS} | {"legal_data_approved": company.legal_data_approved}
            for f, _ in COMPANY_FIELDS:
                setattr(company, f, data[f])
            company.legal_data_approved = approved
            after = {f: getattr(company, f) for f, _ in COMPANY_FIELDS} | {"legal_data_approved": approved}
            with transaction.atomic():
                company.save()
                audit("company.update", "Company", company.pk, actor=u, company=company, before=before, after=after)
            request.session["flash"] = L(request, "تم حفظ بيانات الشركة.", "Company details saved.")
            return redirect("/admin-panel/company/")
        except BusinessError as exc:
            error = _err(request, exc)
            for f, _ in COMPANY_FIELDS:
                setattr(company, f, data[f])
            company.legal_data_approved = approved
    return render(request, "admin/company.html", base_ctx(request, c=company, error=error))


# ---------------- payment methods ----------------

@staff_required
def payments_view(request):
    """Owner switches payment methods on/off. Keys live in Render → Environment only; this page shows whether each
    key is present (never its value) and the webhook address to paste into the provider's dashboard."""
    from apps.payments import services as pay
    u = request.user
    require(u, "settings.manage", company=u.company)
    error = ""
    if request.method == "POST":
        codes = [c for c in request.POST.getlist("methods")]
        order = [c for c in ("myfatoorah", "tap", "upayments", "hesabe", "cod", "sandbox") if c in codes]
        first = request.POST.get("default", "")
        if first in order:
            order.remove(first)
            order.insert(0, first)
        try:
            pay.set_methods(u, u.company, order)
            request.session["flash"] = L(request, "تم حفظ طرق الدفع.", "Payment methods saved.")
            return redirect("/admin-panel/payments/")
        except BusinessError as exc:
            error = _err(request, exc)
    rows = pay.method_rows(u.company)
    active = pay.enabled_methods(u.company)
    base = request.build_absolute_uri("/").rstrip("/")
    for r in rows:
        r["webhook"] = f"{base}/api/v1/webhooks/payments/{r['code']}" if r["online"] and r["code"] != "sandbox" else ""
        r["default"] = bool(active) and active[0] == r["code"]
    return render(request, "admin/payments.html", base_ctx(request, rows=rows, active=active, error=error,
                                                           production=settings.DAC["ENVIRONMENT"] == "production"))


# ---------------- discount codes ----------------

@staff_required
def coupons_view(request):
    from datetime import datetime, time

    from apps.pricing import services as pricing
    from apps.pricing.models import Coupon
    u = request.user
    require(u, "pricing.coupon.manage", company=u.company)
    error, form = "", {}
    if request.method == "POST":
        op = request.POST.get("op")
        try:
            if op in ("banner_on", "banner_off"):
                c = get_object_or_404(Coupon, pk=request.POST.get("id"), company=u.company)
                pricing.set_coupon_banner(u, c, op == "banner_on")
                request.session["flash"] = L(request, f"الكود {c.code} {'صار يطلع' if op == 'banner_on' else 'انشال من'} الشريط اللي فوق الموقع.",
                                             f"Code {c.code} {'now shows in' if op == 'banner_on' else 'removed from'} the site's top strip.")
                return redirect("/admin-panel/coupons/")
            if op in ("on", "off"):
                c = get_object_or_404(Coupon, pk=request.POST.get("id"), company=u.company)
                pricing.set_coupon_active(u, c, op == "on")
                request.session["flash"] = L(request, f"تم {'تفعيل' if op == 'on' else 'إيقاف'} الكود {c.code}.",
                                             f"Code {c.code} {'activated' if op == 'on' else 'stopped'}.")
                return redirect("/admin-panel/coupons/")
            form = request.POST
            def _int(name):
                v = (request.POST.get(name) or "").strip()
                if not v:
                    return None
                if not v.isdigit() or int(v) < 1:
                    raise BusinessError("coupon_value", "Enter a whole number of 1 or more", "أدخل رقماً صحيحاً من 1 وفوق")
                return int(v)
            vt = (request.POST.get("valid_to") or "").strip()
            valid_to = None
            if vt:
                try:
                    valid_to = timezone.make_aware(datetime.combine(datetime.strptime(vt, "%Y-%m-%d").date(), time(23, 59, 59)))
                except ValueError:
                    raise BusinessError("coupon_value", "Invalid end date", "تاريخ الانتهاء غير صحيح") from None
            c = pricing.create_coupon(u, u.company, request.POST.get("code"), request.POST.get("kind"), request.POST.get("value"),
                                      request.POST.get("min_basket"), _int("max_uses"), _int("max_uses_per_customer"),
                                      request.POST.get("first_order_only") == "1", valid_to,
                                      show_in_banner=request.POST.get("show_in_banner") == "1")
            request.session["flash"] = L(request, f"تم إنشاء الكود {c.code} — جرّبه الحين في سلة الموقع.",
                                         f"Code {c.code} created — try it in the store cart now.")
            return redirect("/admin-panel/coupons/")
        except BusinessError as exc:
            error = _err(request, exc)
    coupons = Coupon.objects.filter(company=u.company).order_by("-active", "-valid_from")
    now = timezone.now()
    for c in coupons:
        c.expired = bool(c.valid_to and c.valid_to <= now)
        c.used_up = c.max_uses is not None and c.uses_count >= c.max_uses
    return render(request, "admin/coupons.html", base_ctx(request, coupons=coupons, error=error, form=form))


# ---------------- users ----------------

@staff_required
def users_view(request):
    u = request.user
    require(u, "iam.user.manage", company=u.company)
    error = ""
    if request.method == "POST":
        try:
            op = request.POST.get("op")
            if op == "invite":
                import secrets
                username = request.POST.get("username", "").strip()[:150]
                if not username or User.objects.filter(username__iexact=username).exists():
                    raise BusinessError("username", "Username empty or taken", "اسم المستخدم فارغ أو مستخدم")
                temp = secrets.token_urlsafe(12)
                with transaction.atomic():
                    new = User.objects.create_user(username=username, password=temp, company=u.company, is_staff=True,
                                                   email=request.POST.get("email", "")[:254])
                    audit("iam.user.invite", "User", new.pk, actor=u, company=u.company)
                # One-time display to the inviting admin only; never logged or e-mailed by the system.
                request.session["flash"] = L(request, f"تم إنشاء المستخدم. كلمة مرور مؤقتة لمرة واحدة: {temp} — سلّمها بقناة آمنة.",
                                             f"User created. One-time temporary password: {temp} — hand it over through a secure channel.")
            elif op == "role":
                target = get_object_or_404(User, pk=request.POST.get("user"), company=u.company)
                override = None
                if request.POST.get("sod_override_by"):
                    override = get_object_or_404(User, username=request.POST["sod_override_by"], company=u.company)
                iam.assign_role(u, target, request.POST.get("role"), u.company, sod_override_by=override)
                request.session["flash"] = L(request, "تم منح الدور.", "Role granted.")
            elif op == "deactivate":
                target = get_object_or_404(User, pk=request.POST.get("user"), company=u.company)
                if target.pk == u.pk:
                    raise BusinessError("self", "You cannot deactivate yourself", "لا يمكنك تعطيل حسابك")
                iam.deactivate_user(u, target, request.POST.get("reason", "")[:300] or "deactivated")
                request.session["flash"] = L(request, "تم تعطيل المستخدم وإنهاء جلساته.", "User deactivated and sessions revoked.")
            return redirect("/admin-panel/users/")
        except BusinessError as exc:
            error = _err(request, exc)
    users = User.objects.filter(company=u.company).order_by("username").prefetch_related("role_grants__role")
    for usr in users:
        usr.role_labels = [L(request, *ROLE_NAMES[g.role.code]) if g.role.code in ROLE_NAMES else g.role.code
                           for g in usr.role_grants.all() if g.active]
    roles = [(code, L(request, *ROLE_NAMES[code])) for code in Role.objects.values_list("code", flat=True) if code in ROLE_NAMES]
    return render(request, "admin/users.html", base_ctx(request, users=users, roles=roles, error=error,
                                                        can_assign=has_perm(u, "iam.role.assign", company=u.company)))


# ---------------- CMS ----------------

CMS_TEXT_MAX = 20000


def _cms_simple_save(request, u, page):
    """Plain-text editor for content pages: titles + Arabic/English text, saved as a 'text' block.
    Non-text blocks of the latest version (FAQ, banners...) are kept as they are."""
    title_ar = request.POST.get("title_ar", "").strip()[:200]
    title_en = request.POST.get("title_en", "").strip()[:200]
    text_ar = request.POST.get("text_ar", "").replace("\r\n", "\n").strip()
    text_en = request.POST.get("text_en", "").replace("\r\n", "\n").strip()
    if not title_ar or not title_en:
        raise BusinessError("title", "Both titles are required", "العنوان بالعربي والإنجليزي مطلوب")
    if not text_ar and page.slug != "contact":
        raise BusinessError("text", "Arabic text is required", "النص العربي مطلوب")
    if len(text_ar) > CMS_TEXT_MAX or len(text_en) > CMS_TEXT_MAX:
        raise BusinessError("text_long", "Text is too long", "النص طويل جداً")
    latest = page.versions.order_by("-version").first()
    others = [b for b in (latest.blocks if latest else []) if isinstance(b, dict) and b.get("type") != "text"]
    blocks = ([{"type": "text", "text_ar": text_ar, "text_en": text_en}] if (text_ar or text_en) else []) + others
    before = {"title_ar": page.title_ar, "title_en": page.title_en, "approved_legal_text": page.approved_legal_text}
    can_publish = has_perm(u, "cms.publish", company=u.company)
    with transaction.atomic():
        page.title_ar, page.title_en = title_ar, title_en
        if page.kind == "legal" and can_publish:
            page.approved_legal_text = request.POST.get("approved_legal_text") == "1"
        page.save(update_fields=["title_ar", "title_en", "approved_legal_text"])
        v = cms.save_draft(u, page, blocks, request.POST.get("note", "")[:200] or "text editor")
        if can_publish and request.POST.get("publish_now") == "1":
            cms.publish(u, v)
        after = {"title_ar": page.title_ar, "title_en": page.title_en, "approved_legal_text": page.approved_legal_text}
        if after != before:
            audit("cms.page.update", "Page", page.pk, actor=u, company=u.company, before=before, after=after)


@staff_required
def cms_view(request, page_id=None):
    u = request.user
    require(u, "cms.edit", company=u.company)
    pages = Page.objects.filter(company=u.company).order_by("id")
    page = get_object_or_404(Page, pk=page_id, company=u.company) if page_id else None
    error = ""
    if page and request.method == "POST":
        try:
            op = request.POST.get("op")
            if op == "simple":
                _cms_simple_save(request, u, page)
            elif op == "draft":
                try:
                    blocks = json.loads(request.POST.get("blocks", ""))
                except json.JSONDecodeError:
                    raise BusinessError("json", "Blocks must be valid JSON", "المحتوى يجب أن يكون JSON صالحاً")
                cms.save_draft(u, page, blocks, request.POST.get("note", "")[:200])
            elif op == "publish":
                v = get_object_or_404(page.versions, version=int(request.POST.get("version")))
                at = request.POST.get("publish_at")
                cms.publish(u, v, timezone.make_aware(datetime.datetime.fromisoformat(at)) if at else None)
            elif op == "rollback":
                cms.rollback(u, page, int(request.POST.get("version")))
            request.session["flash"] = L(request, "تم الحفظ.", "Saved.")
            return redirect(f"/admin-panel/cms/{page.pk}/")
        except BusinessError as exc:
            error = _err(request, exc)
        except ValueError:
            error = L(request, "قيمة غير صالحة.", "Invalid value.")
    versions = page.versions.order_by("-version")[:20] if page else []
    latest = versions[0].blocks if versions else []
    texts = [b for b in latest if isinstance(b, dict) and b.get("type") == "text"]
    simple = {"text_ar": "\n\n".join(b.get("text_ar", "") for b in texts).strip(),
              "text_en": "\n\n".join(b.get("text_en", "") for b in texts).strip()}
    return render(request, "admin/cms.html", base_ctx(request, pages=pages, page=page, versions=versions, error=error,
                                                      simple=simple, other_blocks=len(latest) - len(texts),
                                                      blocks_json=json.dumps(latest, ensure_ascii=False, indent=2),
                                                      can_publish=has_perm(u, "cms.publish", company=u.company)))
