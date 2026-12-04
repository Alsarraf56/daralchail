"""Payment provider adapters (PAY-01).

Every adapter is written against the provider's official developer documentation (read Dec 2026):
  MyFatoorah  docs.myfatoorah.com      (v2 SendPayment / GetPaymentStatus / MakeRefund, Webhook V2 signature)
  Tap         developers.tap.company   (v2 charges / refunds, webhook "hashstring")
  UPayments   developers.upayments.com (api/v1 charge / get-payment-status / create-refund, HMAC headers)
  Hesabe      developer.hesabe.com     (checkout v3.0 with HesabeCrypt AES-256-CBC, api/transaction enquiry)

Rules that hold for all of them:
  * No card data ever reaches this system: the customer pays on the provider's hosted page.
  * Keys are read from environment variables only (Render → Environment). They are never stored in the database,
    shown in the admin, written to logs or audit rows.
  * The webhook body and the return page are hints only. Money is booked only after a server-to-server status call
    (get_status) confirms the amount and currency.
"""
import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from decimal import Decimal

from django.conf import settings


class ProviderTimeout(Exception):
    """The outcome is unknown (network error / timeout). Never treat as failure."""


class ProviderError(Exception):
    """The provider answered with an error, or the provider is not configured."""


def _env(name, default=""):
    return (os.environ.get(name) or default).strip()


def _flag(name, default=True):
    v = _env(name, "1" if default else "0").lower()
    return v in ("1", "true", "yes", "on")


def _num(amount):
    """KWD has 3 decimals. JSON numbers are built from the exact Decimal (no float arithmetic on money)."""
    return float(Decimal(amount).quantize(Decimal("0.001")))


def _phone_local(phone):
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if digits.startswith("00965"):
        digits = digits[5:]
    elif digits.startswith("965") and len(digits) > 8:
        digits = digits[3:]
    return digits[-8:] if len(digits) >= 8 else digits


def _http(method, url, headers=None, body=None, timeout=25):
    """Small JSON-over-HTTPS helper. Returns (status, text). Network problems raise ProviderTimeout."""
    if not url.startswith("https://"):
        raise ProviderError("only https endpoints are allowed")
    data = body.encode("utf-8") if isinstance(body, str) else body
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})  # noqa: S310 (https only, fixed hosts)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ProviderTimeout(f"{type(exc).__name__}") from None


def _json(text):
    try:
        return json.loads(text)
    except ValueError:
        return None


class PaymentProvider:
    code = "base"
    name_ar = name_en = ""
    env_vars = ()            # names only; values never leave os.environ
    online = True            # False for cash on delivery
    refund_mode = "manual"   # api_idempotent: safe to retry | api_once: call once, never auto-retry | manual
    dashboard_url = ""

    # ---- configuration ----
    @classmethod
    def missing_env(cls):
        return [n for n in cls.env_vars if not _env(n)]

    @classmethod
    def configured(cls):
        return not cls.missing_env()

    @classmethod
    def test_mode(cls):
        return True

    # ---- operations ----
    def create_payment(self, attempt, ctx):
        """ctx: return_url, webhook_url, lang, customer {name, phone, email}, order_number.
        Return (provider_ref, redirect_url)."""
        raise NotImplementedError

    def get_status(self, attempt):
        """Server-to-server verification. Return {status: captured|failed|pending|unknown, amount, currency}."""
        raise NotImplementedError

    def refund(self, attempt, amount, idempotency_key, reason=""):
        """Return {status: succeeded|pending|failed, refund_ref}."""
        raise ProviderError("refund_manual")

    def verify_webhook(self, raw_body: bytes, headers, url="") -> bool:
        raise NotImplementedError

    def parse_webhook(self, raw_body: bytes):
        """Return dict(event_id, type, ref, attempt_key, token, amount, currency) or None if malformed."""
        raise NotImplementedError

    def token_from_return(self, params):
        """Gateway transaction id carried on the customer's return URL, if any (a hint, verified later)."""
        return ""


# ---------------------------------------------------------------- sandbox (simulator, never in production)

class SandboxProvider(PaymentProvider):
    """In-process simulator. Clearly labelled SANDBOX in the UI. Hooks allow tests to inject faults."""

    code = "sandbox"
    name_ar, name_en = "دفع تجريبي (محاكاة)", "Sandbox (simulation)"
    refund_mode = "api_idempotent"
    fail_next_refund_with_timeout = False
    webhook_tolerance_seconds = 300

    @classmethod
    def configured(cls):
        return settings.DAC["ENVIRONMENT"] != "production"

    def _secret(self):
        return settings.DAC["SANDBOX_WEBHOOK_SECRET"].encode()

    def create_payment(self, attempt, ctx=None):
        from .models import SandboxTransaction
        ref = f"SBX-{uuid.uuid4().hex[:16].upper()}"
        SandboxTransaction.objects.create(provider_ref=ref, amount=attempt.amount, currency=attempt.currency)
        return ref, f"/sandbox-gateway/{ref}/?attempt={attempt.public_id}"

    def get_status(self, attempt):
        from .models import SandboxTransaction
        tx = SandboxTransaction.objects.filter(provider_ref=attempt.provider_ref).first()
        if tx is None:
            return {"status": "unknown", "amount": None, "currency": None}
        return {"status": tx.status, "amount": tx.amount, "currency": tx.currency}

    def refund(self, attempt, amount, idempotency_key, reason=""):
        from django.db import transaction

        from .models import SandboxTransaction
        with transaction.atomic():
            tx = SandboxTransaction.objects.select_for_update().get(provider_ref=attempt.provider_ref)
            if idempotency_key in tx.refund_keys:  # provider-side dedupe: a retry never refunds twice
                return {"status": "succeeded", "refund_ref": f"R-{idempotency_key[-10:]}"}
            if tx.status != "captured" or tx.refunded + Decimal(amount) > tx.amount:
                return {"status": "failed", "refund_ref": ""}
            tx.refunded += Decimal(amount)
            tx.refund_keys = tx.refund_keys + [idempotency_key]
            tx.save()
        if SandboxProvider.fail_next_refund_with_timeout:
            SandboxProvider.fail_next_refund_with_timeout = False
            raise ProviderTimeout("sandbox refund response timed out (refund WAS applied provider-side)")
        return {"status": "succeeded", "refund_ref": f"R-{idempotency_key[-10:]}"}

    # --- webhook signing (HMAC-SHA256 over "timestamp.body") ---
    def sign(self, raw_body: bytes, timestamp: int) -> str:
        return hmac.new(self._secret(), f"{timestamp}.".encode() + raw_body, hashlib.sha256).hexdigest()

    def verify_webhook(self, raw_body, headers, url=""):
        sig = headers.get("X-Sandbox-Signature", "")
        ts = headers.get("X-Sandbox-Timestamp", "")
        if not sig or not ts.isdigit():
            return False
        if abs(time.time() - int(ts)) > self.webhook_tolerance_seconds:
            return False
        return hmac.compare_digest(self.sign(raw_body, int(ts)), sig)

    def parse_webhook(self, raw_body):
        data = _json(raw_body.decode("utf-8", "replace"))
        if not isinstance(data, dict) or not isinstance(data.get("data", {}), dict):
            return None
        d = data.get("data", {})
        return {"event_id": str(data.get("id", "")), "type": str(data.get("type", "")), "ref": str(d.get("reference", "")),
                "amount": str(d.get("amount", "")), "currency": str(d.get("currency", ""))}

    def simulate_customer_payment(self, provider_ref, outcome="captured"):
        """What the hosted page does when the shopper pays. Returns a signed webhook (body, headers)."""
        from .models import SandboxTransaction
        tx = SandboxTransaction.objects.get(provider_ref=provider_ref)
        if tx.status == "pending":
            tx.status = outcome
            tx.save(update_fields=["status"])
        return self.build_webhook(provider_ref, f"payment.{tx.status}")

    def build_webhook(self, provider_ref, event_type, event_id=None, amount=None, currency=None):
        from .models import SandboxTransaction
        tx = SandboxTransaction.objects.get(provider_ref=provider_ref)
        body = json.dumps({"id": event_id or f"evt_{uuid.uuid4().hex[:20]}", "type": event_type,
                           "data": {"reference": provider_ref, "amount": str(amount or tx.amount),
                                    "currency": currency or tx.currency}}).encode()
        ts = int(time.time())
        return body, {"X-Sandbox-Signature": self.sign(body, ts), "X-Sandbox-Timestamp": str(ts)}


# ---------------------------------------------------------------- cash on delivery

class CodProvider(PaymentProvider):
    """Cash on delivery: no gateway. The order is confirmed at checkout; staff record the cash after delivery."""

    code = "cod"
    name_ar, name_en = "الدفع عند الاستلام (كاش)", "Cash on delivery"
    online = False
    refund_mode = "manual"

    @classmethod
    def configured(cls):
        return True

    def create_payment(self, attempt, ctx):
        return f"COD-{attempt.public_id.hex[:20].upper()}", ctx["return_url"]

    def get_status(self, attempt):
        return {"status": "captured" if attempt.status == "captured" else "pending", "amount": attempt.amount,
                "currency": attempt.currency}

    def verify_webhook(self, raw_body, headers, url=""):
        return False

    def parse_webhook(self, raw_body):
        return None


# ---------------------------------------------------------------- MyFatoorah

class MyFatoorahProvider(PaymentProvider):
    code = "myfatoorah"
    name_ar, name_en = "ماي فاتورة (كي نت، فيزا، ماستر، أبل باي)", "MyFatoorah (KNET, Visa, Mastercard, Apple Pay)"
    env_vars = ("MYFATOORAH_API_KEY", "MYFATOORAH_WEBHOOK_SECRET")
    refund_mode = "api_once"  # MakeRefund has no idempotency key
    dashboard_url = "https://portal.myfatoorah.com/"

    @classmethod
    def test_mode(cls):
        return _flag("MYFATOORAH_TEST_MODE", True)

    def _base(self):
        return "https://apitest.myfatoorah.com" if self.test_mode() else "https://api.myfatoorah.com"

    def _call(self, path, payload):
        status, text = _http("POST", self._base() + path, {
            "Authorization": f"Bearer {_env('MYFATOORAH_API_KEY')}", "Content-Type": "application/json",
            "Accept": "application/json"}, json.dumps(payload))
        data = _json(text)
        if not isinstance(data, dict) or not data.get("IsSuccess"):
            msg = (data or {}).get("Message") if isinstance(data, dict) else ""
            raise ProviderError(f"myfatoorah {path} http {status}: {str(msg)[:150]}")
        return data.get("Data") or {}

    def create_payment(self, attempt, ctx):
        c = ctx["customer"]
        payload = {"CustomerName": (c.get("name") or "Customer")[:60], "NotificationOption": "LNK",
                   "InvoiceValue": _num(attempt.amount), "DisplayCurrencyIso": attempt.currency,
                   "Language": "AR" if ctx.get("lang") == "ar" else "EN",
                   "CustomerReference": attempt.public_id.hex, "UserDefinedField": ctx.get("order_number", "")[:50],
                   "CallBackUrl": ctx["return_url"], "ErrorUrl": ctx["return_url"]}
        mobile = _phone_local(c.get("phone"))
        if mobile:
            payload.update({"MobileCountryCode": "+965", "CustomerMobile": mobile})
        if c.get("email"):
            payload["CustomerEmail"] = c["email"][:100]
        d = self._call("/v2/SendPayment", payload)
        if not d.get("InvoiceId") or not d.get("InvoiceURL"):
            raise ProviderError("myfatoorah: no invoice link returned")
        return str(d["InvoiceId"]), d["InvoiceURL"]

    def get_status(self, attempt):
        d = self._call("/v2/GetPaymentStatus", {"Key": attempt.provider_ref, "KeyType": "InvoiceId"})
        st = str(d.get("InvoiceStatus", "")).lower()
        status = {"paid": "captured", "canceled": "failed", "cancelled": "failed", "pending": "pending"}.get(st, "unknown")
        if str(d.get("CustomerReference") or attempt.public_id.hex) != attempt.public_id.hex:
            return {"status": "unknown", "amount": None, "currency": None}  # invoice does not belong to this attempt
        # InvoiceValue is in the account's base currency (KWD for a Kuwait portal account).
        return {"status": status, "amount": Decimal(str(d.get("InvoiceValue"))) if d.get("InvoiceValue") is not None else None,
                "currency": "KWD"}

    def refund(self, attempt, amount, idempotency_key, reason=""):
        d = self._call("/v2/MakeRefund", {"KeyType": "InvoiceId", "Key": attempt.provider_ref, "Amount": _num(amount),
                                           "ServiceChargeOnCustomer": False, "Comment": reason[:200],
                                           "ExternalIdentifier": idempotency_key[:100]})
        return {"status": "succeeded", "refund_ref": str(d.get("RefundReference") or d.get("RefundId") or "")}

    # Webhook V2: header MyFatoorah-Signature = base64(HMAC-SHA256(secret, "k=v,k=v,...")) with the event's field order.
    SIGNED_FIELDS = (("Invoice", "Id"), ("Invoice", "Status"), ("Transaction", "Status"), ("Transaction", "PaymentId"),
                     ("Invoice", "ExternalIdentifier"))

    def verify_webhook(self, raw_body, headers, url=""):
        sig = headers.get("MyFatoorah-Signature", "")
        data = _json(raw_body.decode("utf-8", "replace"))
        secret = _env("MYFATOORAH_WEBHOOK_SECRET")
        if not sig or not secret or not isinstance(data, dict):
            return False
        if (data.get("Event") or {}).get("Code") != 1:
            return False  # only PAYMENT_STATUS_CHANGED is handled (its signed field list is documented above)
        d = data.get("Data") or {}
        parts = []
        for obj, field in self.SIGNED_FIELDS:
            v = (d.get(obj) or {}).get(field)
            parts.append(f"{obj}.{field}={'' if v is None else v}")
        expected = base64.b64encode(hmac.new(secret.encode("utf-8"), ",".join(parts).encode("utf-8"), hashlib.sha256).digest()).decode()
        return hmac.compare_digest(expected, sig)

    def parse_webhook(self, raw_body):
        data = _json(raw_body.decode("utf-8", "replace"))
        if not isinstance(data, dict) or not isinstance(data.get("Event"), dict):
            return None
        if data["Event"].get("Code") != 1:
            return {"ignore": True}  # refund/supplier/... events: nothing to do here
        d = data.get("Data") or {}
        inv = d.get("Invoice") or {}
        amt = d.get("Amount") or {}
        return {"event_id": str(data["Event"].get("Reference", "")), "type": str(data["Event"].get("Name", "")),
                "ref": str(inv.get("Id", "")), "amount": str(amt.get("ValueInBaseCurrency", "")),
                "currency": str(amt.get("BaseCurrency", ""))}


# ---------------------------------------------------------------- Tap Payments

class TapProvider(PaymentProvider):
    code = "tap"
    name_ar, name_en = "تاب (كي نت، فيزا، ماستر، أبل باي)", "Tap (KNET, Visa, Mastercard, Apple Pay)"
    env_vars = ("TAP_SECRET_KEY",)
    refund_mode = "api_idempotent"  # reference.idempotent
    dashboard_url = "https://businesses.tap.company/"
    BASE = "https://api.tap.company/v2"

    @classmethod
    def test_mode(cls):
        return _env("TAP_SECRET_KEY").startswith("sk_test_")

    def _headers(self, lang="en"):
        return {"Authorization": f"Bearer {_env('TAP_SECRET_KEY')}", "Content-Type": "application/json",
                "Accept": "application/json", "lang_code": lang}

    def _check(self, status, text, what):
        data = _json(text)
        if status >= 400 or not isinstance(data, dict) or data.get("errors"):
            err = ((data or {}).get("errors") or [{}])[0] if isinstance(data, dict) else {}
            raise ProviderError(f"tap {what} http {status}: {str(err.get('description', ''))[:150]}")
        return data

    def create_payment(self, attempt, ctx):
        c = ctx["customer"]
        customer = {"first_name": (c.get("name") or "Customer")[:50]}
        if c.get("email"):
            customer["email"] = c["email"][:100]
        mobile = _phone_local(c.get("phone"))
        if mobile:
            customer["phone"] = {"country_code": "965", "number": mobile}
        payload = {"amount": _num(attempt.amount), "currency": attempt.currency, "customer_initiated": True,
                   "threeDSecure": True, "save_card": False, "description": f"Order {ctx.get('order_number', '')}"[:100],
                   "metadata": {"udf1": ctx.get("order_number", "")},
                   "reference": {"transaction": attempt.public_id.hex, "order": ctx.get("order_number", ""),
                                 "idempotent": attempt.public_id.hex},
                   "customer": customer, "source": {"id": "src_all"},
                   "post": {"url": ctx["webhook_url"]}, "redirect": {"url": ctx["return_url"]}}
        status, text = _http("POST", f"{self.BASE}/charges/", self._headers(ctx.get("lang", "en")), json.dumps(payload))
        d = self._check(status, text, "create charge")
        url = (d.get("transaction") or {}).get("url")
        if not d.get("id") or not url:
            raise ProviderError("tap: no payment page returned")
        return d["id"], url

    def get_status(self, attempt):
        status, text = _http("GET", f"{self.BASE}/charges/{urllib.parse.quote(attempt.provider_ref)}", self._headers())
        d = self._check(status, text, "retrieve charge")
        st = str(d.get("status", "")).upper()
        if (d.get("reference") or {}).get("transaction") not in (None, "", attempt.public_id.hex):
            return {"status": "unknown", "amount": None, "currency": None}
        mapped = "captured" if st == "CAPTURED" else ("pending" if st in ("INITIATED", "IN_PROGRESS", "") else "failed")
        return {"status": mapped, "amount": Decimal(str(d.get("amount"))) if d.get("amount") is not None else None,
                "currency": d.get("currency")}

    def refund(self, attempt, amount, idempotency_key, reason=""):
        payload = {"charge_id": attempt.provider_ref, "amount": _num(amount), "currency": attempt.currency,
                   "reason": "requested_by_customer", "reference": {"merchant": idempotency_key[:50],
                                                                    "idempotent": idempotency_key[:100]},
                   "metadata": {"udf1": reason[:100]}}
        status, text = _http("POST", f"{self.BASE}/refunds/", self._headers(), json.dumps(payload))
        d = self._check(status, text, "refund")
        st = str(d.get("status", "")).upper()
        mapped = "succeeded" if st == "REFUNDED" else ("pending" if st in ("PENDING", "IN_PROGRESS", "INITIATED") else "failed")
        return {"status": mapped, "refund_ref": str(d.get("id", ""))}

    @staticmethod
    def _amount_str(amount, currency):
        places = 3 if currency in ("KWD", "BHD", "OMR", "JOD") else 2
        return f"{Decimal(str(amount)):.{places}f}"

    def verify_webhook(self, raw_body, headers, url=""):
        posted = headers.get("hashstring", "")
        data = _json(raw_body.decode("utf-8", "replace"))
        key = _env("TAP_SECRET_KEY")
        if not posted or not key or not isinstance(data, dict) or data.get("object") != "charge":
            return False
        ref = data.get("reference") or {}
        s = (f"x_id{data.get('id', '')}x_amount{self._amount_str(data.get('amount', 0), data.get('currency', ''))}"
             f"x_currency{data.get('currency', '')}x_gateway_reference{ref.get('gateway', '') or ''}"
             f"x_payment_reference{ref.get('payment', '') or ''}x_status{data.get('status', '')}"
             f"x_created{(data.get('transaction') or {}).get('created', '')}")
        expected = hmac.new(key.encode("utf-8"), s.encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, posted)

    def parse_webhook(self, raw_body):
        data = _json(raw_body.decode("utf-8", "replace"))
        if not isinstance(data, dict) or not data.get("id"):
            return None
        if data.get("object") != "charge":
            return {"ignore": True}  # refund notifications: refunds are confirmed synchronously
        return {"event_id": f"{data['id']}:{data.get('status', '')}", "type": f"charge.{str(data.get('status', '')).lower()}",
                "ref": str(data["id"]), "amount": str(data.get("amount", "")), "currency": str(data.get("currency", ""))}

    def token_from_return(self, params):
        return params.get("tap_id", "")


# ---------------------------------------------------------------- UPayments

class UPaymentsProvider(PaymentProvider):
    code = "upayments"
    name_ar, name_en = "يو بيمنتس (كي نت، فيزا، ماستر، أبل باي)", "UPayments (KNET, Visa, Mastercard, Apple Pay)"
    env_vars = ("UPAYMENTS_API_KEY", "UPAYMENTS_API_SECRET")
    refund_mode = "api_once"  # create-refund has no idempotency key
    dashboard_url = "https://my.upayments.com/"

    @classmethod
    def test_mode(cls):
        return _flag("UPAYMENTS_TEST_MODE", True)

    def _base(self):
        return "https://sandboxapi.upayments.com/api/v1/" if self.test_mode() else "https://uapi.upayments.com/api/v1/"

    def _sign(self, payload):
        return base64.b64encode(hmac.new(_env("UPAYMENTS_API_SECRET").encode("utf-8"), payload.encode("utf-8"),
                                         hashlib.sha256).digest()).decode()

    def _call(self, method, path, body=None):
        """path is the part after /api/v1/ (used as-is in the HMAC payload: timestamp + METHOD + path + body)."""
        raw = json.dumps(body, separators=(",", ":")) if body is not None else ""
        ts = str(int(time.time()))
        headers = {"Authorization": f"Bearer {_env('UPAYMENTS_API_KEY')}", "Accept": "application/json",
                   "X-Timestamp": ts, "X-Signature": self._sign(ts + method + path + raw)}
        if body is not None:
            headers["Content-Type"] = "application/json"
        status, text = _http(method, self._base() + path, headers, raw if body is not None else None)
        data = _json(text)
        if status >= 400 or not isinstance(data, dict) or data.get("status") is not True:
            msg = data.get("message", "") if isinstance(data, dict) else ""
            raise ProviderError(f"upayments {path.split('?')[0]} http {status}: {str(msg)[:150]}")
        return data.get("data") or {}

    def create_payment(self, attempt, ctx):
        c = ctx["customer"]
        customer = {"name": (c.get("name") or "Customer")[:50]}
        if c.get("email"):
            customer["email"] = c["email"][:50]
        mobile = _phone_local(c.get("phone"))
        if mobile:
            customer["mobile"] = f"+965{mobile}"
        body = {"order": {"id": attempt.public_id.hex, "reference": ctx.get("order_number", ""),
                          "description": f"Order {ctx.get('order_number', '')}", "currency": attempt.currency,
                          "amount": _num(attempt.amount)},
                "language": "ar" if ctx.get("lang") == "ar" else "en",
                "reference": {"id": ctx.get("order_number", "") or attempt.public_id.hex},
                "customer": customer, "returnUrl": ctx["return_url"], "cancelUrl": ctx["return_url"],
                "notificationUrl": ctx["webhook_url"]}
        d = self._call("POST", "charge", body)
        link = d.get("link")
        if not link:
            raise ProviderError("upayments: no payment link returned")
        session = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("session_id", [""])[0]
        return session or attempt.public_id.hex, link

    def _status_data(self, attempt):
        if attempt.gateway_token:  # track_id, from the webhook or the return URL
            d = self._call("GET", f"get-payment-status/{urllib.parse.quote(attempt.gateway_token)}")
        elif attempt.provider_ref and attempt.provider_ref != attempt.public_id.hex:
            d = self._call("GET", f"get-payment-status?session_id={urllib.parse.quote(attempt.provider_ref)}")
        else:
            return None
        return d.get("transaction") or {}

    def get_status(self, attempt):
        t = self._status_data(attempt)
        if not t:
            return {"status": "pending", "amount": None, "currency": None}
        requested = t.get("merchant_requested_order_id") or t.get("requested_order_id")
        if requested and requested != attempt.public_id.hex:
            return {"status": "unknown", "amount": None, "currency": None}
        result = str(t.get("result", "")).upper()
        if result == "CAPTURED":
            status = "captured"
        elif t.get("isTerminalStatus") or result in ("NOT CAPTURED", "CANCELED", "CANCELLED", "FAILED", "VOIDED"):
            status = "failed"
        else:
            status = "pending"
        amount = t.get("total_price")
        return {"status": status, "amount": Decimal(str(amount)) if amount not in (None, "") else None,
                "currency": t.get("currency_type") or attempt.currency}

    def refund(self, attempt, amount, idempotency_key, reason=""):
        t = self._status_data(attempt) or {}
        order_id = t.get("refund_order_id") or t.get("order_id")
        if not order_id:
            raise ProviderError("upayments: refund order id not available")
        d = self._call("POST", "create-refund", {"orderId": order_id, "totalPrice": _num(amount),
                                                 "reference": idempotency_key[:255]})
        return {"status": "succeeded", "refund_ref": str(d.get("refundArn") or d.get("refundOrderId") or "")}

    def verify_webhook(self, raw_body, headers, url=""):
        sig, ts = headers.get("X-Signature", ""), headers.get("X-Timestamp", "")
        if not sig or not ts or not url or not _env("UPAYMENTS_API_SECRET"):
            return False
        payload = ts + "POST" + url + raw_body.decode("utf-8", "replace")
        return hmac.compare_digest(self._sign(payload), sig)

    def parse_webhook(self, raw_body):
        data = _json(raw_body.decode("utf-8", "replace"))
        if not isinstance(data, dict) or not data.get("track_id"):
            return None
        return {"event_id": f"{data['track_id']}:{data.get('result', '')}", "type": str(data.get("result", ""))[:60],
                "attempt_key": str(data.get("requested_order_id", "")), "token": str(data["track_id"])[:100],
                "amount": "", "currency": ""}

    def token_from_return(self, params):
        return params.get("track_id", "")


# ---------------------------------------------------------------- Hesabe

class HesabeProvider(PaymentProvider):
    code = "hesabe"
    name_ar, name_en = "حسابي (كي نت، فيزا، ماستر، أبل باي)", "Hesabe (KNET, Visa, Mastercard, Apple Pay)"
    env_vars = ("HESABE_MERCHANT_CODE", "HESABE_ACCESS_CODE", "HESABE_SECRET_KEY", "HESABE_IV")
    refund_mode = "manual"  # the refund API needs a merchant-panel login; refunds are made in the Hesabe panel
    dashboard_url = "https://merchant.hesabe.com/merchant"

    @classmethod
    def test_mode(cls):
        return _flag("HESABE_TEST_MODE", True)

    def _base(self):
        return "https://sandbox.hesabe.com" if self.test_mode() else "https://api.hesabe.com"

    # HesabeCrypt: AES-256-CBC, key/IV as UTF-8 bytes, PKCS#5-style padding to a 32-byte block, hex output.
    @staticmethod
    def encrypt(text, key, iv):
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        raw = text.encode("utf-8")
        pad = 32 - (len(raw) % 32)
        raw += bytes([pad]) * pad
        enc = Cipher(algorithms.AES(key.encode("utf-8")), modes.CBC(iv.encode("utf-8"))).encryptor()
        return (enc.update(raw) + enc.finalize()).hex()

    @staticmethod
    def decrypt(hex_text, key, iv):
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        hex_text = (hex_text or "").strip().strip('"')
        try:
            raw = bytes.fromhex(hex_text)
        except ValueError:
            return None
        if not raw or len(raw) % 16:
            return None
        dec = Cipher(algorithms.AES(key.encode("utf-8")), modes.CBC(iv.encode("utf-8"))).decryptor()
        out = dec.update(raw) + dec.finalize()
        pad = out[-1]
        if pad < 1 or pad > 32 or out[-pad:] != bytes([pad]) * pad:
            return None
        return out[:-pad].decode("utf-8", "replace")

    def _keys(self):
        return _env("HESABE_SECRET_KEY"), _env("HESABE_IV")

    def create_payment(self, attempt, ctx):
        c = ctx["customer"]
        payload = {"merchantCode": _env("HESABE_MERCHANT_CODE"), "amount": f"{Decimal(attempt.amount):.3f}",
                   "paymentType": 0, "currency": attempt.currency, "responseUrl": ctx["return_url"],
                   "failureUrl": ctx["return_url"], "version": "3.0", "orderReferenceNumber": attempt.public_id.hex,
                   "name": (c.get("name") or "")[:50], "variable1": ctx.get("order_number", ""),
                   "webhookUrl": ctx["webhook_url"]}
        mobile = _phone_local(c.get("phone"))
        if len(mobile) == 8:
            payload["mobile_number"] = mobile
        if c.get("email"):
            payload["email"] = c["email"][:100]
        key, iv = self._keys()
        status, text = _http("POST", self._base() + "/checkout",
                             {"accessCode": _env("HESABE_ACCESS_CODE"), "Accept": "application/json",
                              "Content-Type": "application/x-www-form-urlencoded"},
                             urllib.parse.urlencode({"data": self.encrypt(json.dumps(payload), key, iv)}))
        plain = self.decrypt(text, key, iv)
        data = _json(plain) if plain else _json(text)
        token = ((data or {}).get("response") or {}).get("data") if isinstance(data, dict) else None
        if status >= 400 or not isinstance(data, dict) or not data.get("status") or not token:
            raise ProviderError(f"hesabe checkout http {status}: {str((data or {}).get('message', ''))[:150]}")
        return attempt.public_id.hex, f"{self._base()}/payment?data={urllib.parse.quote(str(token))}"

    def get_status(self, attempt):
        if not attempt.gateway_token:  # the transaction token arrives with the webhook or the return URL
            return {"status": "pending", "amount": None, "currency": None}
        status, text = _http("GET", f"{self._base()}/api/transaction/{urllib.parse.quote(attempt.gateway_token)}",
                             {"accessCode": _env("HESABE_ACCESS_CODE"), "Accept": "application/json"})
        data = _json(text)
        if data is None:
            plain = self.decrypt(text, *self._keys())
            data = _json(plain) if plain else None
        if status >= 400 or not isinstance(data, dict) or not isinstance(data.get("data"), dict):
            raise ProviderError(f"hesabe enquiry http {status}")
        t = data["data"]
        if str(t.get("reference_number", "")) != attempt.public_id.hex:
            return {"status": "unknown", "amount": None, "currency": None}  # token belongs to another order
        st = str(t.get("status", "")).upper()
        mapped = "captured" if st in ("SUCCESSFUL", "CAPTURED", "SUCCESS", "ACCEPT") else (
            "pending" if st in ("PENDING", "INITIATED", "") else "failed")
        amount = t.get("amount")
        return {"status": mapped, "amount": Decimal(str(amount)) if amount not in (None, "") else None,
                "currency": attempt.currency}  # the enquiry reports amounts in the checkout currency

    def verify_webhook(self, raw_body, headers, url=""):
        # Hesabe does not sign webhooks. The body is used only to learn the transaction token; the status is then
        # fetched from Hesabe (enquiry API with our access code) and must name this attempt's reference number.
        return True

    def parse_webhook(self, raw_body):
        data = _json(raw_body.decode("utf-8", "replace"))
        if not isinstance(data, dict) or not data.get("token"):
            return None
        return {"event_id": f"{data['token']}:{data.get('status', '')}"[:120], "type": str(data.get("status", ""))[:60],
                "attempt_key": str(data.get("reference_number", "")), "token": str(data["token"])[:100],
                "amount": str(data.get("amount", "")), "currency": ""}

    def token_from_return(self, params):
        enc = params.get("data", "")
        if not enc:
            return ""
        plain = self.decrypt(enc, *self._keys())
        d = ((_json(plain) or {}).get("response") or {}).get("data") if plain else None
        if not isinstance(d, dict):
            return ""
        return str(d.get("token") or d.get("paymentToken") or "")


PROVIDERS = {p.code: p for p in (SandboxProvider, CodProvider, MyFatoorahProvider, TapProvider, UPaymentsProvider, HesabeProvider)}
REAL_GATEWAYS = ("myfatoorah", "tap", "upayments", "hesabe")


def get_provider(code):
    if code not in PROVIDERS:
        raise ProviderError(f"Unknown payment provider {code}")
    return PROVIDERS[code]()
