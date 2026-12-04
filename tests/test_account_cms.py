"""Customer self-service (profile, password, addresses) and the plain-text CMS page editor."""
import pytest
from django.test import Client

from apps.cms import services as cms
from apps.cms.models import Page
from apps.core.models import AuditEvent
from apps.sales.models import Address, Customer
from tests.test_api_security import staff

PW = "Very-Long-Passphrase-42"


def _member(username="buyer1"):
    c = Client()
    r = c.post("/en/account/register/", {"username": username, "name": "Buyer", "phone": "+96551111111",
                                         "password": PW, "password2": PW})
    assert r.status_code == 302
    return c, Customer.objects.get(user__username=username)


def _addr(zone, **kw):
    d = {"label": "Home", "zone_id": zone.pk, "block": "1", "street": "9", "building": "22"}
    d.update(kw)
    return d


def test_profile_update_and_validation(shop):
    c, cust = _member()
    r = c.post("/en/account/profile/", {"name": "Sara A", "phone": "+96566600000", "email": "s@example.com", "marketing": "1"})
    assert r.status_code == 302
    cust.refresh_from_db()
    assert (cust.name, cust.phone, cust.email, cust.marketing_consent) == ("Sara A", "+96566600000", "s@example.com", True)
    assert cust.user.email == "s@example.com"
    c.post("/en/account/profile/", {"name": "Sara A", "phone": "abc", "email": "bad"})
    cust.refresh_from_db()
    assert cust.phone == "+96566600000" and cust.email == "s@example.com"
    assert AuditEvent.objects.filter(action="customer.profile.update", object_id=str(cust.pk)).exists()


def test_password_change_requires_current_and_keeps_session(shop):
    c, cust = _member()
    c.post("/en/account/password/", {"current_password": "wrong", "new_password": "Another-Long-Pass-77", "new_password2": "Another-Long-Pass-77"})
    cust.user.refresh_from_db()
    assert cust.user.check_password(PW)
    c.post("/en/account/password/", {"current_password": PW, "new_password": "Another-Long-Pass-77", "new_password2": "Another-Long-Pass-77"})
    cust.user.refresh_from_db()
    assert cust.user.check_password("Another-Long-Pass-77")
    assert c.get("/en/account/").status_code == 200  # still logged in


def test_addresses_add_edit_default_delete(shop):
    c, cust = _member()
    c.post("/en/account/address/", _addr(shop.zone))
    c.post("/en/account/address/", _addr(shop.zone, label="Work", block="4", street="12", building="7"))
    a1, a2 = cust.addresses.order_by("id")
    assert a1.is_default and not a2.is_default
    c.post("/en/account/address/", {"op": "default", "id": a2.pk})
    a1.refresh_from_db(); a2.refresh_from_db()
    assert a2.is_default and not a1.is_default
    c.post("/en/account/address/", _addr(shop.zone, id=a1.pk, street="99"))
    a1.refresh_from_db()
    assert a1.street == "99"
    c.post("/en/account/address/", _addr(shop.zone, street=""))  # missing street -> refused
    assert cust.addresses.count() == 2
    c.post("/en/account/address/", {"op": "delete", "id": a2.pk})
    assert list(cust.addresses.values_list("pk", flat=True)) == [a1.pk]
    a1.refresh_from_db()
    assert a1.is_default  # the remaining address becomes the default


def test_cannot_touch_other_customers_address(shop):
    c1, cust1 = _member("buyer1")
    c1.post("/en/account/address/", _addr(shop.zone))
    a = cust1.addresses.get()
    c2, _ = _member("buyer2")
    r = c2.post("/en/account/address/", {"op": "delete", "id": a.pk})
    assert r.status_code == 404
    r = c2.post("/en/account/address/", _addr(shop.zone, id=a.pk, street="hacked"))
    assert r.status_code == 404
    a.refresh_from_db()
    assert a.street == "9"
    assert c2.get(f"/en/checkout/?address={a.pk}").content.decode().count('value="22"') == 0


def test_account_requires_login(shop):
    c = Client()
    for url in ("/en/account/profile/", "/en/account/password/", "/en/account/address/"):
        assert c.post(url, {}).status_code == 302
    assert not Address.objects.exists()


def test_checkout_prefills_default_address(shop):
    c, cust = _member()
    c.post("/en/account/address/", _addr(shop.zone, building="77"))
    c.post("/en/cart/add/", {"sell_unit_id": shop.sku.units["pack"].pk, "qty": 2})
    html = c.get("/en/checkout/").content.decode()
    assert 'value="77"' in html


def test_cms_simple_editor_publishes_text_and_approves_legal(shop):
    page = Page.objects.get(slug="terms")
    ed = staff(shop.u["cms_editor"])
    r = ed.post(f"/admin-panel/cms/{page.pk}/", {"op": "simple", "title_ar": "الشروط", "title_en": "Terms",
                                                  "text_ar": "الفقرة الأولى\n\nالفقرة <b>الثانية</b>", "text_en": "",
                                                  "publish_now": "1", "approved_legal_text": "1"})
    assert r.status_code == 302
    page.refresh_from_db()
    assert page.title_ar == "الشروط"
    v = cms.live_version(page)
    assert v.blocks[0] == {"type": "text", "text_ar": "الفقرة الأولى\n\nالفقرة <b>الثانية</b>", "text_en": ""}
    html = Client().get("/ar/page/terms/").content.decode()
    assert "<p>الفقرة الأولى</p>" in html and "&lt;b&gt;" in html and "<b>الثانية" not in html
    # English falls back to Arabic when empty
    assert "الفقرة الأولى" in Client().get("/en/page/terms/").content.decode()


def test_cms_simple_editor_legal_approval_needs_publish_permission(shop):
    from apps.iam.authz import has_perm
    page = Page.objects.get(slug="terms")
    editor = next((u for k, u in shop.u.items() if has_perm(u, "cms.edit", company=shop.company)
                   and not has_perm(u, "cms.publish", company=shop.company)), None)
    if editor is None:
        pytest.skip("no role with cms.edit but without cms.publish")
    live_before = cms.live_version(page).version
    staff(editor).post(f"/admin-panel/cms/{page.pk}/", {"op": "simple", "title_ar": "ش", "title_en": "T", "text_ar": "مسودة",
                                                         "publish_now": "1", "approved_legal_text": "1"})
    page.refresh_from_db()
    assert not page.approved_legal_text
    assert cms.live_version(page).version == live_before


def test_cms_simple_editor_requires_titles_and_text(shop):
    page = Page.objects.get(slug="terms")
    n = page.versions.count()
    r = staff(shop.u["cms_editor"]).post(f"/admin-panel/cms/{page.pk}/", {"op": "simple", "title_ar": "", "title_en": "T", "text_ar": "x"})
    assert r.status_code == 200 and page.versions.count() == n


def test_company_details_form_saves_audits_and_shows(shop):
    owner = staff(shop.u["owner"])
    assert owner.get("/admin-panel/company/").status_code == 200
    r = owner.post("/admin-panel/company/", {"legal_name_ar": "شركة دار الچيل", "legal_name_en": "Dar Al Chail Co.",
                                             "commercial_license_no": "", "phone": "+965 22223333", "email": "info@example.com",
                                             "legal_data_approved": "1"})
    assert r.status_code == 200  # approval refused without a licence number
    shop.company.refresh_from_db()
    assert not shop.company.legal_data_approved
    r = owner.post("/admin-panel/company/", {"legal_name_ar": "شركة دار الچيل", "legal_name_en": "Dar Al Chail Co.",
                                             "commercial_license_no": "12345", "phone": "+965 22223333", "email": "info@example.com",
                                             "address_ar": "الكويت", "legal_data_approved": "1"})
    assert r.status_code == 302
    shop.company.refresh_from_db()
    assert shop.company.legal_data_approved and shop.company.commercial_license_no == "12345"
    assert AuditEvent.objects.filter(action="company.update").exists()
    Page.objects.update_or_create(company=shop.company, slug="license", defaults=dict(kind="legal", title_ar="بيانات الترخيص", title_en="Licence"))
    html = Client().get("/ar/page/license/").content.decode()
    assert "12345" in html and "شركة دار الچيل" in html and "tel:+96522223333" in html


def test_company_details_need_settings_permission(shop):
    assert staff(shop.u["warehouse_manager"]).get("/admin-panel/company/").status_code in (302, 403)


def test_kuwait_areas_loaded_idempotently_and_keep_fees(w):
    from decimal import Decimal

    from django.utils.text import slugify

    from apps.shipping.kuwait_areas import KUWAIT_AREAS
    from apps.shipping.management.commands.load_kuwait_areas import load_kuwait_areas
    from apps.shipping.models import DeliveryZone
    codes = [slugify(f"{gen}-{aen}") for _, gen, areas in KUWAIT_AREAS for _, aen in areas]
    assert len(codes) == len(set(codes)) and len(KUWAIT_AREAS) == 6
    w.zone.extra_fee = Decimal("0.750")
    w.zone.save()
    n1 = load_kuwait_areas(w.company)
    assert n1 == len(codes) - 1  # hawalli-salmiya already existed
    assert load_kuwait_areas(w.company) == 0
    w.zone.refresh_from_db()
    assert w.zone.extra_fee == Decimal("0.750")
    c, _ = _member()
    html = c.get("/ar/account/").content.decode()
    assert html.count("<optgroup") % 6 == 0 and html.count("<optgroup") > 0 and "الفنطاس" in html
    assert DeliveryZone.objects.filter(company=w.company).count() == len(codes) + 1  # + the test "jahra" zone


def test_stock_page_shows_quantities_and_sets_actual_qty_with_approval(shop):
    from apps.inventory import services as inv
    from apps.inventory.models import StockAdjustment
    wm = staff(shop.u["warehouse_manager"])
    html = wm.get("/admin-panel/stock/").content.decode()
    assert "DET-1" in html and ">50<" in html
    assert "0.430" not in html and "1.100" not in html  # no cost shown to warehouse staff
    r = wm.post("/admin-panel/stock/", {"sku": shop.sku.pk, "actual": "45", "reason": "correction", "note": "رف 3"})
    assert r.status_code == 302
    adj = StockAdjustment.objects.get(status="draft")
    assert [ln.qty for ln in adj.lines.all()] == [-5]
    assert "بانتظار الاعتماد" in wm.get("/admin-panel/stock/").content.decode()
    inv.approve_adjustment(shop.u["finance_manager"], adj)
    wh = adj.warehouse
    assert inv.available(shop.sku, wh) == 45
    # count down to zero -> store shows out of stock
    wm.post("/admin-panel/stock/", {"sku": shop.sku.pk, "actual": "0", "reason": "damage"})
    inv.approve_adjustment(shop.u["finance_manager"], StockAdjustment.objects.get(status="draft"))
    shop.sku.product.refresh_from_db()
    assert not shop.sku.product.in_stock
    assert "out" in wm.get("/admin-panel/stock/?status=out").content.decode()
    # increase uses the average cost when none is given
    wm.post("/admin-panel/stock/", {"sku": shop.sku.pk, "actual": "10", "reason": "correction"})
    adj3 = StockAdjustment.objects.get(status="draft")
    assert adj3.lines.get().qty == 10


def test_stock_page_rejects_bad_input_and_needs_permission(shop):
    wm = staff(shop.u["warehouse_manager"])
    assert "صفر أو أكثر" in wm.post("/admin-panel/stock/", {"sku": shop.sku.pk, "actual": "-3", "reason": "correction"}).content.decode()
    assert "الكمية صحيحة" in wm.post("/admin-panel/stock/", {"sku": shop.sku.pk, "actual": "50", "reason": "correction"}).content.decode()
    assert staff(shop.u["marketing_manager"]).get("/admin-panel/stock/").status_code in (302, 403)


def test_about_and_contact_are_not_legal_and_contact_shows_company_details(w):
    from apps.core.bootstrap import bootstrap
    Page.objects.filter(company=w.company, slug="contact").update(kind="legal")  # pages created by earlier versions
    bootstrap()
    assert set(Page.objects.filter(company=w.company, slug__in=["about", "contact"]).values_list("kind", flat=True)) == {"page"}
    w.company.phone, w.company.email = "+965 5000 1234", "hello@example.com"
    w.company.save()
    html = Client().get("/ar/page/contact/").content.decode()
    assert "بانتظار" not in html and "wa.me/96550001234" in html and "hello@example.com" in html
    assert "قريباً" in Client().get("/ar/page/about/").content.decode()
    assert "بانتظار" in Client().get("/ar/page/privacy/").content.decode()


def test_dashboard_setup_checklist_links_to_company_and_pages(shop):
    owner = staff(shop.u["owner"])
    html = owner.get("/admin-panel/").content.decode()
    assert "إكمال إعداد المتجر" in html and 'href="/admin-panel/company/"' in html
    contact = Page.objects.get_or_create(company=shop.company, slug="contact", defaults=dict(kind="page", title_ar="اتصل بنا", title_en="Contact"))[0]
    assert "بيانات الشركة" in owner.get(f"/admin-panel/cms/{contact.pk}/").content.decode()
    r = owner.post(f"/admin-panel/cms/{contact.pk}/", {"op": "simple", "title_ar": "اتصل بنا", "title_en": "Contact", "text_ar": "", "publish_now": "1"})
    assert r.status_code == 302  # contact text is optional
