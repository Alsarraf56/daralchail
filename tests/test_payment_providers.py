"""Payment methods chosen by the owner, real gateway adapters (HTTP mocked from the providers' documented shapes),
cash on delivery, and refunds that must never be sent twice."""
import base64
import hashlib
import hmac
import json
from decimal import Decimal

import pytest

from apps.core.errors import BusinessError
from apps.ledger.services import account_for
from apps.payments import providers as P
from apps.payments import services as pay
from apps.payments.models import PaymentAttempt, Refund
from apps.sales import services as sales
from tests.helpers import fulfil_and_deliver, order

CTX = {"lang": "ar", "base_url": "https://shop.example/", "return_url": "https://shop.example/ar/order/x/paid/"}


@pytest.fixture
def keys(monkeypatch):
    env = {"MYFATOORAH_API_KEY": "mf-test-key", "MYFATOORAH_WEBHOOK_SECRET": "mf-secret", "TAP_SECRET_KEY": "sk_test_abc",
           "UPAYMENTS_API_KEY": "up-key", "UPAYMENTS_API_SECRET": "up-secret", "HESABE_MERCHANT_CODE": "842217",
           "HESABE_ACCESS_CODE": "acc", "HESABE_SECRET_KEY": "k" * 32, "HESABE_IV": "i" * 16}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return env


class FakeHTTP:
    """Stands in for the provider's servers. Records calls; answers from `routes` (substring of URL → callable)."""

    def __init__(self, monkeypatch):
        self.calls, self.routes = [], {}
        monkeypatch.setattr(P, "_http", self)

    def __call__(self, method, url, headers=None, body=None, timeout=25):
        self.calls.append((method, url, headers or {}, body))
        for part, fn in self.routes.items():
            if part in url:
                out = fn(method, url, headers, body)
                if isinstance(out, Exception):
                    raise out
                return out
        return 404, "{}"


def _balance(company, key):
    from django.db.models import Sum

    from apps.ledger.models import JournalLine
    acc = account_for(company, key)
    agg = JournalLine.objects.filter(account=acc, entry__state="posted").aggregate(d=Sum("debit"), c=Sum("credit"))
    return (agg["d"] or 0) - (agg["c"] or 0)


# ---------------------------------------------------------------- choosing methods

def test_methods_default_to_sandbox_and_unconfigured_cannot_be_enabled(shop, monkeypatch):
    w = shop
    for k in ("MYFATOORAH_API_KEY", "MYFATOORAH_WEBHOOK_SECRET"):
        monkeypatch.delenv(k, raising=False)
    assert pay.enabled_methods(w.company) == ["sandbox"]
    with pytest.raises(BusinessError) as e:
        pay.set_methods(w.u["owner"], w.company, ["myfatoorah"])
    assert e.value.code == "payment_method_not_configured"
    with pytest.raises(Exception):
        pay.set_methods(w.u["customer_support"], w.company, ["cod"])  # needs settings.manage


def test_owner_enables_gateways_and_order_of_preference(shop, keys):
    w = shop
    pay.set_methods(w.u["owner"], w.company, ["tap", "myfatoorah", "cod"])
    assert pay.enabled_methods(w.company) == ["tap", "myfatoorah", "cod"]
    rows = {r["code"]: r for r in pay.method_rows(w.company)}
    assert rows["tap"]["configured"] and rows["tap"]["test_mode"] and rows["tap"]["enabled"]
    assert rows["hesabe"]["configured"] and not rows["hesabe"]["enabled"]
    assert "mf-test-key" not in json.dumps(rows)  # key values never leave the environment


def test_production_never_offers_sandbox(shop, settings):
    settings.DAC = {**settings.DAC, "ENVIRONMENT": "production"}
    assert pay.enabled_methods(shop.company) == []
    o = order(shop, [(shop.sku.units["unit"].pk, 4)])
    with pytest.raises(BusinessError) as e:
        pay.start_payment(o, "sandbox")
    assert e.value.code == "payment_method_unavailable"


# ---------------------------------------------------------------- cash on delivery

def test_cod_order_is_confirmed_then_cash_recorded_after_delivery(shop):
    w = shop
    pay.set_methods(w.u["owner"], w.company, ["cod"])
    o = order(w, [(w.sku.units["unit"].pk, 4)])
    a = pay.start_payment(o, "cod", ctx=CTX)
    o.refresh_from_db()
    assert a.provider == "cod" and a.status == "pending"
    assert o.status == "confirmed" and o.payment_status == "pending"
    assert not o.lines.first().reservations.filter(status="active", expires_at__isnull=False).exists()  # never expires
    with pytest.raises(BusinessError) as e:
        pay.record_cod_collection(w.u["general_manager"], o)
    assert e.value.code == "not_delivered"
    fulfil_and_deliver(w, o)
    assert _balance(w.company, "ar") == o.total  # delivered on credit until the cash comes in
    pay.record_cod_collection(w.u["general_manager"], o, "driver A")
    o.refresh_from_db()
    a.refresh_from_db()
    assert o.payment_status == "captured" and a.status == "captured" and o.amount_paid == o.total
    assert _balance(w.company, "ar") == 0 and _balance(w.company, "clearing.cod") == o.total
    with pytest.raises(BusinessError):
        pay.record_cod_collection(w.u["general_manager"], o)  # never twice


def test_cod_cancel_before_dispatch_releases_everything(shop):
    w = shop
    pay.set_methods(w.u["owner"], w.company, ["cod"])
    o = order(w, [(w.sku.units["unit"].pk, 4)])
    pay.start_payment(o, "cod", ctx=CTX)
    sales.cancel_order(w.u["sales_manager"], o, "customer changed mind")
    o.refresh_from_db()
    assert o.status == "cancelled" and o.payment_status == "unpaid" and not Refund.objects.filter(order=o).exists()
    assert o.payment_attempts.get().status == "cancelled"


def test_checkout_page_offers_methods_and_cod_lands_on_order(shop, client):
    w = shop
    pay.set_methods(w.u["owner"], w.company, ["sandbox", "cod"])
    client.post("/ar/cart/add/", {"sell_unit_id": w.sku.units["pack"].pk, "qty": 2})
    page = client.get("/ar/checkout/").content.decode()
    assert 'value="sandbox"' in page and 'value="cod"' in page
    r = client.post("/ar/checkout/", {"name": "Ali", "phone": "+96550000000", "zone_id": w.zone.pk, "block": "1",
                                      "street": "2", "building": "3", "terms": "1", "pay_method": "cod", "idem": "k-cod-1"})
    assert r.status_code == 302 and "/ar/order/" in r["Location"]
    page = client.get(r["Location"]).content.decode()
    assert "الدفع نقداً عند الاستلام" in page


# ---------------------------------------------------------------- MyFatoorah

def _mf_webhook(secret, invoice_id, status="PAID", tx_status="SUCCESS", payment_id="0707", ext=""):
    body = {"Event": {"Code": 1, "Name": "PAYMENT_STATUS_CHANGED", "CountryIsoCode": "KWT", "Reference": f"WH-{invoice_id}-{status}"},
            "Data": {"Invoice": {"Id": str(invoice_id), "Status": status, "ExternalIdentifier": ext or None},
                     "Transaction": {"Status": tx_status, "PaymentId": payment_id},
                     "Amount": {"BaseCurrency": "KWD", "ValueInBaseCurrency": "10"}}}
    s = f"Invoice.Id={invoice_id},Invoice.Status={status},Transaction.Status={tx_status},Transaction.PaymentId={payment_id},Invoice.ExternalIdentifier={ext}"
    sig = base64.b64encode(hmac.new(secret.encode(), s.encode(), hashlib.sha256).digest()).decode()
    return json.dumps(body).encode(), {"MyFatoorah-Signature": sig}


def test_myfatoorah_full_flow_with_signed_webhook(shop, keys, monkeypatch):
    w = shop
    http = FakeHTTP(monkeypatch)
    pay.set_methods(w.u["owner"], w.company, ["myfatoorah"])
    o = order(w, [(w.sku.units["unit"].pk, 4)])
    state = {"status": "Pending", "value": None}

    def send(method, url, headers, body):
        req = json.loads(body)
        assert headers["Authorization"] == "Bearer mf-test-key" and url.startswith("https://apitest.myfatoorah.com/")
        assert req["NotificationOption"] == "LNK" and Decimal(str(req["InvoiceValue"])) == o.total
        state["ref"] = req["CustomerReference"]
        return 200, json.dumps({"IsSuccess": True, "Data": {"InvoiceId": 6345386, "InvoiceURL": "https://demo.MyFatoorah.com/KWT/ie/x"}})

    def status(method, url, headers, body):
        assert json.loads(body) == {"Key": "6345386", "KeyType": "InvoiceId"}
        return 200, json.dumps({"IsSuccess": True, "Data": {"InvoiceId": 6345386, "InvoiceStatus": state["status"],
                                                             "CustomerReference": state["ref"],
                                                             "InvoiceValue": float(state["value"] or o.total)}})
    http.routes = {"/v2/SendPayment": send, "/v2/GetPaymentStatus": status}
    a = pay.start_payment(o, None, ctx=CTX)
    assert a.provider == "myfatoorah" and a.provider_ref == "6345386" and a.redirect_url.startswith("https://demo.MyFatoorah.com")

    # forged webhook (wrong secret) is refused and books nothing
    body, headers = _mf_webhook("not-the-secret", 6345386)
    assert pay.handle_webhook("myfatoorah", body, headers)[0] == 400
    # real webhook while the provider still says Pending: nothing booked
    body, headers = _mf_webhook("mf-secret", 6345386, status="PENDING", tx_status="FAILED")
    assert pay.handle_webhook("myfatoorah", body, headers)[0] == 200
    a.refresh_from_db()
    assert a.status == "pending"
    state["status"] = "Paid"
    body, headers = _mf_webhook("mf-secret", 6345386)
    assert pay.handle_webhook("myfatoorah", body, headers) == (200, {"code": "processed"})
    assert pay.handle_webhook("myfatoorah", body, headers) == (200, {"code": "duplicate_ignored"})
    o.refresh_from_db()
    a.refresh_from_db()
    assert a.status == "captured" and o.payment_status == "captured" and o.status == "confirmed"
    assert _balance(w.company, "clearing.myfatoorah") == o.total


def test_myfatoorah_amount_mismatch_is_flagged_not_booked(shop, keys, monkeypatch):
    w = shop
    http = FakeHTTP(monkeypatch)
    pay.set_methods(w.u["owner"], w.company, ["myfatoorah"])
    o = order(w, [(w.sku.units["unit"].pk, 4)])
    ref = {}
    http.routes = {
        "/v2/SendPayment": lambda m, u, h, b: (ref.update(r=json.loads(b)["CustomerReference"]) or
                                              (200, json.dumps({"IsSuccess": True, "Data": {"InvoiceId": 77, "InvoiceURL": "https://x/"}}))),
        "/v2/GetPaymentStatus": lambda m, u, h, b: (200, json.dumps({"IsSuccess": True, "Data": {
            "InvoiceStatus": "Paid", "CustomerReference": ref["r"], "InvoiceValue": 0.1}}))}
    a = pay.start_payment(o, "myfatoorah", ctx=CTX)
    pay.verify_attempt(a)
    a.refresh_from_db()
    o.refresh_from_db()
    assert a.status == "mismatch" and o.needs_resolution and o.payment_status == "pending"


def test_gateway_down_at_checkout_is_a_clear_error(shop, keys, monkeypatch):
    w = shop
    http = FakeHTTP(monkeypatch)
    http.routes = {"/v2/SendPayment": lambda *a: P.ProviderTimeout("timeout")}
    pay.set_methods(w.u["owner"], w.company, ["myfatoorah"])
    o = order(w, [(w.sku.units["unit"].pk, 4)])
    with pytest.raises(BusinessError) as e:
        pay.start_payment(o, "myfatoorah", ctx=CTX)
    assert e.value.code == "payment_provider_error"
    assert PaymentAttempt.objects.get(order=o).status == "failed"


# ---------------------------------------------------------------- Tap

def _tap_charge(charge_id, amount, status, created="1686704127943", ref_tx=""):
    return {"id": charge_id, "object": "charge", "amount": float(amount), "currency": "KWD", "status": status,
            "reference": {"gateway": "123", "payment": "29142", "transaction": ref_tx}, "transaction": {"created": created}}


def _tap_hash(key, c):
    s = (f"x_id{c['id']}x_amount{Decimal(str(c['amount'])):.3f}x_currency{c['currency']}x_gateway_reference{c['reference']['gateway']}"
         f"x_payment_reference{c['reference']['payment']}x_status{c['status']}x_created{c['transaction']['created']}")
    return hmac.new(key.encode(), s.encode(), hashlib.sha256).hexdigest()


def test_tap_charge_webhook_hashstring_and_refund_idempotent(shop, keys, monkeypatch):
    w = shop
    http = FakeHTTP(monkeypatch)
    pay.set_methods(w.u["owner"], w.company, ["tap"])
    o = order(w, [(w.sku.units["unit"].pk, 4)])
    state = {"status": "INITIATED"}

    def create(method, url, headers, body):
        if url.endswith("/refunds/"):
            req = json.loads(body)
            state.setdefault("refund_keys", []).append(req["reference"]["idempotent"])
            return 200, json.dumps({"id": "re_1", "object": "refund", "status": "REFUNDED"})
        req = json.loads(body)
        assert req["source"] == {"id": "src_all"} and req["redirect"]["url"] == CTX["return_url"]
        assert req["post"]["url"] == "https://shop.example/api/v1/webhooks/payments/tap"
        state["tx"] = req["reference"]["transaction"]
        return 200, json.dumps({"id": "chg_TS1", "status": "INITIATED", "transaction": {"url": "https://checkout.payments.tap.company?x"}})
    http.routes = {"/v2/charges/chg_TS1": lambda m, u, h, b: (200, json.dumps(_tap_charge("chg_TS1", o.total, state["status"], ref_tx=state["tx"]))),
                   "/v2/charges/": create, "/v2/refunds/": create}
    a = pay.start_payment(o, "tap", ctx=CTX)
    assert a.provider_ref == "chg_TS1"
    c = _tap_charge("chg_TS1", o.total, "CAPTURED")
    body = json.dumps(c).encode()
    assert pay.handle_webhook("tap", body, {"hashstring": "0" * 64})[0] == 400
    state["status"] = "CAPTURED"
    assert pay.handle_webhook("tap", body, {"hashstring": _tap_hash("sk_test_abc", c)}) == (200, {"code": "processed"})
    o.refresh_from_db()
    assert o.payment_status == "captured"
    r = sales.cancel_order(w.u["sales_manager"], o, "out of area") and Refund.objects.get(order=o)
    pay.approve_refund(w.u["finance_manager"], r)
    r.refresh_from_db()
    assert r.status == "succeeded" and state["refund_keys"] == [r.idempotency_key]


# ---------------------------------------------------------------- UPayments

def test_upayments_signed_requests_and_webhook(shop, keys, monkeypatch):
    w = shop
    http = FakeHTTP(monkeypatch)
    pay.set_methods(w.u["owner"], w.company, ["upayments"])
    o = order(w, [(w.sku.units["unit"].pk, 4)])
    seen = {}

    def charge(method, url, headers, body):
        expect = base64.b64encode(hmac.new(b"up-secret", (headers["X-Timestamp"] + "POST" + "charge" + body).encode(),
                                           hashlib.sha256).digest()).decode()
        assert headers["X-Signature"] == expect and url == "https://sandboxapi.upayments.com/api/v1/charge"
        seen["order_id"] = json.loads(body)["order"]["id"]
        return 201, json.dumps({"status": True, "data": {"link": "https://sandbox.upayments.com?session_id=S123"}})

    def status(method, url, headers, body):
        assert url.endswith("get-payment-status/TRK9")
        return 200, json.dumps({"status": True, "data": {"transaction": {
            "result": "CAPTURED", "total_price": f"{o.total:.3f}", "currency_type": "KWD",
            "merchant_requested_order_id": seen["order_id"], "refund_order_id": "RO1", "isTerminalStatus": True}}})
    http.routes = {"/api/v1/charge": charge, "get-payment-status": status}
    a = pay.start_payment(o, "upayments", ctx=CTX)
    assert a.provider_ref == "S123"
    url = "https://shop.example/api/v1/webhooks/payments/upayments"
    body = json.dumps({"result": "CAPTURED", "track_id": "TRK9", "requested_order_id": seen["order_id"]}).encode()
    ts = "1718365200"
    sig = base64.b64encode(hmac.new(b"up-secret", (ts + "POST" + url + body.decode()).encode(), hashlib.sha256).digest()).decode()
    assert pay.handle_webhook("upayments", body, {"X-Timestamp": ts, "X-Signature": "bad"}, url=url)[0] == 400
    assert pay.handle_webhook("upayments", body, {"X-Timestamp": ts, "X-Signature": sig}, url=url) == (200, {"code": "processed"})
    a.refresh_from_db()
    assert a.gateway_token == "TRK9" and a.status == "captured"


# ---------------------------------------------------------------- Hesabe

def test_hesabe_crypto_roundtrip_matches_documented_padding():
    key, iv = "k" * 32, "i" * 16
    enc = P.HesabeProvider.encrypt('{"a":1}', key, iv)
    assert len(bytes.fromhex(enc)) == 32  # padded to a 32-byte block, hex encoded
    assert P.HesabeProvider.decrypt(enc, key, iv) == '{"a":1}'
    assert P.HesabeProvider.decrypt("zz", key, iv) is None


def test_hesabe_unsigned_webhook_cannot_pay_another_order(shop, keys, monkeypatch):
    w = shop
    http = FakeHTTP(monkeypatch)
    pay.set_methods(w.u["owner"], w.company, ["hesabe"])
    o = order(w, [(w.sku.units["unit"].pk, 4)])
    key, iv = keys["HESABE_SECRET_KEY"], keys["HESABE_IV"]
    refs = {}

    def checkout(method, url, headers, body):
        from urllib.parse import parse_qs
        data = json.loads(P.HesabeProvider.decrypt(parse_qs(body)["data"][0], key, iv))
        assert data["paymentType"] == 0 and data["version"] == "3.0" and data["amount"] == f"{o.total:.3f}"
        refs["mine"] = data["orderReferenceNumber"]
        return 200, P.HesabeProvider.encrypt(json.dumps({"status": True, "response": {"data": "PAYTOKEN"}}), key, iv)

    def enquiry(method, url, headers, body):
        token = url.rsplit("/", 1)[1]
        ref = refs["mine"] if token == "TOK-MINE" else "someone-elses-order"
        return 200, json.dumps({"status": True, "data": {"token": token, "amount": f"{o.total:.3f}", "reference_number": ref,
                                                          "status": "SUCCESSFUL"}})
    http.routes = {"/checkout": checkout, "/api/transaction/": enquiry}
    a = pay.start_payment(o, "hesabe", ctx=CTX)
    assert a.redirect_url == "https://sandbox.hesabe.com/payment?data=PAYTOKEN"
    # attacker replays another order's successful token against our reference: not captured
    body = json.dumps({"token": "TOK-OTHER", "reference_number": refs["mine"], "status": "SUCCESSFUL"}).encode()
    assert pay.handle_webhook("hesabe", body, {})[0] == 200
    a.refresh_from_db()
    assert a.status == "pending"
    # the genuine notification still gets through (a forged token cannot block it)
    body = json.dumps({"token": "TOK-MINE", "reference_number": refs["mine"], "status": "SUCCESSFUL"}).encode()
    assert pay.handle_webhook("hesabe", body, {}) == (200, {"code": "processed"})
    a.refresh_from_db()
    assert a.status == "captured"


# ---------------------------------------------------------------- refunds without idempotency are never re-sent

def test_refund_timeout_on_non_idempotent_gateway_is_not_retried(shop, keys, monkeypatch):
    w = shop
    http = FakeHTTP(monkeypatch)
    pay.set_methods(w.u["owner"], w.company, ["myfatoorah"])
    o = order(w, [(w.sku.units["unit"].pk, 4)])
    ref = {}
    http.routes = {
        "/v2/SendPayment": lambda m, u, h, b: (ref.update(r=json.loads(b)["CustomerReference"]) or
                                              (200, json.dumps({"IsSuccess": True, "Data": {"InvoiceId": 5, "InvoiceURL": "https://x/"}}))),
        "/v2/GetPaymentStatus": lambda m, u, h, b: (200, json.dumps({"IsSuccess": True, "Data": {
            "InvoiceStatus": "Paid", "CustomerReference": ref["r"], "InvoiceValue": float(o.total)}})),
        "/v2/MakeRefund": lambda *a: P.ProviderTimeout("read timeout")}
    pay.verify_attempt(pay.start_payment(o, "myfatoorah", ctx=CTX))
    sales.cancel_order(w.u["sales_manager"], o, "customer request")
    r = Refund.objects.get(order=o)
    pay.approve_refund(w.u["finance_manager"], r)
    r.refresh_from_db()
    assert r.status == "pending"
    pay.retry_pending_refunds()
    pay.retry_pending_refunds()
    assert sum(1 for c in http.calls if "MakeRefund" in c[1]) == 1  # one call only, ever
    pay.confirm_manual_refund(w.u["finance_manager"], r, "REF-2026-1")
    r.refresh_from_db()
    o.refresh_from_db()
    assert r.status == "succeeded" and o.payment_status == "refunded"


def test_admin_payments_page(shop, keys):
    from tests.test_api_security import staff
    w = shop
    client = staff(w.u["owner"])
    page = client.get("/admin-panel/payments/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "MYFATOORAH_API_KEY" in html and "mf-test-key" not in html
    assert "/api/v1/webhooks/payments/tap" in html
    r = client.post("/admin-panel/payments/", {"methods": ["tap", "cod"], "default": "cod"})
    assert r.status_code == 302
    assert pay.enabled_methods(w.company) == ["cod", "tap"]
