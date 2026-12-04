"""CSV/XLSX imports (IMP-01) with dry-run validation, explicit modes, per-row results and formula-safe export."""
import csv
import datetime
import io
import logging
import os
import time
import zipfile
from decimal import Decimal, InvalidOperation

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.catalog.models import SKU, Barcode, Brand, Category, Product, ProductMedia, SellUnit
from apps.core.errors import BusinessError
from apps.core.money import D, q
from apps.core.services import audit, get_setting, sha256_bytes
from apps.iam.authz import has_perm, require
from apps.inventory import services as inv
from apps.inventory.models import Warehouse
from apps.pricing.models import PriceList, PriceListItem
from apps.purchasing.models import Supplier, SupplierProduct
from apps.tax.models import TaxClass

from .models import ImportJob

logger = logging.getLogger("dac.imports")

PRODUCT_COLUMNS = ["sku", "barcode", "name_ar", "name_en", "category_path_ar", "category_path_en", "brand", "description_ar",
                   "description_en", "base_uom", "pack_qty", "carton_qty", "unit_price", "pack_price", "carton_price",
                   "currency", "supplier_code", "supplier_sku", "purchase_cost", "tax_class", "weight_kg", "length_cm",
                   "width_cm", "height_cm", "track_lot", "track_expiry", "reorder_point", "active", "image_filename"]
REQUIRED_PRODUCT = ["sku", "name_ar", "name_en", "category_path_ar", "category_path_en", "base_uom", "tax_class", "currency"]
STOCK_COLUMNS = ["warehouse_code", "sku", "lot", "expiry_date", "qty", "unit_cost", "currency", "reference"]
FORBIDDEN_IN_PRODUCT = {"qty", "quantity", "stock", "on_hand", "opening_qty"}
PRICE_COLS = ("unit_price", "pack_price", "carton_price")
MAX_ROWS = 100_000
MAX_BYTES = 20 * 1024 * 1024
CHUNK = 500


# ---------------- file reading ----------------

def read_table(data: bytes, filename: str):
    """Return (header, rows) as lists of strings. CSV must be UTF-8 (BOM allowed); XLSX via openpyxl read-only."""
    name = filename.lower()
    if len(data) > MAX_BYTES:
        raise BusinessError("file_too_large", "File is too large (20 MB max)", "الملف كبير جداً (الحد 20 م.ب)")
    if name.endswith(".xlsx"):
        if not data.startswith(b"PK"):
            raise BusinessError("file_type", "Not a valid XLSX file", "ملف XLSX غير صالح")
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        header = [str(c or "").strip() for c in next(it, [])]
        rows = [["" if c is None else (c.isoformat()[:10] if isinstance(c, (datetime.date, datetime.datetime)) else str(c)) for c in r]
                for r in it if any(c not in (None, "") for c in r)]
        return header, rows
    if name.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise BusinessError("encoding", "CSV must be UTF-8 encoded", "يجب أن يكون الملف بترميز UTF-8")
        reader = csv.reader(io.StringIO(text))
        header = [h.strip() for h in next(reader, [])]
        rows = [r for r in reader if any(c.strip() for c in r)]
        return header, rows
    raise BusinessError("file_type", "Only .csv and .xlsx files are accepted", "يقبل فقط ملفات csv وxlsx")


def _dec(value, col, errors, row, positive=False, allow_blank=True):
    value = (value or "").strip()
    if value == "":
        if not allow_blank:
            errors.append(_err(row, col, "required", "Value required", "القيمة مطلوبة"))
        return None
    try:
        d = Decimal(value)
    except InvalidOperation:
        errors.append(_err(row, col, "not_number", f"'{value}' is not a number", f"'{value}' ليس رقماً"))
        return None
    if d < 0 or (positive and d == 0):
        errors.append(_err(row, col, "out_of_range", "Must be positive", "يجب أن تكون القيمة موجبة"))
        return None
    return d


def _int(value, col, errors, row, positive=False):
    d = _dec(value, col, errors, row, positive)
    if d is None:
        return None
    if d != d.to_integral_value():
        errors.append(_err(row, col, "not_integer", "Must be a whole number", "يجب أن يكون رقماً صحيحاً"))
        return None
    return int(d)


def _bool(value):
    return str(value).strip().lower() in ("1", "true", "yes", "y", "نعم")


def _err(row, col, code, en, ar):
    return {"row": row, "column": col, "code": code, "message_en": en, "message_ar": ar}


# ---------------- job lifecycle ----------------

def upload(actor, company, kind, mode, data: bytes, filename: str, warehouse=None):
    perm = {"products": "catalog.import.run", "opening_stock": "inventory.import.run", "images": "catalog.import.run"}[kind]
    require(actor, perm, company=company)
    if mode not in dict(ImportJob.MODES):
        raise BusinessError("mode_invalid", "Choose create_only, update_only or upsert", "اختر وضع الاستيراد")
    job = ImportJob(company=company, kind=kind, mode=mode, original_name=os.path.basename(filename)[:255],
                    sha256=sha256_bytes(data), created_by=actor, warehouse=warehouse)
    job.file.save(f"{job.sha256[:16]}_{slugify(job.original_name) or 'upload'}", ContentFile(data), save=False)
    job.save()
    dup = ImportJob.objects.filter(company=company, sha256=job.sha256, kind=kind, status="committed").exclude(pk=job.pk).first()
    if dup:
        job.summary = {"warning": f"identical file already committed in job {dup.pk}"}
        job.save(update_fields=["summary"])
    audit("import.upload", "ImportJob", job.pk, actor=actor, company=company, after={"kind": kind, "mode": mode, "sha256": job.sha256})
    return job


def validate(job, actor=None):
    """Dry run: no data is changed. Returns the job with errors and a preview summary."""
    data = job.file.open("rb").read()
    job.file.close()
    if job.kind == "images":
        return _validate_zip(job, data)
    header, rows = read_table(data, job.original_name)
    errors, summary = [], {"create": 0, "update": 0, "skip": 0}
    if len(rows) > MAX_ROWS:
        errors.append(_err(0, "", "too_many_rows", f"More than {MAX_ROWS} rows", f"عدد الصفوف أكثر من {MAX_ROWS}"))
    if job.kind == "products":
        _validate_products(job, header, rows, errors, summary, actor or job.created_by)
    else:
        _validate_stock(job, header, rows, errors, summary, actor or job.created_by)
    job.total_rows = len(rows)
    job.errors = errors[:2000]
    job.summary = {**job.summary, **summary, "error_count": len(errors)}
    job.status = "invalid" if errors else "validated"
    job.save()
    return job


def _validate_products(job, header, rows, errors, summary, actor):
    company = job.company
    unknown = [h for h in header if h not in PRODUCT_COLUMNS]
    forbidden = [h for h in header if h.lower() in FORBIDDEN_IN_PRODUCT]
    if forbidden:  # T43: quantities never enter through the catalog import
        errors.append(_err(1, ",".join(forbidden), "stock_column_forbidden",
                           "Stock quantities must use the opening-stock template (approved adjustment)",
                           "الكميات تستورد بقالب المخزون الافتتاحي فقط (سند تسوية معتمد)"))
    if unknown:
        errors.append(_err(1, ",".join(unknown), "unknown_columns", f"Unknown columns: {unknown}", f"أعمدة غير معروفة: {unknown}"))
    missing = [c for c in REQUIRED_PRODUCT if c not in header]
    if missing:
        errors.append(_err(1, ",".join(missing), "missing_columns", f"Missing required columns: {missing}", f"أعمدة مطلوبة مفقودة: {missing}"))
        return
    idx = {h: i for i, h in enumerate(header)}
    can_price = has_perm(actor, "pricing.price.edit", company=company)
    can_cost = has_perm(actor, "field.cost.view", company=company) and has_perm(actor, "purchasing.supplier.edit", company=company)
    tax_classes = set(TaxClass.objects.filter(company=company).values_list("code", flat=True))
    existing_skus = set(SKU.objects.filter(company=company).values_list("code", flat=True))
    barcode_owner = dict(Barcode.objects.filter(company=company).values_list("code", "sell_unit__sku__code"))
    supplier_codes = set(Supplier.objects.filter(company=company).values_list("code", flat=True))
    seen_sku, seen_barcode = {}, {}
    for n, raw in enumerate(rows, start=2):
        r = {h: (raw[i].strip() if i < len(raw) and raw[i] is not None else "") for h, i in idx.items()}
        for c in REQUIRED_PRODUCT:
            if not r.get(c):
                errors.append(_err(n, c, "required", f"{c} is required", f"الحقل {c} مطلوب"))
        sku = r.get("sku", "")
        if sku in seen_sku:
            errors.append(_err(n, "sku", "duplicate_in_file", f"SKU {sku} duplicated (row {seen_sku[sku]})", f"الرمز {sku} مكرر (السطر {seen_sku[sku]})"))
        seen_sku.setdefault(sku, n)
        exists = sku in existing_skus
        if job.mode == "create_only" and exists:
            errors.append(_err(n, "sku", "exists", f"SKU {sku} already exists (create_only)", f"الرمز {sku} موجود (وضع إنشاء فقط)"))
        if job.mode == "update_only" and not exists:
            errors.append(_err(n, "sku", "not_found", f"SKU {sku} does not exist (update_only)", f"الرمز {sku} غير موجود (وضع تحديث فقط)"))
        summary["update" if exists else "create"] += 1
        bc = r.get("barcode", "")
        if bc:
            if not bc.isdigit() or len(bc) not in (8, 12, 13, 14):
                if not bc.startswith("DAC"):
                    errors.append(_err(n, "barcode", "barcode_format", "Barcode must be GTIN-8/12/13/14 or internal DAC…", "صيغة الباركود غير صحيحة"))
            if bc in seen_barcode:
                errors.append(_err(n, "barcode", "duplicate_in_file", f"Barcode duplicated (row {seen_barcode[bc]})", f"الباركود مكرر (السطر {seen_barcode[bc]})"))
            seen_barcode.setdefault(bc, n)
            if bc in barcode_owner and barcode_owner[bc] != sku:
                errors.append(_err(n, "barcode", "barcode_taken", f"Barcode belongs to {barcode_owner[bc]}", f"الباركود مستخدم للصنف {barcode_owner[bc]}"))
        if r.get("base_uom") and r["base_uom"] not in ("piece", "حبة"):
            errors.append(_err(n, "base_uom", "uom", "Base unit must be 'piece'", "وحدة الأساس يجب أن تكون حبة"))
        if exists and r.get("base_uom") and r["base_uom"] not in ("piece", "حبة"):
            errors.append(_err(n, "base_uom", "uom_locked", "Base unit cannot change for an existing SKU", "لا يمكن تغيير وحدة الأساس لصنف موجود"))
        pack = _int(r.get("pack_qty"), "pack_qty", errors, n, positive=True)
        carton = _int(r.get("carton_qty"), "carton_qty", errors, n, positive=True)
        if pack and carton and carton % pack != 0:
            errors.append(_err(n, "carton_qty", "uom_factor", "carton_qty must be a multiple of pack_qty", "عدد الكرتون يجب أن يكون من مضاعفات الباكيت"))
        if r.get("pack_price") and not pack:
            errors.append(_err(n, "pack_qty", "uom_missing", "pack_price needs pack_qty", "سعر الباكيت يحتاج عدد الباكيت"))
        if r.get("carton_price") and not carton:
            errors.append(_err(n, "carton_qty", "uom_missing", "carton_price needs carton_qty", "سعر الكرتون يحتاج عدد الكرتون"))
        if r.get("tax_class") and r["tax_class"] not in tax_classes:
            errors.append(_err(n, "tax_class", "tax_class", f"Unknown tax class {r['tax_class']}", f"فئة ضريبية غير معروفة {r['tax_class']}"))
        if r.get("currency") and r["currency"] != company.currency_id:
            errors.append(_err(n, "currency", "currency", f"Currency must be {company.currency_id}", f"العملة يجب أن تكون {company.currency_id}"))
        for c in PRICE_COLS:
            if r.get(c):
                _dec(r[c], c, errors, n)
                if not can_price:
                    errors.append(_err(n, c, "permission", "You lack permission to import prices", "لا تملك صلاحية استيراد الأسعار"))
        cost = _dec(r.get("purchase_cost"), "purchase_cost", errors, n)
        if cost is not None and not can_cost:
            errors.append(_err(n, "purchase_cost", "permission", "You lack permission to import costs", "لا تملك صلاحية استيراد التكاليف"))
        if (cost is not None or r.get("supplier_sku")) and r.get("supplier_code") not in supplier_codes:
            errors.append(_err(n, "supplier_code", "supplier", "Unknown supplier code", "رمز المورد غير معروف"))
        if cost is not None and r.get("unit_price") and get_setting("pricing.margin_policy", company) == "block":
            margin = D(get_setting("pricing.default_min_margin", company))
            from apps.core.money import min_price_for_margin
            floor = min_price_for_margin(cost, margin)
            try:
                if D(r["unit_price"]) < floor:
                    errors.append(_err(n, "unit_price", "below_min_margin", f"Unit price below minimum {floor}", f"السعر أقل من الحد الأدنى {floor}"))
            except InvalidOperation:
                pass
        for c in ("weight_kg", "length_cm", "width_cm", "height_cm"):
            _dec(r.get(c), c, errors, n)
        _int(r.get("reorder_point"), "reorder_point", errors, n)
        if len(r.get("category_path_ar", "").split("/")) != len(r.get("category_path_en", "").split("/")):
            errors.append(_err(n, "category_path_en", "category_depth", "Arabic and English category paths must have the same depth",
                               "مسار القسم بالعربية والإنجليزية يجب أن يكون بنفس العمق"))


def _validate_stock(job, header, rows, errors, summary, actor):
    missing = [c for c in ("warehouse_code", "sku", "qty", "unit_cost", "currency") if c not in header]
    if missing:
        errors.append(_err(1, ",".join(missing), "missing_columns", f"Missing columns: {missing}", f"أعمدة مفقودة: {missing}"))
        return
    if not has_perm(actor, "field.cost.view", company=job.company) and not has_perm(actor, "inventory.import.run", company=job.company):
        errors.append(_err(1, "unit_cost", "permission", "No permission", "لا تملك الصلاحية"))
    idx = {h: i for i, h in enumerate(header)}
    skus = {s.code: s for s in SKU.objects.filter(company=job.company)}
    whs = set(Warehouse.objects.filter(company=job.company).values_list("code", flat=True))
    seen = {}
    for n, raw in enumerate(rows, start=2):
        r = {h: (raw[i].strip() if i < len(raw) else "") for h, i in idx.items()}
        if r["warehouse_code"] not in whs:
            errors.append(_err(n, "warehouse_code", "warehouse", "Unknown warehouse", "مخزن غير معروف"))
        sku = skus.get(r["sku"])
        if sku is None:
            errors.append(_err(n, "sku", "not_found", "Unknown SKU", "صنف غير معروف"))
        qty = _int(r.get("qty"), "qty", errors, n, positive=True)
        _dec(r.get("unit_cost"), "unit_cost", errors, n, allow_blank=False)
        if r.get("currency") != job.company.currency_id:
            errors.append(_err(n, "currency", "currency", "Wrong currency", "عملة غير صحيحة"))
        if sku is not None and (sku.track_lot or sku.track_expiry) and not r.get("lot"):
            errors.append(_err(n, "lot", "lot_required", "Lot required for this SKU", "رقم الدفعة مطلوب"))
        if r.get("expiry_date"):
            try:
                exp = datetime.date.fromisoformat(r["expiry_date"][:10])
                if exp < timezone.localdate():
                    errors.append(_err(n, "expiry_date", "expired", "Lot is already expired", "الدفعة منتهية الصلاحية"))
            except ValueError:
                errors.append(_err(n, "expiry_date", "date", "Use YYYY-MM-DD", "استخدم صيغة YYYY-MM-DD"))
        elif sku is not None and sku.track_expiry:
            errors.append(_err(n, "expiry_date", "expiry_required", "Expiry required", "تاريخ الصلاحية مطلوب"))
        key = (r["warehouse_code"], r["sku"], r.get("lot", ""))
        if key in seen:
            errors.append(_err(n, "sku", "duplicate_in_file", f"Duplicate of row {seen[key]}", f"مكرر مع السطر {seen[key]}"))
        seen.setdefault(key, n)
        summary["create"] += 1 if qty else 0


def queue_commit(job, actor):
    """Non-blocking commit (T41): the request only marks the job; the worker (run_worker) applies it."""
    perm = {"products": "catalog.import.run", "opening_stock": "inventory.import.run", "images": "catalog.import.run"}[job.kind]
    require(actor, perm, company=job.company)
    with transaction.atomic():
        job = ImportJob.objects.select_for_update().get(pk=job.pk)
        if job.status == "validated":
            job.status = "queued"
            job.summary = {**job.summary, "queued_by": actor.pk}
            job.save(update_fields=["status", "summary"])
        elif job.status not in ("queued", "running", "committed"):
            raise BusinessError("not_validated", "Run validation (dry run) first and fix all errors", "شغّل التحقق أولاً وأصلح الأخطاء")
    audit("import.queue", "ImportJob", job.pk, actor=actor, company=job.company)
    return job


def run_queued(limit=5):
    """Worker entry point: commit queued jobs as the user who queued them (permissions re-checked)."""
    from apps.iam.models import User
    done = []
    for job in ImportJob.objects.filter(status="queued").order_by("id")[:limit]:
        actor = User.objects.get(pk=job.summary.get("queued_by", job.created_by_id))
        try:
            done.append(commit(job, actor))
        except Exception:  # recorded on the job by commit(); keep processing others
            logger.exception("import job failed", extra={"job": job.pk})
    return done


def commit(job, actor):
    """Apply a validated job. Re-running a committed job is a no-op (safe retry)."""
    perm = {"products": "catalog.import.run", "opening_stock": "inventory.import.run", "images": "catalog.import.run"}[job.kind]
    require(actor, perm, company=job.company)
    with transaction.atomic():
        job = ImportJob.objects.select_for_update().get(pk=job.pk)
        if job.status == "committed":
            return job
        if job.status not in ("validated", "queued"):
            raise BusinessError("not_validated", "Run validation (dry run) first and fix all errors", "شغّل التحقق أولاً وأصلح الأخطاء")
        job.status, job.started_at = "running", timezone.now()
        job.save(update_fields=["status", "started_at"])
    t0 = time.monotonic()
    data = job.file.open("rb").read()
    job.file.close()
    try:
        if job.kind == "products":
            from apps.catalog.signals import deferred_search_index
            with deferred_search_index():
                _commit_products(job, data, actor)
        elif job.kind == "opening_stock":
            _commit_stock(job, data, actor)
        else:
            _commit_images(job, data, actor)
    except Exception as exc:
        job.status = "failed"
        job.errors = job.errors + [_err(0, "", "commit_failed", str(exc)[:300], "فشل التنفيذ")]
        job.save()
        raise
    job.status, job.finished_at = "committed", timezone.now()
    job.duration_ms = int((time.monotonic() - t0) * 1000)
    job.save()
    audit("import.commit", "ImportJob", job.pk, actor=actor, company=job.company,
          after={"rows": job.total_rows, "ms": job.duration_ms, "summary": job.summary})
    return job


def _category_for(company, path_ar, path_en, cache):
    key = (path_ar, path_en)
    if key in cache:
        return cache[key]
    parent = None
    for ar, en in zip([p.strip() for p in path_ar.split("/")], [p.strip() for p in path_en.split("/")]):
        slug = slugify(en)[:120] or slugify(ar, allow_unicode=True)[:120]
        slug = f"{parent.slug}-{slug}"[:140] if parent else slug
        cat, _ = Category.objects.get_or_create(company=company, slug=slug, defaults={"name_ar": ar, "name_en": en, "parent": parent})
        parent = cat
    cache[key] = parent
    return parent


def _commit_products(job, data, actor):
    """Chunked commit. New SKUs are inserted with bulk_create (a few queries per 500 rows); existing SKUs go through
    the per-row update path so factor locks, price history and versioning are enforced."""
    from apps.catalog.search import normalize
    company = job.company
    header, rows = read_table(data, job.original_name)
    idx = {h: i for i, h in enumerate(header)}
    general = PriceList.objects.filter(company=company, kind="general", active=True).order_by("priority").first()
    tax_classes = {t.code: t for t in TaxClass.objects.filter(company=company)}
    suppliers = {s.code: s for s in Supplier.objects.filter(company=company)}
    cat_cache, brand_cache, results = {}, {}, []
    for start in range(0, len(rows), CHUNK):
        chunk = [(n, {h: (raw[i].strip() if i < len(raw) and raw[i] is not None else "") for h, i in idx.items()})
                 for n, raw in enumerate(rows[start:start + CHUNK], start=start + 2)]
        existing = {s.code: s for s in SKU.objects.filter(company=company, code__in=[r["sku"] for _, r in chunk]).select_related("product")}
        with transaction.atomic():
            new_rows = []
            for n, r in chunk:
                cat = _category_for(company, r["category_path_ar"], r["category_path_en"], cat_cache)
                brand = None
                if r.get("brand"):
                    if r["brand"] not in brand_cache:
                        brand_cache[r["brand"]], _ = Brand.objects.get_or_create(company=company, name_en=r["brand"], defaults={"name_ar": r["brand"]})
                    brand = brand_cache[r["brand"]]
                if r["sku"] in existing:
                    _update_product_row(job, company, existing[r["sku"]], r, n, cat, brand, tax_classes, suppliers, general, actor)
                    results.append({"row": n, "sku": r["sku"], "result": "updated"})
                else:
                    new_rows.append((n, r, cat, brand))
            if new_rows:
                _bulk_create_products(company, new_rows, tax_classes, suppliers, general, normalize)
                results += [{"row": n, "sku": r["sku"], "result": "created"} for n, r, _, _ in new_rows]
            job.processed_rows = min(start + CHUNK, len(rows))
            job.save(update_fields=["processed_rows"])
    job.row_results = results[:20000]
    job.summary = {**job.summary, "created": sum(1 for x in results if x["result"] == "created"),
                   "updated": sum(1 for x in results if x["result"] == "updated")}


def _units_for(r):
    units = [("unit", 1, r.get("barcode", ""), r.get("unit_price"))]
    if r.get("pack_qty"):
        units.append(("pack", int(Decimal(r["pack_qty"])), "", r.get("pack_price")))
    if r.get("carton_qty"):
        units.append(("carton", int(Decimal(r["carton_qty"])), "", r.get("carton_price")))
    return units


def _bulk_create_products(company, new_rows, tax_classes, suppliers, general, normalize):
    products = []
    for n, r, cat, brand in new_rows:
        parts = [r["name_ar"], r["name_en"], r["sku"], r.get("barcode", "")] + ([brand.name_ar, brand.name_en] if brand else [])
        products.append(Product(company=company, name_ar=r["name_ar"], name_en=r["name_en"], category=cat, brand=brand,
                                desc_ar=r.get("description_ar", ""), desc_en=r.get("description_en", ""),
                                slug=slugify(f"{r['name_en']}-{r['sku']}")[:200],
                                status="active" if _bool(r.get("active", "1")) else "draft",
                                price_from=q(r["unit_price"]) if r.get("unit_price") and general is not None else None,
                                search_text=normalize(" ".join(p for p in parts if p))))
    Product.objects.bulk_create(products)
    skus = []
    for (n, r, _, _), product in zip(new_rows, products):
        sku = SKU(company=company, product=product, code=r["sku"], tax_class=tax_classes[r["tax_class"]],
                  track_lot=_bool(r.get("track_lot", "0")), track_expiry=_bool(r.get("track_expiry", "0")),
                  reorder_point=int(Decimal(r["reorder_point"])) if r.get("reorder_point") else 0)
        for c in ("weight_kg", "length_cm", "width_cm", "height_cm"):
            if r.get(c):
                setattr(sku, c, D(r[c]))
        skus.append(sku)
    SKU.objects.bulk_create(skus)
    sell_units = []
    for (n, r, _, _), sku in zip(new_rows, skus):
        for unit, factor, bc, price in _units_for(r):
            su = SellUnit(sku=sku, unit=unit, factor=factor, barcode=bc)
            sell_units.append((su, bc, price))
    SellUnit.objects.bulk_create([su for su, _, _ in sell_units])
    Barcode.objects.bulk_create([Barcode(company=company, code=bc, sell_unit=su) for su, bc, _ in sell_units if bc])
    if general is not None:
        PriceListItem.objects.bulk_create([PriceListItem(price_list=general, sell_unit=su, min_qty=1, price=q(price))
                                           for su, _, price in sell_units if price])
    today = timezone.localdate()
    SupplierProduct.objects.bulk_create([
        SupplierProduct(supplier=suppliers[r["supplier_code"]], sku=sku, supplier_sku=r.get("supplier_sku", ""),
                        unit_cost=D(r.get("purchase_cost") or 0), valid_from=today, is_default=True)
        for (n, r, _, _), sku in zip(new_rows, skus) if r.get("supplier_code") and (r.get("purchase_cost") or r.get("supplier_sku"))])


def _update_product_row(job, company, sku, r, n, cat, brand, tax_classes, suppliers, general, actor):
    p = sku.product
    p.name_ar, p.name_en, p.category, p.brand = r["name_ar"], r["name_en"], cat, brand or p.brand
    if "description_ar" in r:
        p.desc_ar, p.desc_en = r.get("description_ar", ""), r.get("description_en", "")
    if "active" in r:
        p.status = "active" if _bool(r["active"]) else ("hidden" if p.status == "active" else p.status)
    p.version += 1
    p.save()
    sku.tax_class = tax_classes[r["tax_class"]]
    for c in ("weight_kg", "length_cm", "width_cm", "height_cm"):
        if r.get(c):
            setattr(sku, c, D(r[c]))
    if r.get("reorder_point"):
        sku.reorder_point = int(Decimal(r["reorder_point"]))
    if "track_lot" in r:
        sku.track_lot = _bool(r["track_lot"])
    if "track_expiry" in r:
        sku.track_expiry = _bool(r["track_expiry"])
    sku.save()
    for unit, factor, bc, price in _units_for(r):
        su = SellUnit.objects.filter(sku=sku, unit=unit).first()
        if su is None:
            su = SellUnit.objects.create(sku=sku, unit=unit, factor=factor, barcode=bc)
        elif su.factor != factor:
            if sku.stockmove_set.exists():  # PRD-01: unit factor is locked once stock moved
                raise BusinessError("uom_locked", f"Row {n}: {unit} factor cannot change for {sku.code}", "لا يمكن تغيير معامل الوحدة")
            su.factor = factor
            su.save(update_fields=["factor"])
        if bc and su.barcode != bc:
            su.barcode = bc
            su.save(update_fields=["barcode"])
            Barcode.objects.update_or_create(company=company, code=bc, defaults={"sell_unit": su})
        if price and general is not None:
            item, made = PriceListItem.objects.get_or_create(price_list=general, sell_unit=su, min_qty=1, defaults={"price": q(price)})
            if not made and item.price != q(price):
                from apps.pricing.models import PriceHistory
                PriceHistory.objects.create(item=item, old_price=item.price, new_price=q(price), changed_by=actor)
                item.price = q(price)
                item.save(update_fields=["price"])
    if r.get("supplier_code") and (r.get("purchase_cost") or r.get("supplier_sku")):
        sup = suppliers[r["supplier_code"]]
        sp = SupplierProduct.objects.filter(supplier=sup, sku=sku).order_by("-valid_from").first()
        if sp is None or (r.get("purchase_cost") and sp.unit_cost != D(r["purchase_cost"])):
            SupplierProduct.objects.create(supplier=sup, sku=sku, supplier_sku=r.get("supplier_sku", ""),
                                           unit_cost=D(r.get("purchase_cost") or (sp.unit_cost if sp else 0)),
                                           valid_from=timezone.localdate(), is_default=True)


def _commit_stock(job, data, actor):
    """Opening stock → DRAFT adjustment per warehouse. Quantities change only after independent approval (T43)."""
    header, rows = read_table(data, job.original_name)
    idx = {h: i for i, h in enumerate(header)}
    by_wh = {}
    skus = {s.code: s for s in SKU.objects.filter(company=job.company)}
    for raw in rows:
        r = {h: (raw[i].strip() if i < len(raw) else "") for h, i in idx.items()}
        by_wh.setdefault(r["warehouse_code"], []).append({
            "sku": skus[r["sku"]], "qty": int(Decimal(r["qty"])), "unit_cost": D(r["unit_cost"]), "lot": r.get("lot", ""),
            "expiry": datetime.date.fromisoformat(r["expiry_date"][:10]) if r.get("expiry_date") else None})
    adjustments = []
    for code, lines in by_wh.items():
        wh = Warehouse.objects.get(company=job.company, code=code)
        adj = inv.create_adjustment(actor, job.company, wh, "opening", lines, reason=f"Import job {job.pk}",
                                    reference=job.original_name, perm="inventory.import.run")
        adjustments.append(adj.number)
        job.adjustment = adj
    job.processed_rows = len(rows)
    job.summary = {**job.summary, "draft_adjustments": adjustments, "note": "Awaiting independent approval"}


# ---------------- image ZIP (T44) ----------------

IMAGE_MAGIC = {b"\xff\xd8\xff": ".jpg", b"\x89PNG\r\n\x1a\n": ".png", b"RIFF": ".webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000
MAX_UNCOMPRESSED = 300 * 1024 * 1024


def _safe_zip_entries(data):
    if not data.startswith(b"PK"):
        raise BusinessError("file_type", "Not a ZIP file", "ليس ملف ZIP")
    zf = zipfile.ZipFile(io.BytesIO(data))
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
        raise BusinessError("zip_too_large", "ZIP has too many entries or is too large", "ملف ZIP كبير جداً")
    return zf, infos


def _validate_zip(job, data):
    errors = []
    try:
        zf, infos = _safe_zip_entries(data)
    except (BusinessError, zipfile.BadZipFile) as exc:
        job.errors, job.status = [_err(0, "", "zip_invalid", str(exc), "ملف ZIP غير صالح")], "invalid"
        job.save()
        return job
    codes = set(SKU.objects.filter(company=job.company).values_list("code", flat=True))
    barcodes = set(Barcode.objects.filter(company=job.company).values_list("code", flat=True))
    ok = 0
    for i, info in enumerate(infos, start=1):
        name = info.filename
        if info.is_dir():
            continue
        if name.startswith("/") or ".." in name.replace("\\", "/").split("/") or ":" in name or "\\" in name:
            errors.append(_err(i, name, "path_traversal", "Unsafe path in ZIP", "مسار غير آمن داخل الملف"))
            continue
        base, ext = os.path.splitext(os.path.basename(name))
        if ext.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            errors.append(_err(i, name, "file_type", "Only JPG/PNG/WEBP images allowed", "يسمح فقط بالصور"))
            continue
        if info.file_size > MAX_IMAGE_BYTES:
            errors.append(_err(i, name, "too_large", "Image larger than 5 MB", "الصورة أكبر من 5 م.ب"))
            continue
        head = zf.open(info).read(12)
        if not any(head.startswith(m) for m in IMAGE_MAGIC) or (head.startswith(b"RIFF") and head[8:12] != b"WEBP"):
            errors.append(_err(i, name, "content_mismatch", "File content is not an image", "محتوى الملف ليس صورة"))
            continue
        key = base.split("__")[0]
        if key not in codes and key not in barcodes:
            errors.append(_err(i, name, "no_match", "No SKU/barcode matches this file name", "لا يوجد صنف مطابق لاسم الملف"))
            continue
        ok += 1
    job.errors, job.total_rows = errors, len(infos)
    job.summary = {**job.summary, "images_ok": ok, "error_count": len(errors)}
    job.status = "invalid" if errors else "validated"
    job.save()
    return job


def _commit_images(job, data, actor):
    zf, infos = _safe_zip_entries(data)
    for info in infos:
        if info.is_dir():
            continue
        base, ext = os.path.splitext(os.path.basename(info.filename))
        key = base.split("__")[0]
        sku = SKU.objects.filter(company=job.company, code=key).first() or \
            SKU.objects.filter(company=job.company, sell_units__barcode=key).first()
        m = ProductMedia(product=sku.product, alt_ar=sku.product.name_ar, alt_en=sku.product.name_en, licensed=False)
        m.image.save(f"{sku.code}_{job.sha256[:8]}{ext.lower()}", ContentFile(zf.open(info).read(MAX_IMAGE_BYTES + 1)), save=True)
    job.processed_rows = len(infos)


# ---------------- export (T45) ----------------

DANGEROUS_PREFIX = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    """Neutralise spreadsheet formula injection: prefix with an apostrophe."""
    if value is None:
        return ""
    s = str(value)
    if s.startswith(DANGEROUS_PREFIX):
        # plain negative numbers are left intact
        try:
            Decimal(s)
            return s
        except InvalidOperation:
            return "'" + s
    return s


def to_csv(header, rows):
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf)
    w.writerow([safe_cell(h) for h in header])
    for r in rows:
        w.writerow([safe_cell(c) for c in r])
    return buf.getvalue().encode("utf-8")


def to_xlsx(header, rows):
    import openpyxl
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet()
    ws.append([safe_cell(h) for h in header])
    for r in rows:
        ws.append([safe_cell(c) if not isinstance(c, (int, Decimal)) else c for c in r])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def product_template_csv():
    sample = ["DAC-SAMPLE-001", "6281234567897", "مثال منتج", "Sample product", "نظافة المنزل/مطهرات", "Home Cleaning/Disinfectants",
              "SampleBrand", "", "", "piece", "3", "12", "0.650", "1.850", "7.200", "KWD", "SUP-001", "S-001", "0.430", "STANDARD",
              "0.5", "", "", "", "0", "0", "24", "1", ""]
    return to_csv(PRODUCT_COLUMNS, [sample])


def stock_template_csv():
    return to_csv(STOCK_COLUMNS, [["WH-MAIN", "DAC-SAMPLE-001", "LOT-001", "2027-12-31", "240", "0.430", "KWD", "OPENING-2026"]])
