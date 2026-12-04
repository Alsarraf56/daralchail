"""API-level acceptance tests: T36, T37, T39, T46 (API), T32 (API), IDOR/ownership, MFA gate, bilingual errors."""
import json
import uuid

import pytest
from django.test import Client

from apps.core.models import AuditEvent
from apps.iam.services import deactivate_user
from apps.purchasing import services as pur
from tests.conftest import make_sku, make_user, stock
from tests.helpers import order

pytestmark = pytest.mark.django_db


def staff(user, mfa=True):
    c = Client()
    c.force_login(user)
    s = c.session
    s["sv"] = user.session_version
    s["mfa_ok"] = mfa
    s.save()
    return c


def j(resp):
    return json.loads(resp.content)


def test_T36_cost_hidden_from_warehouse_staff_in_api_and_export(w):
    sku = make_sku(w, "C1", cost="0.430")
    stock(w, sku, 10, cost="0.430")
    wm = staff(w.u["warehouse_manager"])
    rows = j(wm.get("/api/v1/admin/stock"))["rows"]
    assert rows and all("avg_cost" not in r for r in rows)
    csv = wm.get("/api/v1/admin/stock?format=csv").content.decode()
    assert "avg_cost" not in csv and "0.430" not in csv
    assert AuditEvent.objects.filter(action="export.stock", actor=w.u["warehouse_manager"]).exists()
    # product endpoint: warehouse_manager has catalog view but not cost
    assert "unit_cost" not in j(wm.get("/api/v1/admin/products/C1"))
    # finance sees it
    fm = staff(w.u["finance_manager"])
    assert "avg_cost" in fm.get("/api/v1/admin/stock?format=csv").content.decode()
    # picker cannot export financial reports at all → 403 + audited denial
    r = staff(w.u["warehouse_picker"]).get("/api/v1/admin/reports/trial-balance?format=csv")
    assert r.status_code == 403 and j(r)["code"] == "permission_denied" and j(r)["message_ar"]
    assert AuditEvent.objects.filter(action="authz.denied", actor=w.u["warehouse_picker"]).exists()


def test_T37_supplier_cannot_read_other_suppliers_po(w):
    sku = make_sku(w, "P1")
    po1 = pur.create_po(w.u["purchasing_clerk"], w.company, w.supplier, w.wh, [(sku, 10, __import__("decimal").Decimal("0.500"))])
    po2 = pur.create_po(w.u["purchasing_clerk"], w.company, w.supplier2, w.wh, [(sku, 10, __import__("decimal").Decimal("0.500"))])
    for po in (po1, po2):
        pur.submit_po(w.u["purchasing_clerk"], po)
        pur.approve_po(w.u["purchasing_manager"], po)
    sup_user = make_user(w.company, "sup1", "supplier", staff=False)
    sup_user.supplier = w.supplier
    sup_user.save()
    c = Client()
    c.force_login(sup_user)
    s = c.session; s["sv"] = sup_user.session_version; s.save()
    listed = [p["number"] for p in j(c.get("/api/v1/supplier/purchase-orders"))["results"]]
    assert po1.number in listed and po2.number not in listed
    assert c.get(f"/api/v1/supplier/purchase-orders/{po2.pk}").status_code == 404
    assert AuditEvent.objects.filter(action="supplier.po.denied", object_id=str(po2.pk)).exists()
    # supplier is not staff → admin API refused
    assert c.get("/api/v1/admin/orders").status_code in (401, 403)
    # a non-supplier user gets nothing from the portal
    assert staff(w.u["accountant"]).get("/api/v1/supplier/purchase-orders").status_code == 403


def test_T39_deactivated_user_old_session_rejected(w):
    c = staff(w.u["sales_manager"])
    assert c.get("/api/v1/admin/orders").status_code == 200
    deactivate_user(w.u["owner"], w.u["sales_manager"], "left company")
    r = c.get("/api/v1/admin/orders")
    assert r.status_code in (401, 403)
    # role change also invalidates the session (session_version bump)
    c2 = staff(w.u["customer_support"])
    u = w.u["customer_support"]; u.session_version += 1; u.save()
    assert c2.get("/api/v1/admin/orders").status_code in (401, 403)


def test_staff_api_requires_mfa(w):
    r = staff(w.u["owner"], mfa=False).get("/api/v1/admin/orders")
    assert r.status_code == 401 and j(r)["code"] == "mfa_required"


def test_T32_api_delete_posted_journal_refused_even_for_owner(w):
    sku = make_sku(w, "J1")
    stock(w, sku, 5)
    from apps.ledger.models import JournalEntry
    je = JournalEntry.objects.filter(company=w.company, state="posted").first()
    c = staff(w.u["owner"])
    r = c.delete(f"/api/v1/admin/journals/{je.pk}")
    assert r.status_code == 409 and j(r)["code"] == "posted_immutable"
    je.refresh_from_db()
    assert je.state == "posted"


def test_T46_api_ignores_client_price_and_rejects_hidden_sku(w):
    sku = make_sku(w, "A1", unit_price="2.000")
    hidden = make_sku(w, "H1", status="hidden")
    stock(w, sku, 10); stock(w, hidden, 10)
    c = Client()
    body = {"items": [{"sell_unit_id": sku.units["unit"].pk, "qty": 4, "price": "0.001"}], "zone_id": w.zone.pk}
    q = j(c.post("/api/v1/checkout/quote", body, content_type="application/json"))
    assert q["merchandise"] == "8.000"
    body["items"] = [{"sell_unit_id": hidden.units["unit"].pk, "qty": 1}]
    r = c.post("/api/v1/checkout/quote", body, content_type="application/json")
    assert r.status_code == 422 and j(r)["message_ar"] and j(r)["message_en"] and "correlation_id" in j(r)


def test_guest_checkout_api_flow_idempotent_and_ownership(w):
    sku = make_sku(w, "G1", unit_price="5.000")
    stock(w, sku, 10)
    c = Client()
    cart = j(c.post("/api/v1/carts"))
    c.patch(f"/api/v1/carts/{cart['token']}/lines", {"sell_unit_id": sku.units["unit"].pk, "qty": 2}, content_type="application/json")
    payload = {"cart_token": cart["token"], "zone_id": w.zone.pk, "terms_accepted": True,
               "contact": {"name": "Guest", "phone": "+96550000001"},
               "address": {"block": "1", "street": "2", "building": "3"}}
    key = uuid.uuid4().hex
    r1 = c.post("/api/v1/orders", payload, content_type="application/json", HTTP_IDEMPOTENCY_KEY=key)
    assert r1.status_code == 201, r1.content
    o = j(r1)
    payload_items = dict(payload, cart_token=None, items=[{"sell_unit_id": sku.units["unit"].pk, "qty": 2}])
    r2 = c.post("/api/v1/orders", payload_items, content_type="application/json", HTTP_IDEMPOTENCY_KEY=key)
    assert j(r2)["number"] == o["number"]  # same key → same order, no double reservation
    # another browser without the token cannot see it (no existence leak)
    assert Client().get(f"/api/v1/orders/{o['id']}").status_code == 404
    assert Client().get(f"/api/v1/orders/{o['id']}?token={o['access_token']}").status_code == 200
    pa = Client().post(f"/api/v1/orders/{o['id']}/payment-attempts", {"token": o["access_token"]}, content_type="application/json")
    assert pa.status_code == 201 and "/sandbox-gateway/" in j(pa)["redirect_url"]


def test_customer_cannot_see_other_customers_orders(w):
    from apps.sales.models import Customer
    sku = make_sku(w, "O1", unit_price="10.000")
    stock(w, sku, 10)
    u1 = make_user(w.company, "cust1", staff=False); c1 = Customer.objects.create(company=w.company, user=u1, name="c1", phone="1")
    u2 = make_user(w.company, "cust2", staff=False); Customer.objects.create(company=w.company, user=u2, name="c2", phone="2")
    o = order(w, [(sku.units["unit"].pk, 1)], customer=c1)
    cl2 = Client(); cl2.force_login(u2); s = cl2.session; s["sv"] = u2.session_version; s.save()
    assert cl2.get(f"/api/v1/orders/{o.public_id}").status_code == 404
    assert j(cl2.get("/api/v1/me/orders"))["total"] == 0
    cl1 = Client(); cl1.force_login(u1); s = cl1.session; s["sv"] = u1.session_version; s.save()
    assert j(cl1.get("/api/v1/me/orders"))["total"] == 1


def test_public_api_never_exposes_cost(w):
    sku = make_sku(w, "X1", cost="0.777")
    stock(w, sku, 5, cost="0.777")
    body = Client().get("/api/v1/products").content.decode() + Client().get("/api/v1/products/x1").content.decode()
    assert "0.777" not in body and "cost" not in body


def test_webhook_bad_signature_rejected(w):
    r = Client().post("/api/v1/webhooks/payments/sandbox", data=b'{"id":"x"}', content_type="application/json",
                      HTTP_X_SANDBOX_SIGNATURE="bad", HTTP_X_SANDBOX_TIMESTAMP="1")
    assert r.status_code in (400, 401)


def test_health(w):
    assert j(Client().get("/api/v1/health"))["db"] == "ok"
