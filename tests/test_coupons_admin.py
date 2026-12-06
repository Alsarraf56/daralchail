"""Discount codes page in the admin panel, and a created code working in the store cart."""
import pytest
from django.test import Client

from apps.pricing.models import Coupon
from tests.test_api_security import staff

pytestmark = pytest.mark.django_db


def test_owner_creates_code_and_customer_uses_it(shop):
    owner = staff(shop.u["owner"])
    assert "Discount codes" in owner.get("/admin-panel/coupons/?lang=en").content.decode() or \
        "أكواد الخصم" in owner.get("/admin-panel/coupons/").content.decode()
    r = owner.post("/admin-panel/coupons/", {"code": "AlS", "kind": "percent", "value": "10", "show_in_banner": "1"})
    assert r.status_code == 302
    c = Coupon.objects.get(company=shop.company, code="AlS")  # kept exactly as typed
    assert c.kind == "percent" and str(c.value) == "10.000" and c.active
    # duplicate / bad input refused with a message, nothing created
    html = owner.post("/admin-panel/coupons/", {"code": "als", "kind": "percent", "value": "10"}).content.decode()
    assert "already exists" in html  # same letters in another case would confuse customers
    assert "between 0 and 100" in owner.post("/admin-panel/coupons/", {"code": "BIG", "kind": "percent", "value": "150"}).content.decode()
    assert "3-40" in owner.post("/admin-panel/coupons/", {"code": "a b", "kind": "amount", "value": "1"}).content.decode()
    assert Coupon.objects.filter(company=shop.company).count() == 1
    # the top strip advertises it with its real terms
    buyer = Client()
    home = buyer.get("/en/").content.decode()
    assert 'class="promo-bar"' in home and "10% off" in home and 'data-copy="AlS"' in home
    assert "خصم 10%" in buyer.get("/ar/").content.decode()
    # the code must be typed exactly: other cases are refused
    su = shop.sku.sell_units.get(unit="unit")
    buyer.post("/en/cart/add/", {"sell_unit_id": su.pk, "qty": 4})
    buyer.post("/en/cart/update/", {"coupon": "ALS"})
    assert "Coupon ALS is not valid" in buyer.get("/en/cart/").content.decode()
    buyer.post("/en/cart/update/", {"coupon": "AlS"})
    cart = buyer.get("/en/cart/").content.decode()
    assert "AlS" in cart and "1.000 KWD" in cart and "9.000 KWD" in cart
    # stopping the code makes it invalid at once
    owner.post("/admin-panel/coupons/", {"op": "off", "id": c.pk})
    c.refresh_from_db()
    assert not c.active
    buyer.post("/en/cart/update/", {"coupon": "AlS"})
    assert "not valid" in buyer.get("/en/cart/").content.decode()
    assert 'class="promo-bar"' not in buyer.get("/en/").content.decode()  # a stopped code is never advertised


def test_only_one_code_in_the_strip(shop):
    owner = staff(shop.u["owner"])
    owner.post("/admin-panel/coupons/", {"code": "ONE1", "kind": "amount", "value": "2", "min_basket": "10", "show_in_banner": "1"})
    owner.post("/admin-panel/coupons/", {"code": "TWO2", "kind": "free_shipping", "value": ""})
    two = Coupon.objects.get(code="TWO2")
    owner.post("/admin-panel/coupons/", {"op": "banner_on", "id": two.pk})
    assert list(Coupon.objects.filter(show_in_banner=True).values_list("code", flat=True)) == ["TWO2"]
    html = Client().get("/en/").content.decode()
    assert "free delivery" in html and 'data-copy="TWO2"' in html and "ONE1" not in html
    owner.post("/admin-panel/coupons/", {"op": "banner_off", "id": two.pk})
    assert 'class="promo-bar"' not in Client().get("/en/").content.decode()


def test_coupons_page_needs_permission(shop):
    assert staff(shop.u["warehouse_picker"]).get("/admin-panel/coupons/").status_code == 403
    r = staff(shop.u["warehouse_picker"]).post("/admin-panel/coupons/", {"code": "HACK", "kind": "percent", "value": "90"})
    assert r.status_code == 403 and not Coupon.objects.filter(code="HACK").exists()
