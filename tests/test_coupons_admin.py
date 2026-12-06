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
    r = owner.post("/admin-panel/coupons/", {"code": "als", "kind": "percent", "value": "10"})
    assert r.status_code == 302
    c = Coupon.objects.get(company=shop.company, code="ALS")
    assert c.kind == "percent" and str(c.value) == "10.000" and c.active
    # duplicate / bad input refused with a message, nothing created
    html = owner.post("/admin-panel/coupons/", {"code": "ALS", "kind": "percent", "value": "10"}).content.decode()
    assert "already exists" in html
    assert "between 0 and 100" in owner.post("/admin-panel/coupons/", {"code": "BIG", "kind": "percent", "value": "150"}).content.decode()
    assert "3-40" in owner.post("/admin-panel/coupons/", {"code": "a b", "kind": "amount", "value": "1"}).content.decode()
    assert Coupon.objects.filter(company=shop.company).count() == 1
    # the customer types it (any case) in the cart: 10% off 10.000
    buyer = Client()
    su = shop.sku.sell_units.get(unit="unit")
    buyer.post("/en/cart/add/", {"sell_unit_id": su.pk, "qty": 4})
    buyer.post("/en/cart/update/", {"coupon": "als"})
    cart = buyer.get("/en/cart/").content.decode()
    assert "ALS" in cart and "1.000 KWD" in cart and "9.000 KWD" in cart
    # stopping the code makes it invalid at once
    owner.post("/admin-panel/coupons/", {"op": "off", "id": c.pk})
    c.refresh_from_db()
    assert not c.active
    buyer.post("/en/cart/update/", {"coupon": "ALS"})
    assert "not valid" in buyer.get("/en/cart/").content.decode()


def test_coupons_page_needs_permission(shop):
    assert staff(shop.u["warehouse_picker"]).get("/admin-panel/coupons/").status_code == 403
    r = staff(shop.u["warehouse_picker"]).post("/admin-panel/coupons/", {"code": "HACK", "kind": "percent", "value": "90"})
    assert r.status_code == 403 and not Coupon.objects.filter(code="HACK").exists()
