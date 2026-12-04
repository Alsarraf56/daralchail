"""T41–T45: imports and exports."""
import io
import time
import zipfile

import pytest

from apps.catalog.models import SKU, Product
from apps.core.errors import PermissionDeniedError
from apps.imports import services as imp
from apps.imports.models import ImportJob
from apps.inventory.models import StockLevel, StockMove
from tests.conftest import make_sku
from tests.test_api_security import j, staff

pytestmark = pytest.mark.django_db

HEAD = ["sku", "barcode", "name_ar", "name_en", "category_path_ar", "category_path_en", "base_uom", "pack_qty", "carton_qty",
        "unit_price", "pack_price", "carton_price", "currency", "tax_class"]


def ean13(n):
    body = f"628{n:09d}"
    s = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body))
    return body + str((10 - s % 10) % 10)


def product_rows(n, start=0):
    return [[f"IMP-{i:05d}", ean13(i), f"منتج {i}", f"Product {i}", "نظافة/مطهرات", "Cleaning/Disinfectants", "piece", "3", "12",
             "1.000", "2.900", "11.500", "KWD", "STANDARD"] for i in range(start, start + n)]


def csv_bytes(header, rows):
    return imp.to_csv(header, rows)


def test_T41_ten_thousand_rows_accurate_and_measured(w):
    data = csv_bytes(HEAD, product_rows(10_000))
    refused = imp.validate(imp.upload(w.u["catalog_manager"], w.company, "products", "create_only", data, "big.csv"))
    assert "permission" in {e["code"] for e in refused.errors}  # catalog role cannot import prices
    cm = w.u["general_manager"]
    t0 = time.monotonic()
    job = imp.upload(cm, w.company, "products", "create_only", data, "big.csv")
    job = imp.validate(job, cm)
    t_validate = time.monotonic() - t0
    assert job.status == "validated", job.errors[:5]
    # non-blocking path: request only queues, worker commits
    job = imp.queue_commit(job, cm)
    assert job.status == "queued"
    assert SKU.objects.filter(company=w.company, code__startswith="IMP-").count() == 0
    t1 = time.monotonic()
    done = imp.run_queued()
    t_commit = time.monotonic() - t1
    job.refresh_from_db()
    assert job.status == "committed" and job.processed_rows == 10_000
    assert job.summary["created"] == 10_000
    assert SKU.objects.filter(company=w.company, code__startswith="IMP-").count() == 10_000
    assert done and job.duration_ms is not None
    from apps.catalog import services as catalog
    hits = catalog.search(w.company, q=ean13(4321))
    assert [c["sku"].code for c in hits] == ["IMP-04321"] and hits[0]["price"] == __import__("decimal").Decimal("1.000")
    assert catalog.search(w.company, q="منتج 9999")
    print(f"\nT41 measured: validate {t_validate:.1f}s, commit {t_commit:.1f}s ({job.duration_ms} ms recorded)")
    # rerunning commit is a no-op
    assert imp.commit(job, cm).status == "committed"
    assert SKU.objects.filter(company=w.company, code__startswith="IMP-").count() == 10_000


def test_T42_duplicates_and_bad_columns_detected_before_execution(w):
    cm = w.u["general_manager"]
    rows = product_rows(3)
    rows.append(list(rows[0]))  # duplicate SKU + barcode
    rows[1][4] = "نظافة"  # category depth mismatch
    rows[2][12] = "USD"
    job = imp.validate(imp.upload(cm, w.company, "products", "create_only", csv_bytes(HEAD, rows), "dup.csv"), cm)
    codes = {e["code"] for e in job.errors}
    assert job.status == "invalid"
    assert {"duplicate_in_file", "category_depth", "currency"} <= codes
    with pytest.raises(Exception):
        imp.commit(job, cm)
    assert not SKU.objects.filter(code__startswith="IMP-").exists()
    # unknown/missing columns
    job2 = imp.validate(imp.upload(cm, w.company, "products", "create_only", csv_bytes(["sku", "colour"], [["A", "red"]]), "bad.csv"), cm)
    assert {"unknown_columns", "missing_columns"} <= {e["code"] for e in job2.errors}
    # create_only rerun of an already-imported file does not duplicate
    good = imp.validate(imp.upload(cm, w.company, "products", "create_only", csv_bytes(HEAD, product_rows(2, 100)), "g.csv"), cm)
    imp.commit(good, cm)
    again = imp.validate(imp.upload(cm, w.company, "products", "create_only", csv_bytes(HEAD, product_rows(2, 100)), "g.csv"), cm)
    assert again.status == "invalid" and "exists" in {e["code"] for e in again.errors}
    assert "already committed" in again.summary.get("warning", "")
    assert SKU.objects.filter(code__startswith="IMP-001").count() == 2


def test_T43_quantity_import_without_inventory_permission_refused(w):
    cm = w.u["catalog_manager"]
    # stock columns inside the product template are rejected
    job = imp.validate(imp.upload(cm, w.company, "products", "create_only",
                                  csv_bytes(HEAD + ["qty"], [r + ["100"] for r in product_rows(1)]), "q.csv"), cm)
    assert "stock_column_forbidden" in {e["code"] for e in job.errors}
    # opening-stock upload without inventory.import.run
    sku = make_sku(w, "Q1")
    data = csv_bytes(imp.STOCK_COLUMNS, [["WH-A", "Q1", "", "", "50", "0.400", "KWD", "OPEN"]])
    with pytest.raises(PermissionDeniedError):
        imp.upload(cm, w.company, "opening_stock", "create_only", data, "s.csv", w.wh)
    # with permission: only a DRAFT adjustment, stock unchanged until independent approval
    wm = w.u["warehouse_manager"]
    job = imp.validate(imp.upload(wm, w.company, "opening_stock", "create_only", data, "s.csv", w.wh), wm)
    assert job.status == "validated", job.errors
    job = imp.commit(job, wm)
    assert job.adjustment.status == "draft"
    assert not StockMove.objects.filter(sku=sku).exists()
    assert not StockLevel.objects.filter(sku=sku, on_hand_sellable__gt=0).exists()
    from apps.inventory import services as inv
    with pytest.raises(Exception):
        inv.approve_adjustment(wm, job.adjustment)  # maker cannot approve
    inv.approve_adjustment(w.u["finance_manager"], job.adjustment)
    assert StockLevel.objects.get(sku=sku, warehouse=w.wh).on_hand_sellable == 50


def _zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries:
            z.writestr(name, data)
    return buf.getvalue()


def test_T44_executable_and_zip_traversal_rejected(w):
    make_sku(w, "Z1")
    cm = w.u["catalog_manager"]
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 50
    bad = _zip([("../../etc/passwd.png", png), ("/abs.png", png), ("Z1.exe", b"MZ\x90\x00"), ("Z1__2.png", b"MZ\x90\x00 not png"),
                ("Z1.png", png)])
    job = imp.validate(imp.upload(cm, w.company, "images", "create_only", bad, "imgs.zip"), cm)
    codes = [e["code"] for e in job.errors]
    assert codes.count("path_traversal") == 2 and "file_type" in codes and "content_mismatch" in codes
    assert job.status == "invalid"
    with pytest.raises(Exception):
        imp.commit(job, cm)
    # executable disguised as CSV / XLSX
    from apps.core.errors import BusinessError
    with pytest.raises(BusinessError):
        imp.read_table(b"MZ\x90\x00\x03", "evil.xlsx")
    # not a zip at all
    j2 = imp.validate(imp.upload(cm, w.company, "images", "create_only", b"MZ\x90", "x.zip"), cm)
    assert j2.status == "invalid"
    # a clean ZIP is accepted and stored under a generated name
    ok = imp.validate(imp.upload(cm, w.company, "images", "create_only", _zip([("Z1.png", png)]), "ok.zip"), cm)
    assert ok.status == "validated"
    imp.commit(ok, cm)
    m = Product.objects.get(skus__code="Z1").media.first()
    assert m.image.name.startswith("products/Z1_") and ".." not in m.image.name


def test_T45_formula_injection_neutralised_in_exports(w):
    out = imp.to_csv(["name"], [["=HYPERLINK(\"http://x\")"], ["+cmd|' /C calc'!A0"], ["@SUM(1)"], ["-1.500"], ["-x"]]).decode("utf-8-sig")
    lines = out.strip().splitlines()[1:]
    assert lines[0].startswith("\"'=") and lines[1].startswith("'+") and lines[2].startswith("'@")
    assert lines[3] == "-1.500" and lines[4] == "'-x"
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(imp.to_xlsx(["name"], [["=1+1"]])))
    cell = wb.active.cell(2, 1)
    assert cell.data_type != "f" and str(cell.value).startswith("'")
    # through the API, with a malicious product name
    p = make_sku(w, "F1").product
    p.name_en = "=cmd()"
    p.save()
    from tests.conftest import stock
    stock(w, SKU.objects.get(code="F1"), 3)
    csv = staff(w.u["warehouse_manager"]).get("/api/v1/admin/stock?format=csv").content.decode("utf-8-sig")
    assert "'=cmd()" in csv and "\n=cmd()" not in csv and ",=cmd()" not in csv


def test_import_api_upload_validate_queue(w):
    c = staff(w.u["general_manager"])
    from django.core.files.uploadedfile import SimpleUploadedFile
    f = SimpleUploadedFile("p.csv", csv_bytes(HEAD, product_rows(2, 500)), content_type="text/csv")
    r = c.post("/api/v1/admin/imports", {"file": f, "kind": "products", "mode": "create_only"})
    assert r.status_code == 201, r.content
    pk = j(r)["id"]
    assert j(c.post(f"/api/v1/admin/imports/{pk}/validate"))["status"] == "validated"
    r = c.post(f"/api/v1/admin/imports/{pk}/commit")
    assert r.status_code == 202 and j(r)["status"] == "queued"
    imp.run_queued()
    assert j(c.get(f"/api/v1/admin/imports/{pk}"))["status"] == "committed"
    # a picker cannot even see the job
    assert staff(w.u["warehouse_picker"]).get(f"/api/v1/admin/imports/{pk}").status_code == 403
    assert ImportJob.objects.get(pk=pk).summary["created"] == 2
