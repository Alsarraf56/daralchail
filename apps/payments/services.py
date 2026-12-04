"""Payment orchestration (PAY-01..03). Never trusts the browser or the webhook body: every status
change is verified server-to-server with the provider (get_status) and compared with the order."""
import csv
import io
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
from .providers import PROVIDERS, ProviderError, ProviderTimeout, get_provider


# ---------------- which methods the shop offers (owner switches them on in the control panel) ----------------

def method_rows(company):
    """Every method with its state, for the admin screen. Never includes key values."""
    enabled = enabled_methods(company, only_usable=False)
    rows = []
    for code in ("myfatoorah", "tap", "upayments", "hesabe", "cod", "sandbox"):
        cls = PROVIDERS[code]
        if code == "sandbox" and not cls.configured():
            continue
        rows.append({"code": code, "name_ar": cls.name_ar, "name_en": cls.name_en, "online": cls.online,
                     "configured": cls.configured(), "missing": list(cls.missing_env()), "env_vars": list(cls.env_vars),
                     "test_mode": cls.test_mode() if cls.env_vars and cls.configured() else None, "enabled": code in enabled,
                     "refund_mode": cls.refund_mode, "dashboard_url": cls.dashboard_url})
    return rows


def enabled_methods(company, only_usable=True):
    """Methods the owner switched on, in display order; with only_usable, those that can work right now."""
    from apps.core.services import get_setting
    chosen = list(get_setting("payments.methods", company) or [])
    if get_setting("payments.cod_enabled", company) and "cod" not in chosen:
        chosen.append("cod")
    if not chosen and PROVIDERS["sandbox"].configured():
        chosen = ["sandbox"]  # nothing chosen yet outside production: keep the simulator so the shop is testable
    out = [c for c in chosen if c in PROVIDERS]
    if only_usable:
        out = [c for c in out if PROVIDERS[c].configured()]
    return out


def set_methods(actor, company, codes):
    from apps.core.services import set_setting
    require(actor, "settings.manage", company=company)
    codes = [c for c in codes if c in PROVIDERS]
    not_ready = [c for c in codes if not PROVIDERS[c].configured()]
    if not_ready:
        raise BusinessError("payment_method_not_configured", "Add the provider keys in Render first: " + ", ".join(not_ready),
                            "أضف مفاتيح الشركة في Render أولاً: " + "، ".join(not_ready))
    set_setting("payments.methods", codes, actor, company=company, reason="payment methods changed")
    set_setting("payments.cod_enabled", "cod" in codes, actor, company=company, reason="payment methods changed")
    audit("payments.methods.update", "Setting", "payments.methods", actor=actor, company=company, after={"methods": codes})
    return codes


def start_payment(order, provider_code=None, idempotency_key=None, return_url="", ctx=None):
    """ctx: absolute return_url / webhook_url, lang. provider_code None = the first enabled method."""
    if order.status == "cancelled":
        raise ConflictError("order_cancelled", "Order is cancelled", "الطلب ملغي")
    if order.payment_status in ("captured", "partially_refunded", "refunded"):
        raise ConflictError("already_paid", "Order is already paid", "الطلب مدفوع مسبقاً")
    idempotency_key = idempotency_key or f"{order.public_id}:{uuid.uuid4().hex}"
    existing = PaymentAttempt.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing
    methods = enabled_methods(order.company)
    provider_code = provider_code or (methods[0] if methods else None)
    if provider_code not in methods:
        raise BusinessError("payment_method_unavailable", "This payment method is not available",
                            "طريقة الدفع هذه غير متاحة حالياً")
    provider = get_provider(provider_code)
    amount = order.total - order.amount_paid
    ctx = dict(ctx or {})
    ctx.setdefault("return_url", return_url)
    base = (ctx.pop("base_url", "") or "").rstrip("/")
    ctx.setdefault("webhook_url", f"{base}/api/v1/webhooks/payments/{provider_code}" if base else "")
    ctx.setdefault("lang", "ar")
    ctx["order_number"] = order.number
    ctx["customer"] = {"name": order.contact_name, "phone": order.contact_phone, "email": order.contact_email}
    attempt = PaymentAttempt.objects.create(company=order.company, order=order, provider=provider_code,
                                            idempotency_key=idempotency_key, amount=amount, currency=order.currency_id,
                                            method="cod" if provider_code == "cod" else "")
    try:  # the gateway call happens outside any DB transaction (no row locks held during network I/O)
        ref, url = provider.create_payment(attempt, ctx)
    except (ProviderError, ProviderTimeout) as exc:
        attempt.status, attempt.last_error = "failed", str(exc)[:300]
        attempt.save(update_fields=["status", "last_error"])
        audit("payments.attempt.error", "PaymentAttempt", attempt.pk, company=order.company, outcome="error",
              reason=f"{provider_code}: {type(exc).__name__}")
        raise BusinessError("payment_provider_error", "The payment page could not be opened. Please try again.",
                            "تعذر فتح صفحة الدفع، حاول مرة أخرى") from None
    with transaction.atomic():
        attempt.provider_ref, attempt.redirect_url, attempt.status = ref, url, "pending"
        attempt.save()
        from apps.sales.models import Order
        from apps.sales.services import confirm_cash_on_delivery, transition
        o = Order.objects.select_for_update().get(pk=order.pk)
        if o.payment_status in ("unpaid", "failed"):
            transition(o, "payment_status", "pending", None, f"attempt {attempt.public_id}")
        if provider_code == "cod":
            confirm_cash_on_delivery(o)
        audit("payments.attempt.create", "PaymentAttempt", attempt.pk, company=order.company,
              after={"order": order.number, "amount": amount, "provider": provider_code})
    return attempt


def record_return(attempt, params):
    """Customer came back from the hosted page. Keep any gateway token it carries (a hint), then verify."""
    if attempt.status in ("pending", "created"):
        try:
            token = get_provider(attempt.provider).token_from_return(params)
        except Exception:  # a malformed return value is never fatal
            token = ""
        if token and str(token)[:100] != attempt.gateway_token:
            attempt.gateway_token = str(token)[:100]
            attempt.save(update_fields=["gateway_token"])
    if attempt.provider != "cod":
        try:
            verify_attempt(attempt)
        except (ProviderError, ProviderTimeout):
            pass  # the webhook / reconcile job will settle it
    return attempt


def record_cod_collection(actor, order, note=""):
    """Cash collected by the driver for a delivered cash-on-delivery order: Dr COD clearing, Cr receivable."""
    from apps.iam.authz import has_perm
    from apps.sales.models import Order
    from apps.sales.services import transition
    if not (has_perm(actor, "sales.order.deliver", company=order.company) or
            has_perm(actor, "payments.settlement.manage", company=order.company)):
        require(actor, "sales.order.deliver", company=order.company)
    with transaction.atomic():
        o = Order.objects.select_for_update().get(pk=order.pk)
        a = o.payment_attempts.select_for_update().filter(provider="cod", status="pending").order_by("-created_at").first()
        if a is None:
            raise BusinessError("no_cod_attempt", "This order is not awaiting cash", "هذا الطلب ليس بانتظار تحصيل نقدي")
        invoiced = sum((i.total for i in o.invoices.filter(status="posted")), Decimal(0))
        if invoiced <= 0:
            raise BusinessError("not_delivered", "Record the cash after the order is delivered",
                                "سجّل المبلغ بعد تسليم الطلب")
        amount = invoiced - o.amount_paid
        if amount <= 0:
            raise BusinessError("nothing_due", "Nothing is due on this order", "لا يوجد مبلغ مستحق على هذا الطلب")
        post_event(o.company, "payment_attempt", a.pk, "cod_collected", [
            Line("clearing.cod", debit=amount, match_key=f"cod:{a.provider_ref}", partner_type="gateway", partner_id="cod"),
            Line("ar", credit=amount, partner_type="customer", partner_id=o.customer_id)],
            actor=actor, memo=f"Cash on delivery collected for {o.number}")
        a.status, a.captured_at, a.verified_amount, a.verified_currency = "captured", timezone.now(), amount, a.currency
        a.amount = amount
        a.save()
        o.amount_paid += amount
        o.advance_applied += amount  # applied straight to the invoice, not held as an advance
        o.save(update_fields=["amount_paid", "advance_applied"])
        transition(o, "payment_status", "captured", actor, f"cash collected {note}".strip())
        audit("payments.cod.collected", "Order", o.pk, actor=actor, company=o.company, after={"amount": amount})
    return o


def verify_attempt(attempt):
    """Server-to-server verification and application. Safe to call any number of times."""
    from apps.sales import services as sales
    if attempt.provider == "cod":
        return attempt  # cash is recorded by staff (record_cod_collection), never polled
    provider = get_provider(attempt.provider)
    remote = provider.get_status(attempt)
    with transaction.atomic():
        a = PaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
        a.last_checked_at = timezone.now()
        if a.status in ("captured", "mismatch"):
            a.save(update_fields=["last_checked_at"])
            return a
        if remote["status"] == "captured":
            if remote["amount"] is None or D(remote["amount"]) != a.amount or remote["currency"] != a.currency:  # T07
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


def handle_webhook(provider_code, raw_body: bytes, headers, url=""):
    """Returns (http_status, body). Unique event id gives exactly-once processing (T05, T08).
    The body only tells us WHICH attempt to check; its status always comes from the provider's API."""
    if provider_code not in PROVIDERS or provider_code == "cod":
        return 404, {"code": "unknown_provider"}
    provider = get_provider(provider_code)
    try:
        info = provider.parse_webhook(raw_body)
    except Exception:
        info = None
    if not info:
        audit("payments.webhook.malformed", "GatewayEvent", "", outcome="denied", reason=provider_code)
        return 400, {"code": "malformed"}
    if info.get("ignore"):
        return 200, {"code": "ignored"}
    event_id = str(info.get("event_id", ""))[:120]
    ref, etype = str(info.get("ref") or "")[:100], str(info.get("type", ""))[:60]
    sanitized = {"type": etype, "reference": ref or str(info.get("attempt_key", ""))[:100],
                 "amount": str(info.get("amount", ""))[:30], "currency": str(info.get("currency", ""))[:3]}
    if not event_id or not provider.verify_webhook(raw_body, headers, url):
        audit("payments.webhook.bad_signature", "GatewayEvent", event_id, outcome="denied", reason=provider_code,
              after={"reference": sanitized["reference"], "type": etype})
        return 400, {"code": "invalid_signature"}
    if ref:
        attempt = PaymentAttempt.objects.filter(provider=provider_code, provider_ref=ref).first()
    else:
        attempt = None
        key = str(info.get("attempt_key", ""))
        if len(key) == 32:
            try:
                attempt = PaymentAttempt.objects.filter(provider=provider_code, public_id=uuid.UUID(hex=key)).first()
            except ValueError:
                attempt = None
    try:
        with transaction.atomic():
            ev = GatewayEvent.objects.create(provider=provider_code, event_id=event_id, event_type=etype,
                                             provider_ref=(attempt.provider_ref if attempt else ref) or "",
                                             payload=sanitized, signature_valid=True)
    except IntegrityError:
        return 200, {"code": "duplicate_ignored"}
    if attempt is None:
        ev.status, ev.error = "ignored", "unknown reference"
        ev.save()
        return 200, {"code": "unknown_reference"}
    token = str(info.get("token") or "")[:100]
    if token and token != attempt.gateway_token and attempt.status in ("pending", "created"):
        # Latest notified token wins while unpaid (a forged one cannot block the genuine one); it is only a hint:
        # verify_attempt asks the provider, which must report this token as belonging to THIS attempt.
        attempt.gateway_token = token
        attempt.save(update_fields=["gateway_token"])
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
    for a in order.payment_attempts.filter(status__in=["pending", "created"]).exclude(provider="cod"):
        try:
            verify_attempt(a)
        except (ProviderError, ProviderTimeout):
            pass  # provider unreachable: stays pending, retried by the reconcile job


def reconcile_pending(older_than_minutes=2):
    """Job: poll the provider for attempts stuck in pending (customer closed the browser, T06)."""
    cutoff = timezone.now() - timezone.timedelta(minutes=older_than_minutes)
    n = 0
    recent = timezone.now() - timezone.timedelta(days=3)
    for a in PaymentAttempt.objects.filter(status="pending", created_at__lt=cutoff, created_at__gt=recent).exclude(provider="cod"):
        try:
            verify_attempt(a)
        except (ProviderError, ProviderTimeout):
            continue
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
    """Calls the provider. Timeout → pending. Providers without an idempotency key are called at most once:
    an unknown outcome waits for a person to check the provider dashboard (never a second refund)."""
    provider = get_provider(refund.attempt.provider)
    with transaction.atomic():
        r = Refund.objects.select_for_update().get(pk=refund.pk)
        if r.status not in ("approved", "pending"):
            return r
        if provider.refund_mode == "manual":
            if r.status != "pending":
                r.status = "pending"
                r.last_error = "manual: refund the customer from the provider dashboard / in cash, then confirm it here"
                r.save()
            return r
        if r.status == "pending" and provider.refund_mode == "api_once" and r.provider_attempts > 0:
            return r  # outcome unknown after a call: a person confirms it (confirm_manual_refund)
        r.provider_attempts += 1
        r.status = "pending"  # from here a crash or timeout leaves it visibly pending, never silently re-sent
        r.save(update_fields=["provider_attempts", "status"])
    try:  # network call outside the row lock
        res = provider.refund(r.attempt, r.amount, r.idempotency_key, r.reason)
    except ProviderTimeout as exc:
        Refund.objects.filter(pk=r.pk).update(status="pending", last_error=str(exc)[:300])
        r.refresh_from_db()
        return r
    except ProviderError as exc:
        Refund.objects.filter(pk=r.pk).update(status="failed", last_error=str(exc)[:300])
        r.refresh_from_db()
        return r
    with transaction.atomic():
        r = Refund.objects.select_for_update().get(pk=r.pk)
        if r.status == "succeeded":
            return r
        if res["status"] == "succeeded":
            r.status, r.provider_ref, r.completed_at = "succeeded", res["refund_ref"], timezone.now()
            r.save()
            _book_refund(r)
        elif res["status"] == "pending":
            r.status, r.provider_ref = "pending", res.get("refund_ref", "") or r.provider_ref
            r.save()
        else:
            r.status, r.last_error = "failed", "provider declined refund"
            r.save()
    return r


def confirm_manual_refund(actor, refund, reference=""):
    """A person confirms the money went back (provider dashboard or cash). Books it exactly once."""
    require(actor, "payments.refund.approve", company=refund.company)
    with transaction.atomic():
        r = Refund.objects.select_for_update().get(pk=refund.pk)
        if r.status != "pending":
            raise BusinessError("bad_state", "Refund is not awaiting confirmation", "الاسترداد ليس بانتظار التأكيد")
        r.status, r.completed_at = "succeeded", timezone.now()
        r.provider_ref = (reference or r.provider_ref or f"MANUAL-{r.number}")[:100]
        r.save()
        _book_refund(r)
        audit("payments.refund.manual_confirm", "Refund", r.pk, actor=actor, company=r.company, after={"reference": r.provider_ref})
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
