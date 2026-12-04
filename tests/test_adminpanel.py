"""Admin panel: login + real TOTP MFA, lockout, role menus, hidden AND blocked actions, maker/checker, list export, forms."""
import pyotp
import pytest
from django.test import Client

from apps.core.models import AuditEvent
from apps.purchasing.models import PurchaseOrder
from tests.conftest import make_sku, stock
from tests.helpers import order, pay_order
from tests.test_api_security import staff

pytestmark = pytest.mark.django_db


def test_login_mfa_enrol_and_verify(w):
    c = Client()
    r = c.get("/admin-panel/")
    assert r.status_code == 302 and "/admin-panel/login/" in r["Location"]
    r = c.post("/admin-panel/login/", {"username": "owner", "password": "Test-Password-123!"})
    assert r.status_code == 302 and "/admin-panel/mfa/" in r["Location"]
    # MFA not yet passed → everything staff-only redirects to MFA, API returns 401
    assert "/admin-panel/mfa/" in c.get("/admin-panel/").get("Location", "")
    assert c.get("/api/v1/admin/orders").status_code == 401
    page = c.get("/admin-panel/mfa/").content.decode()
    assert "<svg" in page
    w.u["owner"].refresh_from_db()
    assert c.post("/admin-panel/mfa/", {"code": "000000"}).status_code == 200
    code = pyotp.TOTP(w.u["owner"].mfa_secret).now()
    r = c.post("/admin-panel/mfa/", {"code": code})
    assert r.status_code == 302
    assert c.get("/admin-panel/").status_code == 200
    w.u["owner"].refresh_from_db()
    assert w.u["owner"].mfa_enabled


def test_login_lockout_after_failures(w):
    c = Client()
    for _ in range(5):
        c.post("/admin-panel/login/", {"username": "owner", "password": "bad"})
    r = c.post("/admin-panel/login/", {"username": "owner", "password": "Test-Password-123!"})
    assert r.status_code == 200 and AuditEvent.objects.filter(action="auth.staff_login.locked").exists()


def test_customer_cannot_use_admin_login(w):
    from tests.conftest import make_user
    make_user(w.company, "shopper", staff=False)
    r = Client().post("/admin-panel/login/", {"username": "shopper", "password": "Test-Password-123!"})
    assert r.status_code == 200 and "Incorrect" in r.content.decode() or "غير صحيحة" in r.content.decode()


def test_menu_by_role_and_forbidden_pages(w):
    picker = staff(w.u["warehouse_picker"])
    html = picker.get("/admin-panel/").content.decode()
    assert "/admin-panel/r/journals/" not in html and "/admin-panel/settings/" not in html
    r = picker.get("/admin-panel/r/journals/")
    assert r.status_code == 403
    html = r.content.decode()  # error page carries the support reference = the response's correlation id, no javascript: links
    assert r["X-Correlation-ID"] in html and "javascript:" not in html
    assert picker.get("/admin-panel/settings/").status_code == 403
    assert picker.get("/admin-panel/reports/trial-balance/").status_code in (403,)
    owner_html = staff(w.u["owner"]).get("/admin-panel/").content.decode()
    assert "/admin-panel/r/journals/" in owner_html and "/admin-panel/settings/" in owner_html


def test_po_flow_maker_checker_through_ui(w):
    make_sku(w, "PO1", cost="0.500")
    clerk = staff(w.u["purchasing_clerk"])
    r = clerk.post("/admin-panel/new/po/", {"supplier": "SUP-1", "warehouse": "WH-A", "lines": "PO1, 100, 0.500"})
    assert r.status_code == 302, r.content.decode()[:500]
    po = PurchaseOrder.objects.get()
    clerk.post(f"/admin-panel/r/purchase-orders/{po.pk}/submit/")
    po.refresh_from_db()
    assert po.status == "pending_approval"
    # clerk does not see the approve button and is blocked when posting directly
    assert "/approve/" not in clerk.get(f"/admin-panel/r/purchase-orders/{po.pk}/").content.decode()
    clerk.post(f"/admin-panel/r/purchase-orders/{po.pk}/approve/")
    po.refresh_from_db()
    assert po.status == "pending_approval"
    assert AuditEvent.objects.filter(action="authz.denied", actor=w.u["purchasing_clerk"]).exists()
    mgr = staff(w.u["purchasing_manager"])
    mgr.post(f"/admin-panel/r/purchase-orders/{po.pk}/approve/")
    po.refresh_from_db()
    assert po.status == "approved"
    wm = staff(w.u["warehouse_manager"])
    wm.post(f"/admin-panel/r/purchase-orders/{po.pk}/receive/", {"delivery_ref": "DN-1"})
    po.refresh_from_db()
    assert po.status == "received"
    # cost column hidden for warehouse manager on the PO page
    assert "0.500000" not in wm.get(f"/admin-panel/r/purchase-orders/{po.pk}/").content.decode()


def test_manual_journal_maker_checker_via_ui(w):
    acc = staff(w.u["accountant"])
    r = acc.post("/admin-panel/new/journal/", {"memo": "accrual", "lines": "6020, 10.000, 0\n2060, 0, 10.000"})
    from apps.ledger.models import JournalEntry
    je = JournalEntry.objects.filter(source_type="manual").first()
    assert r.status_code == 302 and je.state == "draft", r.content.decode()[:800]
    fm = staff(w.u["finance_manager"])
    fm.post(f"/admin-panel/r/journals/{je.pk}/approve/")
    fm.post(f"/admin-panel/r/journals/{je.pk}/post/")
    je.refresh_from_db()
    assert je.state == "posted"
    # no edit/delete action exists for posted entries; reverse requires reason
    html = fm.get(f"/admin-panel/r/journals/{je.pk}/").content.decode()
    assert "/reverse/" in html and "/delete" not in html


def test_order_fulfilment_through_ui_and_pii_mask(w):
    sku = make_sku(w, "OF1", unit_price="10.000")
    stock(w, sku, 10)
    o = order(w, [(sku.units["unit"].pk, 1)])
    pay_order(o)
    wm = staff(w.u["warehouse_manager"])
    html = wm.get(f"/admin-panel/r/orders/{o.pk}/").content.decode()
    assert "+96550000000" not in html  # PII hidden for warehouse role
    wm.post(f"/admin-panel/r/orders/{o.pk}/pick/")
    s = o.shipments.get()
    wm.post(f"/admin-panel/r/shipments/{s.pk}/pack/")
    wm.post(f"/admin-panel/r/shipments/{s.pk}/dispatch/")
    pdf = wm.get(f"/admin-panel/shipments/{s.pk}/packing.pdf")
    assert pdf.content.startswith(b"%PDF")
    gm = staff(w.u["general_manager"])
    gm.post(f"/admin-panel/r/shipments/{s.pk}/deliver/", {"proof": "signed"})
    o.refresh_from_db()
    assert o.fulfillment_status == "delivered"
    assert "+96550000000" in staff(w.u["customer_support"]).get(f"/admin-panel/r/orders/{o.pk}/").content.decode()


def test_list_search_filter_export_audited(w):
    sku = make_sku(w, "L1", unit_price="10.000")
    stock(w, sku, 10)
    o = order(w, [(sku.units["unit"].pk, 1)])
    gm = staff(w.u["general_manager"])
    assert o.number in gm.get("/admin-panel/r/orders/", {"q": o.number}).content.decode()
    assert o.number not in gm.get("/admin-panel/r/orders/", {"status": "completed"}).content.decode()
    csv = gm.get("/admin-panel/r/orders/?export=csv")
    assert csv.status_code == 200 and o.number in csv.content.decode("utf-8-sig")
    assert AuditEvent.objects.filter(action="export.list", object_id="orders").exists()
    # warehouse manager has no export permission
    assert staff(w.u["warehouse_manager"]).get("/admin-panel/r/orders/?export=csv").status_code == 403


def test_settings_versioned_and_tax_rule_maker_checker(w):
    owner = staff(w.u["owner"])
    r = owner.post("/admin-panel/settings/", {"key": "shipping.min_order", "value": '"8.000"', "reason": "policy change"})
    assert r.status_code == 302
    from apps.core.services import get_setting
    assert get_setting("shipping.min_order", w.company) == "8.000"
    assert owner.post("/admin-panel/settings/", {"key": "shipping.min_order", "value": "[1]", "reason": "x"}).status_code == 200
    acc = staff(w.u["accountant"])
    acc.post("/admin-panel/new/tax-rule/", {"tax_class": "STANDARD", "name": "VAT test", "rate": "0.05", "inclusive": "0",
                                           "valid_from": "2030-01-01", "legal_basis": "test only"})
    from apps.tax.models import TaxRule
    rule = TaxRule.objects.get(name="VAT test")
    assert rule.state == "proposed"
    acc.post(f"/admin-panel/r/tax-rules/{rule.pk}/approve/")
    rule.refresh_from_db()
    assert rule.state == "proposed"  # accountant cannot approve
    owner.post(f"/admin-panel/r/tax-rules/{rule.pk}/approve/")
    rule.refresh_from_db()
    assert rule.state == "approved"


def test_users_deactivate_revokes_session(w):
    victim = staff(w.u["sales_manager"])
    assert victim.get("/admin-panel/").status_code == 200
    staff(w.u["owner"]).post("/admin-panel/users/", {"op": "deactivate", "user": w.u["sales_manager"].pk, "reason": "left"})
    assert victim.get("/admin-panel/").status_code == 302


def test_cms_editor_schedule_publish(w):
    from apps.cms.models import Page
    p = Page.objects.create(company=w.company, slug="promo", title_ar="عرض", title_en="Promo")
    ed = staff(w.u["cms_editor"])
    ed.post(f"/admin-panel/cms/{p.pk}/", {"op": "draft", "blocks": '[{"type":"text","text_ar":"أ","text_en":"a"}]'})
    assert p.versions.count() == 1
    r = ed.post(f"/admin-panel/cms/{p.pk}/", {"op": "draft", "blocks": '[{"type":"text","link":"https://evil"}]'})
    assert r.status_code == 200 and p.versions.count() == 1
    ed.post(f"/admin-panel/cms/{p.pk}/", {"op": "publish", "version": 1})
    assert p.versions.get(version=1).state == "published"


def test_reports_pages_render(w):
    sku = make_sku(w, "R1")
    stock(w, sku, 5)
    fm = staff(w.u["finance_manager"])
    for n in ("trial-balance", "profit-and-loss", "balance-sheet", "inventory-vs-gl", "stock", "sales", "ap-aging"):
        assert fm.get(f"/admin-panel/reports/{n}/").status_code == 200, n


def test_imports_page_upload_and_template(w):
    gm = staff(w.u["general_manager"])
    assert gm.get("/admin-panel/imports/template/products.csv").content.decode("utf-8-sig").startswith("sku,")
    from django.core.files.uploadedfile import SimpleUploadedFile
    from tests.test_imports import HEAD, csv_bytes, product_rows
    f = SimpleUploadedFile("p.csv", csv_bytes(HEAD, product_rows(3)))
    gm.post("/admin-panel/imports/", {"file": f, "kind": "products", "mode": "create_only"})
    from apps.imports.models import ImportJob
    job = ImportJob.objects.get()
    assert job.status == "validated"
    gm.post("/admin-panel/imports/", {"job": job.pk, "do": "commit"})
    job.refresh_from_db()
    assert job.status == "queued"


def test_django_admin_master_data_rbac(w):
    make_sku(w, "DA1")
    cm = staff(w.u["catalog_manager"])
    assert cm.get("/django-admin/catalog/product/").status_code == 200
    assert cm.get("/django-admin/ledger/account/").status_code == 403
    picker = staff(w.u["warehouse_picker"])
    assert picker.get("/django-admin/catalog/product/").status_code == 403
    # transactional data is not exposed at all
    assert staff(w.u["owner"]).get("/django-admin/ledger/journalentry/").status_code == 404
    # MFA also enforced here
    assert staff(w.u["owner"], mfa=False).get("/django-admin/").status_code == 302


def test_every_stored_code_has_arabic_and_english_label():
    """Admin screens show status/kind codes through labels.LABELS; a new choice without a label would show raw English."""
    from django.apps import apps

    from apps.adminpanel.labels import LABELS
    missing = sorted({str(c) for m in apps.get_models() if m.__module__.startswith("apps.")
                      for f in m._meta.get_fields() for c, _ in (getattr(f, "choices", None) or []) if str(c) not in LABELS})
    assert missing == []
    assert all(len(v) == 2 and v[0] and v[1] for v in LABELS.values())


def test_list_pages_show_new_button_only_with_permission(w):
    clerk = staff(w.u["purchasing_clerk"])
    page = clerk.get("/admin-panel/r/purchase-orders/").content.decode()
    assert 'href="/admin-panel/new/po/"' in page
    assert clerk.get("/admin-panel/new/po/").status_code == 200
    # a role that can view POs but not create them sees no button
    viewer = staff(w.u["finance_manager"])
    lst = viewer.get("/admin-panel/r/purchase-orders/")
    assert lst.status_code != 200 or 'href="/admin-panel/new/po/"' not in lst.content.decode()


def test_new_supplier_and_bill_forms(w):
    from apps.purchasing.models import Supplier, VendorBill
    # supplier: role with purchasing.supplier.edit
    from apps.iam.authz import has_perm
    editor = next(k for k, u in w.u.items() if has_perm(u, "purchasing.supplier.edit", company=w.company) and k != "owner2")
    c = staff(w.u[editor])
    assert 'href="/admin-panel/new/supplier/"' in c.get("/admin-panel/r/suppliers/").content.decode()
    r = c.post("/admin-panel/new/supplier/", {"code": "sup-9", "name_ar": "مورد", "name_en": "Vendor", "payment_terms_days": ""})
    assert r.status_code == 302
    s = Supplier.objects.get(company=w.company, code="SUP-9")
    assert s.payment_terms_days == 30
    dup = c.post("/admin-panel/new/supplier/", {"code": "SUP-9", "name_ar": "x", "name_en": "x"})
    assert dup.status_code == 200 and Supplier.objects.filter(code="SUP-9").count() == 1
    # bill against a received PO, through the new form
    make_sku(w, "BL1", cost="0.500")
    clerk = staff(w.u["purchasing_clerk"])
    clerk.post("/admin-panel/new/po/", {"supplier": "SUP-1", "warehouse": "WH-A", "lines": "BL1, 10, 0.500"})
    po = PurchaseOrder.objects.get()
    clerk.post(f"/admin-panel/r/purchase-orders/{po.pk}/submit/")
    approver = next(k for k, u in w.u.items() if k not in ("purchasing_clerk",) and has_perm(u, "purchasing.po.approve", company=w.company))
    staff(w.u[approver]).post(f"/admin-panel/r/purchase-orders/{po.pk}/approve/")
    staff(w.u["warehouse_manager"]).post(f"/admin-panel/r/purchase-orders/{po.pk}/receive/", {"delivery_ref": "DN-9"})
    po.refresh_from_db()
    assert po.status == "received", po.status
    billers = [k for k, u in w.u.items() if has_perm(u, "purchasing.bill.create", company=w.company)]
    b = staff(w.u[billers[0]])
    page = b.get("/admin-panel/new/bill/").content.decode()
    assert po.number in page
    r = b.post("/admin-panel/new/bill/", {"po": str(po.pk), "supplier_invoice_ref": "INV-77", "bill_date": "", "total_override": ""})
    assert r.status_code == 302, r.content.decode()[:400]
    bill = VendorBill.objects.get(po=po)
    assert bill.total == po.total and bill.status == "matched"
