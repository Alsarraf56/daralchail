"""Storefront journey (STO-01..10) server-side, AR and EN."""
import re

import pytest
from django.test import Client

from apps.cms import services as cms
from apps.cms.models import Page
from apps.catalog.models import SlugRedirect
from apps.sales.models import Order
from tests.conftest import make_sku, stock
from tests.helpers import fulfil_and_deliver

pytestmark = pytest.mark.django_db


@pytest.fixture
def shop(w):
    sku = make_sku(w, "DET-1", unit_price="2.500", cost="1.100")
    p = sku.product
    p.name_ar, p.name_en, p.slug = "منظف أرضيات بالليمون", "Lemon floor cleaner", "lemon-floor-cleaner"
    p.save()
    stock(w, sku, 50, cost="1.100")
    from apps.shipping.models import SlotTemplate
    import datetime
    for wd in range(7):
        SlotTemplate.objects.create(company=w.company, weekday=wd, start=datetime.time(16), end=datetime.time(20), capacity=20, cutoff_hours=0)
    page = Page.objects.update_or_create(company=w.company, slug="home", defaults=dict(kind="home", title_ar="الرئيسية", title_en="Home"))[0]
    v = cms.save_draft(w.u["cms_editor"], page, [{"type": "hero", "title_ar": "ماجلة بيتك بسعر أوفر", "title_en": "Your home essentials, for less",
                                                  "link": "/c/cleaning/"}, {"type": "category_grid"},
                                                 {"type": "product_carousel", "source": "new", "title_ar": "جديد", "title_en": "New", "limit": 8}])
    cms.publish(w.u["cms_editor"], v)
    terms = Page.objects.update_or_create(company=w.company, slug="terms", defaults=dict(kind="legal", title_ar="شروط البيع", title_en="Terms", show_in_footer=True))[0]
    cms.publish(w.u["cms_editor"], cms.save_draft(w.u["cms_editor"], terms, [{"type": "text", "text_ar": "نص", "text_en": "text"}]))
    w.sku = sku
    return w


def test_home_category_product_ar_en(shop):
    c = Client()
    assert c.get("/").status_code == 302
    r = c.get("/ar/")
    html = r.content.decode()
    assert r.status_code == 200 and 'dir="rtl"' in html and "ماجلة بيتك بسعر أوفر" in html and 'hreflang="en"' in html
    assert "منظف أرضيات بالليمون" in html and "2.500" in html and "1.100" not in html  # never cost
    r = c.get("/en/")
    assert 'dir="ltr"' in r.content.decode() and "Lemon floor cleaner" in r.content.decode()
    assert c.get("/ar/c/cleaning/").status_code == 200
    r = c.get("/ar/p/lemon-floor-cleaner/")
    html = r.content.decode()
    assert r.status_code == 200 and "application/ld+json" in html and "DET-1" in html
    assert "1.100" not in html and "cost" not in html.lower().replace("costs", "")
    # 301 after slug change (STO-09)
    SlugRedirect.objects.create(company=shop.company, old_slug="old-cleaner", product=shop.sku.product)
    r = c.get("/en/p/old-cleaner/")
    assert r.status_code == 301 and r["Location"] == "/en/p/lemon-floor-cleaner/"
    assert c.get("/en/p/does-not-exist/").status_code == 404


def test_search_arabic_normalisation_and_barcode(shop):
    c = Client()
    for q in ("منظف ارضيات", "ليمون", "lemon", "DET-1"):
        html = c.get("/ar/search/", {"q": q}).content.decode()
        assert "منظف أرضيات بالليمون" in html, q
    assert "منظف" not in Client().get("/ar/search/", {"q": "zzzz"}).content.decode().split("<main")[1].split("</main>")[0].replace("search_placeholder", "")


def test_full_guest_checkout_sandbox_payment_invoice(shop):
    c = Client()
    su = shop.sku.units["unit"].pk
    r = c.post("/ar/cart/add/", {"sell_unit_id": su, "qty": 4, "price": "0.001"})
    assert r.status_code == 302
    html = c.get("/ar/cart/").content.decode()
    assert "10.000" in html  # 4 × 2.500 computed by the server, posted price ignored
    # missing fields → errors shown, no order
    r = c.post("/ar/checkout/", {"name": "", "zone_id": shop.zone.pk})
    assert r.status_code == 200 and "aria-invalid=\"true\"" in r.content.decode()
    assert Order.objects.count() == 0
    form = {"name": "عميل تجريبي", "phone": "+96550000000", "zone_id": shop.zone.pk, "block": "5", "street": "12", "building": "7",
            "terms": "1", "idem": "fixed-key-1"}
    r = c.post("/ar/checkout/", form)
    assert r.status_code == 302 and "/sandbox-gateway/" in r["Location"]
    # double submit of the same rendered form → same order
    c.post("/ar/cart/add/", {"sell_unit_id": su, "qty": 4})
    c.post("/ar/checkout/", form)
    assert Order.objects.count() == 1
    gw = r["Location"]
    page = c.get(gw)
    assert page.status_code == 200 and "SANDBOX" in page.content.decode()
    r = c.post(gw, {"outcome": "captured"})
    assert r.status_code == 302
    o = Order.objects.get()
    assert o.payment_status == "captured" and o.status == "confirmed"
    html = c.get(r["Location"]).content.decode()
    assert o.number in html and "تم الدفع بنجاح" in html
    # another browser cannot open the order without the token
    assert Client().get(f"/ar/order/{o.public_id}/").status_code == 404
    fulfil_and_deliver(shop, o)
    inv = o.invoices.get()
    pdf = c.get(f"/ar/invoice/{inv.number}.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert Client().get(f"/ar/invoice/{inv.number}.pdf").status_code == 404
    en = c.get(f"/en/invoice/{inv.number}.pdf")
    assert en.content.startswith(b"%PDF")


def test_failed_payment_then_retry(shop):
    c = Client()
    c.post("/en/cart/add/", {"sell_unit_id": shop.sku.units["pack"].pk, "qty": 2})
    r = c.post("/en/checkout/", {"name": "Guest", "phone": "+96550000001", "zone_id": shop.zone.pk, "block": "1", "street": "2",
                                 "building": "3", "terms": "1", "idem": "k2"})
    r = c.post(r["Location"], {"outcome": "failed"})
    o = Order.objects.get()
    assert o.payment_status == "failed"
    html = c.get(r["Location"]).content.decode()
    assert "Retry payment" in html
    token = re.search(r"token=([0-9a-f-]+)", r["Location"]).group(1)
    r = c.post(f"/en/order/{o.public_id}/pay/", {"token": token})
    assert "/sandbox-gateway/" in r["Location"]
    c.post(r["Location"].split("&lang")[0] + "&lang=en", {"outcome": "captured"})
    o.refresh_from_db()
    assert o.payment_status == "captured"


def test_register_login_account_orders(shop):
    c = Client()
    r = c.post("/en/account/register/", {"username": "newbuyer", "name": "New Buyer", "phone": "+96551111111",
                                         "password": "Very-Long-Passphrase-42", "password2": "Very-Long-Passphrase-42"})
    assert r.status_code == 302
    assert "My account" in c.get("/en/account/").content.decode()
    c.post("/en/account/logout/")
    assert c.get("/en/account/").status_code == 302
    r = c.post("/en/account/login/", {"username": "newbuyer", "password": "wrong"})
    assert "Incorrect login details" in r.content.decode()
    # staff accounts cannot log in through the storefront
    r = c.post("/en/account/login/", {"username": "owner", "password": "Test-Password-123!"})
    assert "Incorrect login details" in r.content.decode()


def test_seo_robots_sitemap_404_and_security_headers(shop):
    c = Client()
    robots = c.get("/robots.txt").content.decode()
    assert "Disallow: /" in robots  # non-production never indexed
    sm = c.get("/sitemap.xml").content.decode()
    assert "/ar/p/lemon-floor-cleaner/" in sm and 'hreflang="en"' in sm
    r = c.get("/ar/nothing-here/")
    assert r.status_code == 404 and "الصفحة غير موجودة" in r.content.decode()
    r = c.get("/ar/")
    assert "Content-Security-Policy" in r and r["X-Content-Type-Options"] == "nosniff"
    assert "noindex" in r.content.decode()


def test_xss_in_search_is_escaped(shop):
    html = Client().get("/ar/search/", {"q": '<script>alert(1)</script>'}).content.decode()
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


def test_legal_page_marked_pending(shop):
    html = Client().get("/en/page/terms/").content.decode()
    assert "Pending legal approval" in html
