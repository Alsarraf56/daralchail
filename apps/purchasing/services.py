"""Procure-to-pay (PUR-02/03): PO -> approval -> GRN -> bill -> 3-way match -> AP -> payment."""
import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.errors import BusinessError, ConflictError
from apps.core.money import D, q
from apps.core.services import audit, get_setting, next_number
from apps.iam.authz import can_approve_po_amount, po_approver_role, require, require_not_self
from apps.inventory import services as inv
from apps.ledger.services import Line, post_event

from .models import (POLine, PurchaseOrder, Receipt, ReceiptLine, SupplierBankAccount, VendorBill, VendorBillLine,
                     VendorPayment)


# ---------- supplier bank account (T40) ----------

def propose_bank_account(actor, supplier, bank_name, iban, account_name):
    require(actor, "purchasing.bank.propose", company=supplier.company)
    acc = SupplierBankAccount.objects.create(supplier=supplier, bank_name=bank_name, iban=iban.replace(" ", "").upper(),
                                             account_name=account_name, proposed_by=actor)
    audit("purchasing.bank.propose", "Supplier", supplier.pk, actor=actor, company=supplier.company,
          after={"iban_last4": acc.iban[-4:], "bank": bank_name})
    return acc


def approve_bank_account(actor, account):
    require(actor, "purchasing.bank.approve", company=account.supplier.company)
    require_not_self(actor, account.proposed_by, "purchasing.bank.approve")
    with transaction.atomic():
        acc = SupplierBankAccount.objects.select_for_update().get(pk=account.pk)
        if acc.status != "pending":
            raise BusinessError("bad_state", "Bank account is not pending", "الحساب البنكي ليس بانتظار الاعتماد")
        SupplierBankAccount.objects.filter(supplier=acc.supplier, status="approved").update(status="superseded")
        acc.status = "approved"
        acc.approved_by = actor
        acc.decided_at = timezone.now()
        acc.save()
        audit("purchasing.bank.approve", "Supplier", acc.supplier_id, actor=actor, company=acc.supplier.company,
              after={"iban_last4": acc.iban[-4:]})
    return acc


# ---------- purchase orders ----------

def create_po(actor, company, supplier, warehouse, lines, expected_date=None, notes=""):
    """lines: [(sku, qty_base_units, unit_cost)]"""
    require(actor, "purchasing.po.create", company=company)
    if not lines:
        raise BusinessError("po_empty", "PO needs at least one line", "أمر الشراء يحتاج سطراً واحداً على الأقل")
    with transaction.atomic():
        po = PurchaseOrder.objects.create(company=company, number=next_number(company, "PO"), supplier=supplier,
                                          warehouse=warehouse, created_by=actor, expected_date=expected_date, notes=notes,
                                          currency=supplier.currency)
        total = Decimal(0)
        for sku, qty, cost in lines:
            if int(qty) <= 0:
                raise BusinessError("bad_qty", "Quantity must be positive", "الكمية يجب أن تكون موجبة")
            ln = POLine.objects.create(po=po, sku=sku, qty=int(qty), unit_cost=D(cost))
            total += ln.amount
        po.total = q(total)
        po.save(update_fields=["total"])
        audit("purchasing.po.create", "PurchaseOrder", po.pk, actor=actor, company=company, after={"total": po.total})
    return po


def submit_po(actor, po):
    require(actor, "purchasing.po.create", company=po.company)
    if po.status != "draft":
        raise BusinessError("bad_state", "Only drafts can be submitted", "يمكن إرسال المسودات فقط للاعتماد")
    po.status = "pending_approval"
    po.save(update_fields=["status"])
    audit("purchasing.po.submit", "PurchaseOrder", po.pk, actor=actor, company=po.company)
    return po


def approve_po(actor, po):
    require(actor, "purchasing.po.approve", company=po.company)
    require_not_self(actor, po.created_by, "purchasing.po.approve")  # T38
    with transaction.atomic():
        po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
        if po.status != "pending_approval":
            raise BusinessError("bad_state", "PO is not pending approval", "أمر الشراء ليس بانتظار الاعتماد")
        if not can_approve_po_amount(actor, po.total):
            audit("purchasing.po.approve", "PurchaseOrder", po.pk, actor=actor, outcome="denied",
                  reason=f"threshold requires {po_approver_role(po.total)}")
            raise BusinessError("approval_limit", f"Amount {po.total} requires role {po_approver_role(po.total)}",
                                "المبلغ يتجاوز حد اعتمادك", status=403)
        po.status = "approved"
        po.approved_by = actor
        po.approved_at = timezone.now()
        po.save()
        audit("purchasing.po.approve", "PurchaseOrder", po.pk, actor=actor, company=po.company)
    return po


def reject_po(actor, po, reason):
    require(actor, "purchasing.po.approve", company=po.company)
    po.status = "rejected"
    po.rejection_reason = reason
    po.save()
    audit("purchasing.po.reject", "PurchaseOrder", po.pk, actor=actor, company=po.company, reason=reason)
    return po


def mark_sent(actor, po):
    require(actor, "purchasing.po.create", company=po.company)
    if po.status != "approved":
        raise BusinessError("bad_state", "PO must be approved before sending", "يجب اعتماد أمر الشراء قبل إرساله")
    po.status = "sent"
    po.save(update_fields=["status"])
    return po


# ---------- receiving (GRN) — T18 ----------

def receive(actor, po, delivery_ref, lines):
    """lines: [{po_line, qty_accepted, qty_rejected=0, lot='', expiry=None, reason=''}]

    Idempotent on (po, delivery_ref): a re-sent GRN returns the existing receipt.
    Accounting: Dr Inventory / Cr GRNI at PO cost (perpetual inventory).
    """
    require(actor, "inventory.receipt.create", company=po.company, warehouse=po.warehouse)
    existing = Receipt.objects.filter(po=po, supplier_delivery_ref=delivery_ref).first()
    if existing:
        return existing
    try:
        with transaction.atomic():
            p = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
            if p.status not in ("approved", "sent", "partially_received"):
                raise BusinessError("bad_state", "PO is not open for receiving", "أمر الشراء غير مفتوح للاستلام")
            grn = Receipt.objects.create(company=p.company, number=next_number(p.company, "GRN"), po=p, warehouse=p.warehouse,
                                         supplier_delivery_ref=delivery_ref, received_by=actor)
            location = inv.default_location(p.warehouse, "sellable")
            value = Decimal(0)
            for item in lines:
                pl = POLine.objects.select_for_update().get(pk=item["po_line"].pk, po=p)
                acc, rej = int(item["qty_accepted"]), int(item.get("qty_rejected", 0))
                if acc < 0 or rej < 0 or acc + rej == 0:
                    raise BusinessError("bad_qty", "Invalid received quantity", "كمية استلام غير صحيحة")
                if pl.qty_received + acc > pl.qty:
                    raise BusinessError("over_receipt", f"Receiving more than ordered for {pl.sku.code}",
                                        f"الكمية المستلمة تتجاوز المطلوبة للصنف {pl.sku.code}")
                lot = inv.get_or_create_lot(p.company, pl.sku, item.get("lot", ""), item.get("expiry"), supplier=p.supplier) \
                    if (item.get("lot") or pl.sku.track_lot or pl.sku.track_expiry) else None
                rl = ReceiptLine.objects.create(receipt=grn, po_line=pl, qty_accepted=acc, qty_rejected=rej,
                                                reject_reason=item.get("reason", ""), lot=lot, unit_cost=pl.unit_cost)
                if acc:
                    mv = inv._move(p.company, pl.sku, location, acc, "receipt", "grn", grn.pk, lot=lot, unit_cost=pl.unit_cost,
                                   actor=actor, idem_key=f"grn:{grn.pk}:{rl.pk}")
                    value += mv.value
                pl.qty_received += acc
                pl.qty_rejected += rej
                pl.save(update_fields=["qty_received", "qty_rejected"])
            grn.value = value
            grn.save(update_fields=["value"])
            all_lines = list(p.lines.all())
            p.status = "received" if all(l.qty_received >= l.qty for l in all_lines) else "partially_received"
            p.save(update_fields=["status"])
            if value:
                post_event(p.company, "grn", grn.pk, "receipt", [
                    Line("inventory", debit=value, warehouse_code=p.warehouse.code),
                    Line("grni", credit=value, partner_type="supplier", partner_id=p.supplier_id, match_key=f"po:{p.pk}")],
                    actor=actor, memo=f"GRN {grn.number} for {p.number}")
            audit("purchasing.grn.create", "Receipt", grn.pk, actor=actor, company=p.company, after={"value": value})
    except IntegrityError:
        return Receipt.objects.get(po=po, supplier_delivery_ref=delivery_ref)
    return grn


# ---------- vendor bill & three-way match — T17 ----------

def create_bill(actor, po, supplier_invoice_ref, lines, bill_date=None, tax=Decimal(0)):
    """lines: [(po_line, qty, unit_cost)]"""
    require(actor, "purchasing.bill.create", company=po.company)
    if VendorBill.objects.filter(supplier=po.supplier, supplier_invoice_ref=supplier_invoice_ref).exists():
        raise ConflictError("duplicate_bill", "This supplier invoice was already entered", "فاتورة المورد مسجلة مسبقاً")
    bill_date = bill_date or timezone.localdate()
    with transaction.atomic():
        bill = VendorBill.objects.create(company=po.company, number=next_number(po.company, "BILL"), supplier=po.supplier,
                                         supplier_invoice_ref=supplier_invoice_ref, po=po, bill_date=bill_date,
                                         due_date=bill_date + datetime.timedelta(days=po.supplier.payment_terms_days),
                                         created_by=actor, tax=q(tax))
        subtotal = Decimal(0)
        for pl, qty, cost in lines:
            VendorBillLine.objects.create(bill=bill, po_line=pl, qty=int(qty), unit_cost=D(cost))
            subtotal += q(D(cost) * int(qty))
        bill.subtotal = q(subtotal)
        bill.total = bill.subtotal + bill.tax
        bill.save()
        match(bill)
        audit("purchasing.bill.create", "VendorBill", bill.pk, actor=actor, company=po.company, after={"total": bill.total})
    return bill


def match(bill):
    """Three-way match per line: billed qty <= received qty and price == PO price, within tolerance."""
    qty_tol = D(get_setting("purchasing.match_tolerance_qty_pct", bill.company)) / 100
    price_tol = D(get_setting("purchasing.match_tolerance_price_pct", bill.company)) / 100
    issues = []
    for bl in bill.lines.select_related("po_line__sku"):
        pl = bl.po_line
        already = VendorBillLine.objects.filter(po_line=pl, bill__status__in=["posted", "partially_paid", "paid"]) \
            .exclude(bill=bill).aggregate(s=Sum("qty"))["s"] or 0
        billable = pl.qty_received - already
        if bl.qty > billable * (1 + qty_tol):
            issues.append({"sku": pl.sku.code, "type": "qty", "billed": bl.qty, "received_unbilled": billable,
                           "ordered": pl.qty, "difference": bl.qty - billable})
        if abs(D(bl.unit_cost) - D(pl.unit_cost)) > D(pl.unit_cost) * price_tol:
            issues.append({"sku": pl.sku.code, "type": "price", "billed": str(bl.unit_cost), "po": str(pl.unit_cost),
                           "difference": str(D(bl.unit_cost) - D(pl.unit_cost))})
    bill.match_result = {"issues": issues, "checked_at": timezone.now().isoformat()}
    bill.status = "variance" if issues else "matched"
    bill.save(update_fields=["match_result", "status"])
    return issues


def approve_variance(actor, bill, reason):
    require(actor, "purchasing.bill.variance_approve", company=bill.company)
    require_not_self(actor, bill.created_by, "purchasing.bill.variance_approve")
    if bill.status != "variance" or not reason:
        raise BusinessError("bad_state", "Bill has no variance to approve or reason missing", "لا يوجد فرق للاعتماد أو السبب مفقود")
    bill.variance_approved_by = actor
    bill.variance_reason = reason
    bill.status = "matched"
    bill.save()
    audit("purchasing.bill.variance_approve", "VendorBill", bill.pk, actor=actor, company=bill.company, reason=reason,
          after=bill.match_result)
    return bill


def post_bill(actor, bill):
    """Dr GRNI (received cost) + price variance + input tax / Cr AP."""
    require(actor, "purchasing.bill.post", company=bill.company)
    with transaction.atomic():
        b = VendorBill.objects.select_for_update().get(pk=bill.pk)
        if b.status == "posted":
            return b
        if b.status != "matched":
            raise BusinessError("bill_not_matched", "Bill does not match PO/receipt; variance must be approved first",
                                "الفاتورة لا تطابق أمر الشراء/الاستلام؛ يجب اعتماد الفرق أولاً", status=409)
        grni_value, variance = Decimal(0), Decimal(0)
        for bl in b.lines.select_related("po_line"):
            at_po = q(D(bl.po_line.unit_cost) * bl.qty)
            grni_value += at_po
            variance += q(D(bl.unit_cost) * bl.qty) - at_po
            POLine.objects.filter(pk=bl.po_line_id).update(qty_billed=bl.po_line.qty_billed + bl.qty)
        lines = [Line("grni", debit=grni_value, partner_type="supplier", partner_id=b.supplier_id, match_key=f"po:{b.po_id}"),
                 Line("price_variance", debit=variance),
                 Line("input_tax", debit=b.tax),
                 Line("ap", credit=b.total, partner_type="supplier", partner_id=b.supplier_id, match_key=f"bill:{b.pk}")]
        post_event(b.company, "bill", b.pk, "post", lines, actor=actor, date=b.bill_date, memo=f"Vendor bill {b.number}")
        b.status = "posted"
        b.posted_by = actor
        b.save()
        audit("purchasing.bill.post", "VendorBill", b.pk, actor=actor, company=b.company)
    return b


# ---------- vendor payments ----------

def propose_payment(actor, bill, amount):
    require(actor, "purchasing.payment.propose", company=bill.company)
    acc = bill.supplier.approved_bank_account()
    if acc is None:
        raise BusinessError("no_approved_bank", "Supplier has no approved bank account", "لا يوجد حساب بنكي معتمد للمورد")
    if bill.status not in ("posted", "partially_paid"):
        raise BusinessError("bad_state", "Bill must be posted before payment", "يجب ترحيل الفاتورة قبل السداد")
    p = VendorPayment.objects.create(company=bill.company, number=next_number(bill.company, "VPAY"), bill=bill,
                                     amount=q(amount), bank_account=acc, proposed_by=actor)
    audit("purchasing.payment.propose", "VendorPayment", p.pk, actor=actor, company=bill.company, after={"amount": p.amount})
    return p


def approve_payment(actor, payment):
    require(actor, "purchasing.payment.approve", company=payment.company)
    require_not_self(actor, payment.proposed_by, "purchasing.payment.approve")
    with transaction.atomic():
        p = VendorPayment.objects.select_for_update().get(pk=payment.pk)
        bill = VendorBill.objects.select_for_update().get(pk=p.bill_id)
        if p.status != "proposed":
            raise BusinessError("bad_state", "Payment is not awaiting approval", "الدفعة ليست بانتظار الاعتماد")
        if p.bank_account.status != "approved":  # account changed after proposal -> stop (T40)
            raise BusinessError("bank_account_not_approved", "Payee bank account is not (or no longer) approved",
                                "الحساب البنكي للمستفيد غير معتمد", status=409)
        committed = bill.payments.filter(status__in=["approved", "paid"]).aggregate(s=Sum("amount"))["s"] or Decimal(0)
        if committed + p.amount > bill.total:
            raise ConflictError("overpayment", "Payment would exceed the bill amount (double payment)",
                                "الدفعة تتجاوز قيمة الفاتورة (دفع مزدوج)")
        p.status = "approved"
        p.approved_by = actor
        p.save()
        audit("purchasing.payment.approve", "VendorPayment", p.pk, actor=actor, company=p.company)
    return p


def confirm_payment(actor, payment, bank_reference):
    """Record that the bank transfer was executed (no money is moved by this system)."""
    require(actor, "purchasing.payment.approve", company=payment.company)
    with transaction.atomic():
        p = VendorPayment.objects.select_for_update().get(pk=payment.pk)
        if p.status == "paid":
            return p
        if p.status != "approved":
            raise BusinessError("bad_state", "Payment must be approved", "يجب اعتماد الدفعة")
        bill = VendorBill.objects.select_for_update().get(pk=p.bill_id)
        bill.amount_paid += p.amount
        bill.status = "paid" if bill.amount_paid >= bill.total else "partially_paid"
        bill.save()
        p.status = "paid"
        p.paid_reference = bank_reference
        p.save()
        post_event(p.company, "vendor_payment", p.pk, "paid", [
            Line("ap", debit=p.amount, partner_type="supplier", partner_id=bill.supplier_id, match_key=f"bill:{bill.pk}"),
            Line("bank", credit=p.amount, memo=bank_reference)], actor=actor, memo=f"Payment {p.number} for {bill.number}")
        audit("purchasing.payment.paid", "VendorPayment", p.pk, actor=actor, company=p.company)
    return p
