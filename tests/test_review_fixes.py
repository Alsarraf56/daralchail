"""Regression tests for gaps found in the end-to-end business simulation (Dec 2026)."""
import struct
import zlib

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import formats

from apps.catalog.models import ProductMedia, SellUnit
from apps.cms.models import Page
from apps.core.bootstrap import bootstrap
from apps.core.services import set_setting
from tests.conftest import make_sku, stock
from tests.test_api_security import staff

pytestmark = pytest.mark.django_db


def _png():
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)  # noqa: E731
    raw = b"".join(b"\x00" + b"\x10\x20\x30" * 4 for _ in range(4))
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b"")


def test_cart_below_minimum_with_zone_keeps_lines_and_explains(w):
    sku = make_sku(w, "MIN-1", unit_price="1.000")
    stock(w, sku, 20)
    set_setting("shipping.min_order", "7.000", w.u["owner"], company=w.company, reason="test")
    c = Client()
    su = SellUnit.objects.get(sku=sku, unit="unit")
    c.post("/ar/cart/add/", {"sell_unit_id": su.pk, "qty": 2})
    c.post("/ar/cart/update/", {"zone_id": w.zone.pk})
    html = c.get("/ar/cart/").content.decode()
    assert "MIN-1" in html or sku.product.name_ar in html          # lines still shown
    assert "7.000" in html                                          # minimum explained
    assert "سلتك فارغة" not in html


def test_decimal_separator_is_dot_in_arabic():
    from django.utils import translation
    with translation.override("ar"):
        assert formats.localize(__import__("decimal").Decimal("123.200")) == "123.200"


def test_product_image_and_sell_unit_inlines_visible_to_rbac_staff(w, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    sku = make_sku(w, "IMG-1")
    c = staff(w.u["owner"])
    html = c.get(f"/django-admin/catalog/product/{sku.product.pk}/change/").content.decode()
    assert 'name="media-0-image"' in html
    assert "sell_units-0-unit" in c.get(f"/django-admin/catalog/sku/{sku.pk}/change/").content.decode() or \
        "-0-unit" in c.get(f"/django-admin/catalog/sku/{sku.pk}/change/").content.decode()
    m = ProductMedia.objects.create(product=sku.product, image=SimpleUploadedFile("p.png", _png(), content_type="image/png"),
                                    alt_ar="ص", alt_en="p")
    r = Client().get("/media/" + m.image.name)
    assert r.status_code == 200 and r["Content-Type"] == "image/png" and r["X-Content-Type-Options"] == "nosniff"
    b"".join(r.streaming_content)
    assert Client().get("/media/products/../../settings.py").status_code == 404
    (tmp_path / "products" / "x.svg").write_text("<svg/>")
    assert Client().get("/media/products/x.svg").status_code == 404   # images only


def test_bootstrap_creates_cms_pages_and_home_falls_back(w):
    Page.objects.filter(company=w.company).delete()
    bootstrap(w.company.code)
    slugs = set(Page.objects.filter(company=w.company).values_list("slug", flat=True))
    assert {"home", "returns", "privacy", "terms", "contact"} <= slugs
    sku = make_sku(w, "HOME-1")
    stock(w, sku, 5)
    html = Client().get("/ar/").content.decode()
    assert sku.product.name_ar in html                  # default layout shows real products
    assert "بانتظار الاعتماد" in Client().get("/ar/page/returns/").content.decode()


def test_worker_handles_every_enqueued_topic():
    from apps.core.management.commands.run_worker import HANDLERS
    for topic in ("notify.customer", "notify.order_confirmed", "alert.payment", "privacy.request"):
        assert topic in HANDLERS


def test_detail_titles_use_document_number(w):
    from apps.inventory import services as inv
    sku = make_sku(w, "ADJ-T")
    adj = inv.create_adjustment(w.u["warehouse_manager"], w.company, w.wh, "opening",
                                [{"sku": sku, "qty": 5, "unit_cost": "0.500"}], reason="t")
    html = staff(w.u["owner"]).get(f"/admin-panel/r/adjustments/{adj.pk}/").content.decode()
    assert adj.number in html and "object (" not in html and "ADJ-T" in html


