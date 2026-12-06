"""Favourites (wishlist), the 'My orders' page, reorder, and customer-facing order tracking."""
import pytest
from django.test import Client

from apps.sales.models import Customer
from apps.storefront.models import Favourite
from tests.helpers import fulfil_and_deliver, order, register_member

pytestmark = pytest.mark.django_db
PW = "Very-Long-Passphrase-42"


def _member(shop, username="favbuyer"):
    c = Client()
    register_member(c, username, PW)
    return c, Customer.objects.get(user__username=username)


def test_guest_favourites_move_into_account_at_login(shop):
    pid = shop.sku.product.pk
    c = Client()
    r = c.post("/en/fav/toggle/", {"product_id": pid, "next": "/en/p/lemon-floor-cleaner/"})
    assert r.status_code == 302 and r["Location"] == "/en/p/lemon-floor-cleaner/"
    html = c.get("/en/favourites/").content.decode()
    assert "Lemon floor cleaner" in html and 'aria-pressed="true"' in html
    assert 'data-fav-count>1<' in html
    # JSON toggle (used by the page script) turns it off again
    r = c.post("/en/fav/toggle/", {"product_id": pid}, HTTP_ACCEPT="application/json")
    assert r.json() == {"on": False, "count": 0, "label": "Save to favourites"}
    c.post("/en/fav/toggle/", {"product_id": pid})
    # sign up / sign in: the saved item moves into the account
    register_member(c, "favguest", PW)
    cust = Customer.objects.get(user__username="favguest")
    assert "Lemon floor cleaner" in c.get("/en/favourites/").content.decode()
    assert list(Favourite.objects.filter(customer=cust).values_list("product_id", flat=True)) == [pid]
    # available on another device after login
    c2 = Client()
    c2.post("/en/account/login/", {"username": "favguest", "password": PW})
    assert "Lemon floor cleaner" in c2.get("/ar/favourites/").content.decode().replace("منظف أرضيات بالليمون", "Lemon floor cleaner")


def test_favourite_rejects_unknown_or_unpublished_products_and_open_redirects(shop):
    c = Client()
    assert c.post("/en/fav/toggle/", {"product_id": 999999}).status_code == 404
    assert c.post("/en/fav/toggle/", {"product_id": "x"}).status_code == 404
    assert c.get("/en/fav/toggle/").status_code == 405
    r = c.post("/en/fav/toggle/", {"product_id": shop.sku.product.pk, "next": "//evil.example/"})
    assert r["Location"] == "/en/favourites/"
    p = shop.sku.product
    p.status = "draft"
    p.save()
    assert c.post("/en/fav/toggle/", {"product_id": p.pk}).status_code == 404


def test_orders_page_tracking_and_reorder(shop):
    c, cust = _member(shop)
    assert c.get("/en/account/orders/").status_code == 200
    o = order(shop, [(shop.sku.sell_units.get(unit="unit").pk, 4)], customer=cust)
    html = c.get("/en/account/orders/").content.decode()
    assert o.number in html and "Order placed" in html and "Order again" in html and 'aria-current="step"' in html
    # the order page shows where the order is, from the real fulfilment status
    from apps.sales import services as sales
    sales.confirm_cash_on_delivery(o)
    o.refresh_from_db()
    fulfil_and_deliver(shop, o)
    html = c.get(f"/en/order/{o.public_id}/").content.decode()
    assert "Where is my order?" in html and "Out for delivery" in html and "Delivered" in html
    assert html.count('class="done') == 5
    # reorder puts the lines back in the cart at today's price
    r = c.post(f"/en/account/orders/{o.public_id}/reorder/")
    assert r.status_code == 302 and r["Location"] == "/en/cart/"
    html = c.get("/en/cart/").content.decode()
    assert "Available items were added to your cart." in html and "Lemon floor cleaner" in html


def test_orders_are_private(shop):
    c, cust = _member(shop)
    o = order(shop, [(shop.sku.sell_units.get(unit="unit").pk, 4)], customer=cust)
    other, _ = _member(shop, "otherbuyer")
    assert o.number not in other.get("/en/account/orders/").content.decode()
    assert other.post(f"/en/account/orders/{o.public_id}/reorder/").status_code == 404
    assert Client().get("/en/account/orders/").status_code == 302


def test_added_toast_recently_viewed_and_free_delivery_progress(shop):
    c = Client()
    su = shop.sku.sell_units.get(unit="unit")
    c.get("/en/p/lemon-floor-cleaner/")
    home = c.get("/en/").content.decode()
    assert "Recently viewed" in home
    r = c.post("/en/cart/add/", {"sell_unit_id": su.pk, "qty": 4, "next": "/en/p/lemon-floor-cleaner/"})
    html = c.get(r["Location"]).content.decode()
    assert "Added to your cart" in html and "data-buy-bar" in html
    assert "Added to your cart" not in c.get("/en/").content.decode()  # shown once
    cart = c.get("/en/cart/").content.decode()  # 4 x 2.500 = 10.000; free from 30.000 (owner's tiers)
    assert 'Add <bdi class="money">20.000 KWD</bdi> more for free delivery' in cart
    c.post("/en/cart/add/", {"sell_unit_id": su.pk, "qty": 8})
    assert "qualifies for free delivery" in c.get("/en/cart/").content.decode()


def test_cart_plus_minus_buttons(shop):
    c = Client()
    su = shop.sku.sell_units.get(unit="unit")
    c.post("/en/cart/add/", {"sell_unit_id": su.pk, "qty": 4})
    from apps.sales.models import CartLine
    line = CartLine.objects.get(sell_unit=su)
    html = c.get("/en/cart/").content.decode()
    assert f'value="{line.pk}:+"' in html and f'value="{line.pk}:-"' in html and "Increase quantity" in html
    c.post("/en/cart/update/", {f"qty_{line.pk}": 4, "step": f"{line.pk}:+"})
    line.refresh_from_db()
    assert line.qty == 5
    c.post("/en/cart/update/", {f"qty_{line.pk}": 5, "step": f"{line.pk}:-"})
    c.post("/en/cart/update/", {f"qty_{line.pk}": 4, "step": f"{line.pk}:-"})
    line.refresh_from_db()
    assert line.qty == 3
    c.post("/en/cart/update/", {f"qty_{line.pk}": 3, "step": "junk"})  # ignored
    line.refresh_from_db()
    assert line.qty == 3
    c.post("/en/cart/update/", {f"qty_{line.pk}": 1, "step": f"{line.pk}:-"})  # 1 - 1 = removed
    assert not CartLine.objects.filter(pk=line.pk).exists()
    assert 'data-stepper' in c.get("/en/p/lemon-floor-cleaner/").content.decode()
