"""Payment provider adapter (PAY-01). Real providers (MyFatoorah / Tap / UPayments) implement the same
interface after a contract is signed and their official API docs are reviewed. No real provider is wired.

No card data ever reaches this system: providers use hosted checkout pages.
"""
import hashlib
import hmac
import json
import time
import uuid
from decimal import Decimal

from django.conf import settings


class ProviderTimeout(Exception):
    pass


class ProviderError(Exception):
    pass


class PaymentProvider:
    code = "base"

    def create_payment(self, attempt, return_url):
        """Return (provider_ref, redirect_url)."""
        raise NotImplementedError

    def get_status(self, provider_ref):
        """Server-to-server verification. Return {status, amount, currency}."""
        raise NotImplementedError

    def refund(self, provider_ref, amount, idempotency_key):
        """Return {status: succeeded|pending|failed, refund_ref}. Must be idempotent on idempotency_key."""
        raise NotImplementedError

    def verify_webhook(self, raw_body: bytes, headers) -> bool:
        raise NotImplementedError


class SandboxProvider(PaymentProvider):
    """In-process simulator. Clearly labelled SANDBOX in the UI. Hooks allow tests to inject faults."""

    code = "sandbox"
    fail_next_refund_with_timeout = False
    webhook_tolerance_seconds = 300

    def _secret(self):
        return settings.DAC["SANDBOX_WEBHOOK_SECRET"].encode()

    def create_payment(self, attempt, return_url):
        from .models import SandboxTransaction
        ref = f"SBX-{uuid.uuid4().hex[:16].upper()}"
        SandboxTransaction.objects.create(provider_ref=ref, amount=attempt.amount, currency=attempt.currency)
        return ref, f"/sandbox-gateway/{ref}/?attempt={attempt.public_id}"

    def get_status(self, provider_ref):
        from .models import SandboxTransaction
        tx = SandboxTransaction.objects.filter(provider_ref=provider_ref).first()
        if tx is None:
            return {"status": "unknown", "amount": None, "currency": None}
        return {"status": tx.status, "amount": tx.amount, "currency": tx.currency}

    def refund(self, provider_ref, amount, idempotency_key):
        from django.db import transaction

        from .models import SandboxTransaction
        with transaction.atomic():
            tx = SandboxTransaction.objects.select_for_update().get(provider_ref=provider_ref)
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

    def verify_webhook(self, raw_body, headers):
        sig = headers.get("X-Sandbox-Signature", "")
        ts = headers.get("X-Sandbox-Timestamp", "")
        if not sig or not ts.isdigit():
            return False
        if abs(time.time() - int(ts)) > self.webhook_tolerance_seconds:
            return False
        return hmac.compare_digest(self.sign(raw_body, int(ts)), sig)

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


PROVIDERS = {"sandbox": SandboxProvider}


def get_provider(code):
    if code not in PROVIDERS:
        raise ProviderError(f"Unknown payment provider {code}")
    return PROVIDERS[code]()
