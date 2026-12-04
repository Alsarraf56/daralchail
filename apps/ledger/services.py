"""Posting service — the ONLY way to write the ledger (ACC-01/02).

post_event() is idempotent on (company, source_type, source_id, event_type, version). This function is
also the ERP adapter seam described in ARCHITECTURE.md §2.
"""
import calendar
import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.errors import BusinessError
from apps.core.money import D, q
from apps.core.services import audit, next_number
from apps.iam.authz import require, require_not_self

from .models import AccountMapping, FiscalPeriod, JournalEntry, JournalLine


def kuwait_today():
    return timezone.localdate()


def account_for(company, key):
    try:
        return AccountMapping.objects.select_related("account").get(company=company, key=key).account
    except AccountMapping.DoesNotExist:
        raise BusinessError("account_mapping_missing", f"No account mapped for '{key}'",
                            f"لا يوجد حساب مربوط بالمفتاح {key}")


def get_period(company, date, lock=False):
    qs = FiscalPeriod.objects
    if lock:
        qs = qs.select_for_update()
    period = qs.filter(company=company, year=date.year, month=date.month).first()
    if period is None:
        last = calendar.monthrange(date.year, date.month)[1]
        try:
            with transaction.atomic():
                period = FiscalPeriod.objects.create(company=company, year=date.year, month=date.month,
                                                     start=datetime.date(date.year, date.month, 1),
                                                     end=datetime.date(date.year, date.month, last))
        except IntegrityError:
            period = FiscalPeriod.objects.get(company=company, year=date.year, month=date.month)
    return period


def _assert_open(period):
    if period.state == "closed":
        if period.reopen_until and period.reopen_until > timezone.now():
            return
        raise BusinessError("period_closed", f"Fiscal period {period} is closed",
                            f"الفترة المالية {period} مقفلة", status=409)


class Line:
    __slots__ = ("key", "debit", "credit", "partner_type", "partner_id", "memo", "match_key", "warehouse_code", "channel", "account")

    def __init__(self, key=None, debit=0, credit=0, partner_type="", partner_id="", memo="", match_key="",
                 warehouse_code="", channel="", account=None):
        self.key, self.account = key, account
        self.debit, self.credit = q(D(debit)), q(D(credit))
        self.partner_type, self.partner_id, self.memo = partner_type, str(partner_id or ""), memo
        self.match_key, self.warehouse_code, self.channel = match_key, warehouse_code, channel


def _validate(lines):
    lines = [ln for ln in lines if ln.debit or ln.credit]
    for ln in lines:  # normalise negative amounts onto the opposite side
        if ln.debit < 0:
            ln.credit, ln.debit = ln.credit - ln.debit, Decimal(0)
        if ln.credit < 0:
            ln.debit, ln.credit = ln.debit - ln.credit, Decimal(0)
        if ln.debit and ln.credit:
            net = ln.debit - ln.credit
            ln.debit, ln.credit = (net, Decimal(0)) if net > 0 else (Decimal(0), -net)
    lines = [ln for ln in lines if ln.debit or ln.credit]
    if len(lines) < 2:
        raise BusinessError("je_too_few_lines", "A journal entry needs at least two lines", "القيد يحتاج سطرين على الأقل")
    dr = sum((ln.debit for ln in lines), Decimal(0))
    cr = sum((ln.credit for ln in lines), Decimal(0))
    if dr != cr:
        raise BusinessError("je_unbalanced", f"Entry is not balanced: debit {dr} != credit {cr}",
                            f"القيد غير متوازن: مدين {dr} ≠ دائن {cr}")
    return lines


def post_event(company, source_type, source_id, event_type, lines, date=None, memo="", actor=None, version=1,
               reversal_of=None):
    """Create and post a system journal. Returns the existing entry if this source event was already posted."""
    existing = JournalEntry.objects.filter(company=company, source_type=source_type, source_id=str(source_id),
                                           event_type=event_type, version=version).first()
    if existing:
        return existing
    lines = _validate(lines)
    date = date or kuwait_today()
    try:
        with transaction.atomic():
            period = get_period(company, date, lock=True)
            _assert_open(period)
            entry = JournalEntry.objects.create(company=company, date=date, period=period, state="draft",
                                                source_type=source_type, source_id=str(source_id),
                                                event_type=event_type, version=version, memo=memo[:300],
                                                created_by=actor, currency=company.currency_id,
                                                reversal_of=reversal_of)
            _write_lines(company, entry, lines)
            entry.number = next_number(company, "JE")
            entry.state = "posted"  # DB trigger re-checks balance on this transition
            entry.posted_at = timezone.now()
            entry.posted_by = actor
            entry.approved_by = actor
            entry.save()
    except IntegrityError:
        # concurrent duplicate of the same source event: return the winner (idempotency)
        return JournalEntry.objects.get(company=company, source_type=source_type, source_id=str(source_id),
                                        event_type=event_type, version=version)
    return entry


def _write_lines(company, entry, lines):
    for ln in lines:
        account = ln.account or account_for(company, ln.key)
        if account.is_group:
            raise BusinessError("group_account", f"Cannot post to group account {account.code}", "لا يمكن الترحيل على حساب تجميعي")
        JournalLine.objects.create(entry=entry, account=account, debit=ln.debit, credit=ln.credit,
                                   partner_type=ln.partner_type, partner_id=ln.partner_id, memo=ln.memo[:300],
                                   match_key=ln.match_key, warehouse_code=ln.warehouse_code, channel=ln.channel)


# ---- Manual journals: draft -> approved (checker) -> posted ----

def create_manual(actor, company, date, memo, lines):
    require(actor, "ledger.journal.create", company=company)
    lines = _validate(lines)
    with transaction.atomic():
        period = get_period(company, date)
        entry = JournalEntry.objects.create(company=company, date=date, period=period, state="draft", source_type="manual",
                                            source_id="", event_type="manual", memo=memo, created_by=actor,
                                            currency=company.currency_id)
        entry.source_id = str(entry.pk)
        entry.save(update_fields=["source_id"])
        _write_lines(company, entry, lines)
        audit("ledger.journal.create", "JournalEntry", entry.pk, actor=actor, company=company)
    return entry


def approve_manual(actor, entry):
    require(actor, "ledger.journal.approve", company=entry.company)
    require_not_self(actor, entry.created_by, "ledger.journal.approve")
    if entry.state != "draft":
        raise BusinessError("bad_state", "Only drafts can be approved", "يمكن اعتماد المسودات فقط")
    entry.state = "approved"
    entry.approved_by = actor
    entry.save(update_fields=["state", "approved_by"])
    audit("ledger.journal.approve", "JournalEntry", entry.pk, actor=actor, company=entry.company)
    return entry


def post_manual(actor, entry):
    require(actor, "ledger.journal.post", company=entry.company)
    require_not_self(actor, entry.created_by, "ledger.journal.post")
    with transaction.atomic():
        entry = JournalEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.state != "approved":
            raise BusinessError("bad_state", "Only approved entries can be posted", "يمكن ترحيل القيود المعتمدة فقط")
        _assert_open(get_period(entry.company, entry.date, lock=True))
        lines = list(entry.lines.all())
        dr = sum((ln.debit for ln in lines), Decimal(0))
        cr = sum((ln.credit for ln in lines), Decimal(0))
        if dr != cr or len(lines) < 2:
            raise BusinessError("je_unbalanced", "Entry is not balanced", "القيد غير متوازن")
        entry.number = next_number(entry.company, "JE")
        entry.state = "posted"
        entry.posted_by = actor
        entry.posted_at = timezone.now()
        entry.save()
        audit("ledger.journal.post", "JournalEntry", entry.pk, actor=actor, company=entry.company)
    return entry


def reverse(actor, entry, reason, date=None, system=False):
    """Reversal is a separate, opposite posted entry (ACC-01). The original is marked 'reversed'."""
    if not system:
        require(actor, "ledger.journal.reverse", company=entry.company)
    if not reason:
        raise BusinessError("reason_required", "A reason is required", "السبب مطلوب")
    with transaction.atomic():
        entry = JournalEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.state != "posted":
            raise BusinessError("bad_state", "Only posted entries can be reversed", "يمكن عكس القيود المرحلة فقط")
        lines = [Line(account=ln.account, debit=ln.credit, credit=ln.debit, partner_type=ln.partner_type,
                      partner_id=ln.partner_id, memo=f"Reversal: {ln.memo}"[:300], match_key=ln.match_key,
                      warehouse_code=ln.warehouse_code, channel=ln.channel) for ln in entry.lines.all()]
        rev = post_event(entry.company, entry.source_type, entry.source_id, entry.event_type + ".reversal", lines,
                         date=date or kuwait_today(), memo=f"Reversal of {entry.number}: {reason}", actor=actor,
                         version=entry.version, reversal_of=entry)
        entry.state = "reversed"
        entry.save(update_fields=["state"])
        audit("ledger.journal.reverse", "JournalEntry", entry.pk, actor=actor, company=entry.company, reason=reason)
    return rev


def close_period(actor, period):
    require(actor, "ledger.period.close", company=period.company)
    period.state = "closed"
    period.closed_by = actor
    period.closed_at = timezone.now()
    period.reopen_until = None
    period.save()
    audit("ledger.period.close", "FiscalPeriod", period.pk, actor=actor, company=period.company)
    return period


def reopen_period(actor, period, reason, hours=24):
    """Exceptional, time-boxed reopen with reason; requires a distinct approver from whoever closed it."""
    require(actor, "ledger.period.reopen", company=period.company)
    require_not_self(actor, period.closed_by, "ledger.period.reopen")
    if not reason:
        raise BusinessError("reason_required", "A reason is required", "السبب مطلوب")
    period.reopen_until = timezone.now() + datetime.timedelta(hours=hours)
    period.reopen_reason = reason
    period.reopened_by = actor
    period.save()
    audit("ledger.period.reopen", "FiscalPeriod", period.pk, actor=actor, company=period.company, reason=reason)
    return period


def balance(company, account_key=None, account=None, upto=None, match_key=None):
    from django.db.models import Sum
    account = account or account_for(company, account_key)
    qs = JournalLine.objects.filter(entry__company=company, entry__state__in=["posted", "reversed"], account=account)
    if upto:
        qs = qs.filter(entry__date__lte=upto)
    if match_key is not None:
        qs = qs.filter(match_key=match_key)
    agg = qs.aggregate(d=Sum("debit"), c=Sum("credit"))
    d, c = agg["d"] or Decimal(0), agg["c"] or Decimal(0)
    return (d - c) if account.debit_normal else (c - d)
