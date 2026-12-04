"""Payment orchestration (PAY-01..03). Never trusts the browser or the webhook body: every status
change is verified server-to-server with the provider (get_status) and compared with the order."""
import csv
import io
import json
import uuid
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.errors import BusinessError, ConflictError
from apps.core.money import D, q
from apps.core.services import audit, enqueue, next_number, sha256_bytes
from apps.iam.authz import require, require_not_self
from apps.ledger.services import Line, post_event

from .models import GatewayEvent, PaymentAttempt, Refund, Settlement, SettlementLine
from .providers import ProviderTimeout, get_provider


def start_payment(order, provider_code="sandbox", idempotency_key=None, return_url=""):
    if order.status == "cancelled":
        raise ConflictError("order_cancelled", "Order is cancelled", "الطلب ملغي")
    if order.payment_status in ("captured", "partially_refunded", "refunded"):
        raise ConflictError("already_paid", "Order is already paid", "الطلب مدفوع مسبقاً")
    idempotency_key = idempotency_key or f"{order.public_id}:{uuid.uuid4().hex}"
    existing = PaymentAttempt.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing
    provider = get_provider(provider_code)
    amount = order.total - order.amount_paid
    with transaction.atomic():
        attempt = PaymentAttempt.objects.create(company=order.company, order=order, provider=provider_code,
                                                idempotency_key=idempotency_key, amount=amount, currency=order.currency_id)
        ref, url = provider.create_payment(attempt, return_url)
        attempt.provider_ref, attempt.redirect_url, attempt.status = ref, url, "pending"
        attempt.save()
        from apps.sales.services import transition
        from apps.sales.models import Order
        o = Order.objects.select_for_update().get(pk=order.pk)
        if o.payment_status in ("unpaid", "failed"):
            transition(o, "payment_status", "pending", None, f"attempt {attempt.public_id}")
        audit("payments.attempt.create", "PaymentAttempt", attempt.pk, company=order.company,
              after={"order": order.number, "amount": amount, "provider": provider_code})
    return attempt


def verify_attempt(attempt):
    """Server-to-server verification and application. Safe to call any number of times."""
    from apps.sales import services as sales
    provider = get_provider(attempt.provider)
    remote = provider.get_status(attempt.provider_ref)
    with transaction.atomic():
        a = PaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
        a.last_checked_at = timezone.now()
        if a.status in ("captured", "mismatch"):
            a.save(update_fields=["last_checked_at"])
            return a
        if remote["status"] == "captured":
            if D(remote["amount"]) != a.amount or remote["currency"] != a.currency:  # T07
                a.status, a.last_error = "mismatch", f"provider {remote['amount']} {remote['currency']} != {a.amount} {a.currency}"
                a.verified_amount, a.verified_currency = D(remote["amount"]), remote["currency"] or ""
                a.save()
                order = a.order
                order.needs_resolution, order.resolution_reason = True, "payment_amount_mismatch"
                order.save(update_fields=["needs_resolution", "resolution_reason"])
                audit("payments.mismatch", "PaymentAttempt", a.pk, company=a.company, outcome="error", reason=a.last_error)
                enqueue("alert.payment", {"attempt": str(a.public_id), "reason": "mismatch"})
                return a
            a.status, a.captured_at = "captured", timezone.now()
            a.verified_amount, a.verified_currency = D(remote["amount"]), remote["currency"]
            a.save()
            sales.on_payment_captured(a)
        elif remote["status"] == "failed":
            a.status, a.last_error = "failed", "declined by provider"
            a.save()
            sales.on_payment_failed(a)
        else:
            a.save(update_fields=["last_checked_at"])
    return a


def handle_webhook(provider_code, raw_body: bytes, headers):
    """Returns (http_status, body). Unique event id gives exactly-once processing (T05, T08)."""
    provider = get_provider(provider_code)
    try:
        data = json.loads(raw_body.decode("utf-8"))
        event_id = str(data.get("id", ""))[:120]
        ref = str(data.get("data", {}).get("reference", ""))[:100]
        etype = str(data.get("type", ""))[:60]
    except (ValueError, UnicodeDecodeError, AttributeError):
        audit("payments.webhook.malformed", "GatewayEvent", "", outcome="denied", reason=provider_code)
        return 400, {"code": "malformed"}
    sanitized = {"type": etype, "reference": ref, "amount": str(data.get("data", {}).get("amount", ""))[:30],
                 "currency": str(data.get("data", {}).get("currency", ""))[:3]}
    if not provider.verify_webhook(raw_body, headers):
        audit("payments.webhook.bad_signature", "GatewayEvent", event_id, outcome="denied", reason=provider_code,
              after={"reference": ref, "type": etype})
        return 400, {"code": "invalid_signature"}
    try:
        with transaction.atomic():
            ev = GatewayEvent.objects.create(provider=provider_code, event_id=event_id, event_type=etype, provider_ref=ref,
                                             payload=sanitized, signature_valid=True)
    except IntegrityError:
        return 200, {"code": "duplicate_ignored"}
    attempt = PaymentAttempt.objects.filter(provider=provider_code, provider_ref=ref).first()
    if attempt is None:
        ev.status, ev.error = "ignored", "unknown reference"
        ev.save()
        return 200, {"code": "unknown_reference"}
    try:
        ev.attempts += 1
        verify_attempt(attempt)  # body is a hint only; status comes from the provider API
        ev.status, ev.processed_at = "processed", timezone.now()
        ev.save()
    except Exception as exc:  # keep the event for retry by the worker
        ev.status, ev.error = ("dead" if ev.attempts >= 8 else "failed"), str(exc)[:300]
        ev.save()
        return 500, {"code": "retry"}
    return 200, {"code": "processed"}


def retry_failed_events():
    n = 0
    for ev in GatewayEvent.objects.filter(status="failed"):
        attempt = PaymentAttempt.objects.filter(provider=ev.provider, provider_ref=ev.provider_ref).first()
        ev.attempts += 1
        try:
            if attempt:
                verify_attempt(attempt)
            ev.status, ev.processed_at = "processed", timezone.now()
        except Exception as exc:
            ev.status = "dead" if ev.attempts >= 8 else "failed"
            ev.error = str(exc)[:300]
        ev.save()
        n += 1
    return n


def reconcile_order(order):
    for a in order.payment_attempts.filter(status__in=["pending", "created"]):
        verify_attempt(a)


def reconcile_pending(older_than_minutes=2):
    """Job: poll the provider for attempts stuck in pending (customer closed the browser, T06)."""
    cutoff = timezone.now() - timezone.timedelta(minutes=older_than_minutes)
    n = 0
    for a in PaymentAttempt.objects.filter(status="pending", created_at__lt=cutoff):
        verify_attempt(a)
        n += 1
    return n


# ---------------- refunds (T09) ----------------

def request_refund(actor, order, amount, reason, kind="advance", credit_note=None, system=False):
    if not system:
        require(actor, "payments.refund.request", company=order.company)
    amount = q(amount)
    attempt = order.payment_attempts.filter(status="captured").order_by("-captured_at").first()
    if attempt is None:
        raise BusinessError("no_captured_payment", "No captured payment to refund", "لا توجد دفعة محصلة للاسترداد")
    with transaction.atomic():
        from apps.sales.models import Order
        o = Order.objects.select_for_update().get(pk=order.pk)
        open_refunds = sum((r.amount for r in o.refunds.exclude(status__in=["failed", "rejected", "succeeded"])), Decimal(0))
        if o.amount_refunded + open_refunds + amount > o.amount_paid:
            raise ConflictError("refund_exceeds_paid", "Refund exceeds the refundable amount", "مبلغ الاسترداد يتجاوز المبلغ القابل للرد")
        r = Refund.objects.create(company=o.company, number=next_number(o.company, "REFUND"), order=o, attempt=attempt,
                                  amount=amount, kind=kind, credit_note=credit_note, reason=reason[:300],
                                  idempotency_key=f"refund:{uuid.uuid4().hex}",
                                  requested_by=actor if getattr(actor, "pk", None) else None)
        audit("payments.refund.request", "Refund", r.pk, actor=actor if getattr(actor, "pk", None) else None,
              company=o.company, after={"amount": amount, "kind": kind})
    return r


def approve_refund(actor, refund):
    require(actor, "payments.refund.approve", company=refund.company)
    require_not_self(actor, refund.requested_by, "payments.refund.approve")
    with transaction.atomic():
        r = Refund.objects.select_for_update().get(pk=refund.pk)
        if r.status != "requested":
            raise BusinessError("bad_state", "Refund is not awaiting approval", "الاسترداد ليس بانتظار الاعتماد")
        r.status, r.approved_by = "approved", actor
        r.save()
        audit("payments.refund.approve", "Refund", r.pk, actor=actor, company=r.company)
    return execute_refund(r)


def execute_refund(refund):
    """Calls the provider with a stable idempotency key. Timeout → pending, retried later; never double-refunds."""
    provider = get_provider(refund.attempt.provider)
    with transaction.atomic():
        r = Refund.objects.select_for_update().get(pk=refund.pk)
        if r.status not in ("approved", "pending"):
            return r
        r.provider_attempts += 1
        try:
            res = provider.refund(r.attempt.provider_ref, r.amount, r.idempotency_key)
        except ProviderTimeout as exc:
            r.status, r.last_error = "pending", str(exc)[:300]
            r.save()
            return r
        if res["status"] == "succeeded":
            r.status, r.provider_ref, r.completed_at = "succeeded", res["refund_ref"], timezone.now()
            r.save()
            _book_refund(r)
        elif res["status"] == "pending":
            r.status = "pending"
            r.save()
        else:
            r.status, r.last_error = "failed", "provider declined refund"
            r.save()
    return r


def _book_refund(r):
    from apps.sales.models import Order
    from apps.sales.services import transition
    order = Order.objects.select_for_update().get(pk=r.order_id)
    debit_key = "customer_advances" if r.kind == "advance" else "refund_liability"
    post_event(r.company, "refund", r.pk, "succeeded", [
        Line(debit_key, debit=r.amount, partner_type="customer", partner_id=order.customer_id),
        Line(f"clearing.{r.attempt.provider}", credit=r.amount, match_key=f"{r.attempt.provider}:refund:{r.provider_ref}")],
        memo=f"Refund {r.number} for {order.number}")
    order.amount_refunded += r.amount
    order.save(update_fields=["amount_refunded"])
    target = "refunded" if order.amount_refunded >= order.amount_paid else "partially_refunded"
    transition(order, "payment_status", target, None, f"refund {r.number}")
    if order.needs_resolution and order.amount_refunded >= order.amount_paid:
        order.needs_resolution = False
        order.save(update_fields=["needs_resolution"])
    audit("payments.refund.succeeded", "Refund", r.pk, company=r.company, after={"amount": r.amount})


def retry_pending_refunds():
    return [execute_refund(r) for r in Refund.objects.filter(status="pending")]


# ---------------- settlements (PAY-03, T16) ----------------

def import_settlement(actor, company, provider, payout_reference, payout_date, csv_bytes):
    """CSV columns: kind,provider_ref,gross,fee,net. Posts Dr Bank (net) + Dr Fees / Cr Clearing (gross)."""
    require(actor, "payments.settlement.manage", company=company)
    if Settlement.objects.filter(provider=provider, payout_reference=payout_reference).exists():
        raise ConflictError("duplicate_settlement", "Settlement already imported", "تم استيراد التسوية مسبقاً")
    rows = list(csv.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
    with transaction.atomic():
        st = Settlement.objects.create(company=company, number=next_number(company, "SETTLE"), provider=provider,
                                       payout_reference=payout_reference, payout_date=payout_date,
                                       file_sha256=sha256_bytes(csv_bytes), imported_by=actor)
        lines, gross_t, fee_t, net_t, refunds_t, variance = [], Decimal(0), Decimal(0), Decimal(0), Decimal(0), False
        for i, row in enumerate(rows, start=2):
            try:
                kind, ref = row["kind"].strip(), row["provider_ref"].strip()
                gross, fee, net = q(row["gross"]), q(row.get("fee") or 0), q(row["net"])
            except (KeyError, ValueError, ArithmeticError):
                raise BusinessError("settlement_row_invalid", f"Row {i} is invalid", f"السطر {i} غير صالح")
            if gross - fee != net:
                raise BusinessError("settlement_row_unbalanced", f"Row {i}: gross - fee != net", f"السطر {i}: الإجمالي - الرسوم ≠ الصافي")
            attempt = PaymentAttempt.objects.filter(provider=provider, provider_ref=ref).first()
            matched = attempt is not None and (kind != "payment" or attempt.amount == gross)
            variance |= not matched
            SettlementLine.objects.create(settlement=st, kind=kind, provider_ref=ref, attempt=attempt, gross=gross, fee=fee,
                                          net=net, matched=matched, note="" if matched else "no matching attempt/amount")
            if kind == "payment":
                lines.append(Line(f"clearing.{provider}", credit=gross, match_key=f"{provider}:{ref}"))
                gross_t += gross
            elif kind == "refund":
                lines.append(Line(f"clearing.{provider}", debit=abs(gross), match_key=f"{provider}:refund:{ref}"))
                refunds_t += abs(gross)
            fee_t += fee
            net_t += net
        lines += [Line("bank", debit=net_t, memo=payout_reference), Line("gateway_fees", debit=fee_t)]
        st.gross, st.fees, st.refunds, st.net = gross_t, fee_t, refunds_t, net_t
        st.status = "variance" if variance else "reconciled"
        st.save()
        post_event(company, "settlement", st.pk, "payout", lines, date=payout_date, actor=actor,
                   memo=f"{provider} payout {payout_reference}")
        audit("payments.settlement.import", "Settlement", st.pk, actor=actor, company=company,
              after={"gross": gross_t, "fees": fee_t, "net": net_t, "status": st.status})
    return st
