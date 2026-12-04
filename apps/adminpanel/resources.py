"""Admin list/detail definitions (ADM-03). Every resource declares the permission needed to see it; every action
calls the domain service, which re-checks permissions server-side (buttons are hidden AND blocked)."""
import datetime
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.core.errors import BusinessError
from .labels import label
from apps.core.money import D
from apps.core.models import AuditEvent
from apps.iam.authz import has_perm
from apps.inventory import services as inv
from apps.inventory.models import CycleCount, StockAdjustment, Transfer
from apps.ledger import services as ledger
from apps.ledger.models import FiscalPeriod, JournalEntry
from apps.payments import services as pay
from apps.payments.models import Refund
from apps.pricing import services as pricing
from apps.pricing.models import MarginException
from apps.purchasing import services as pur
from apps.purchasing.models import PurchaseOrder, Supplier, SupplierBankAccount, VendorBill, VendorPayment
from apps.returns import services as ret
from apps.returns.models import ReturnRequest
from apps.sales import services as sales
from apps.sales.models import Customer, Order
from apps.shipping.models import Shipment
from apps.tax import services as tax
from apps.tax.models import TaxRule


class CodeList(tuple):
    """Several status codes shown together; labelled per language by cell()."""
    def __new__(cls, *codes):
        return super().__new__(cls, codes)


# columns whose values are stored codes and are shown through labels.LABELS
CODE_COLUMNS = {"status", "state", "kind", "segment", "outcome", "match_result", "source_type", "payment_status", "fulfillment_status"}


class Action:
    def __init__(self, code, ar, en, perm, run, when=lambda o: True, fields=(), danger=False):
        self.code, self.ar, self.en, self.perm, self.run, self.when, self.fields, self.danger = code, ar, en, perm, run, when, fields, danger


class Resource:
    def __init__(self, slug, ar, en, model, perm, columns, search=(), filters=(), actions=(), order="-id", detail=None,
                 scope=lambda qs, u: qs, company_field="company"):
        self.slug, self.ar, self.en, self.model, self.perm = slug, ar, en, model, perm
        self.columns, self.search, self.filters, self.actions, self.order = columns, search, filters, actions, order
        self.detail, self.scope, self.company_field = detail, scope, company_field

    def queryset(self, user):
        qs = self.model.objects.all()
        if self.company_field:
            qs = qs.filter(**{self.company_field: user.company})
        return self.scope(qs, user).order_by(self.order)


def _txt(form, name, required=True, maxlen=300):
    v = (form.get(name) or "").strip()[:maxlen]
    if required and not v:
        raise BusinessError("validation_error", f"{name} is required", f"الحقل {name} مطلوب", field_errors={name: ["required"]})
    return v


def _date(form, name):
    v = _txt(form, name, required=False)
    try:
        return datetime.date.fromisoformat(v) if v else None
    except ValueError:
        raise BusinessError("bad_date", "Use YYYY-MM-DD", "استخدم صيغة YYYY-MM-DD")


def _decimal(form, name):
    try:
        return D(_txt(form, name))
    except (ArithmeticError, ValueError, TypeError):
        raise BusinessError("bad_number", f"{name} must be a number", f"{name} يجب أن يكون رقماً")


# ---------------- actions ----------------

def _order_cancel(u, o, f):
    sales.cancel_order(u, o, _txt(f, "reason"))


def _ship(u, s, f, action):
    if action == "pack":
        sales.pack(u, s, int(f.get("cartons") or 1))
    elif action == "dispatch":
        sales.dispatch(u, s, agent=None)
    elif action == "deliver":
        sales.deliver(u, s, _txt(f, "proof"))
    elif action == "fail":
        sales.delivery_failed(u, s, _txt(f, "reason"), bool(f.get("return_to_stock")))


def _receive_all(u, po, f):
    lines = [{"po_line": pl, "qty_accepted": pl.qty - pl.qty_received - pl.qty_rejected, "qty_rejected": 0,
              "lot": _txt(f, "lot", False, 60), "expiry": _date(f, "expiry"), "reason": ""}
             for pl in po.lines.all() if pl.qty - pl.qty_received - pl.qty_rejected > 0]
    pur.receive(u, po, _txt(f, "delivery_ref", maxlen=60), lines)


def _bill_from_po(u, po, f):
    lines = [(pl, pl.qty_received - pl.qty_billed, pl.unit_cost) for pl in po.lines.all() if pl.qty_received - pl.qty_billed > 0]
    if f.get("total_override"):
        # supplier invoice that differs from receipts: distribute on first line to surface the variance (T17)
        total = _decimal(f, "total_override")
        received = sum(q * c for _, q, c in lines)
        if lines and received:
            pl, q, c = lines[0]
            lines[0] = (pl, q, c + (total - received) / q)
    bill = pur.create_bill(u, po, _txt(f, "supplier_invoice_ref", maxlen=60), lines, bill_date=_date(f, "bill_date"))
    pur.match(bill)


def _pay_bill(u, bill, f):
    pur.propose_payment(u, bill, _decimal(f, "amount"))


def _journal(u, je, f, action):
    if action == "approve":
        ledger.approve_manual(u, je)
    elif action == "post":
        ledger.post_manual(u, je)
    elif action == "reverse":
        ledger.reverse(u, je, _txt(f, "reason"))


def _count_submit(u, c, f):
    counted = {}
    for line in c.lines.all():
        v = f.get(f"counted_{line.pk}")
        if v not in (None, ""):
            counted[line.pk] = int(v)
    inv.submit_count(u, c, counted)


def _return_inspect(u, rr, f):
    ret.inspect(u, rr, {l.pk: f.get(f"cond_{l.pk}", "sellable") for l in rr.lines.all()})


def _period(u, p, f, action):
    if action == "close":
        ledger.close_period(u, p)
    else:
        ledger.reopen_period(u, p, _txt(f, "reason"), int(f.get("hours") or 24))


def _po_status(*s):
    return lambda o: o.status in s


ORDER_STATUS = lambda o: CodeList(o.status, o.payment_status, o.fulfillment_status)  # noqa: E731

RESOURCES = [
    Resource("orders", "الطلبات", "Orders", Order, "sales.order.view",
             [("number", "الرقم", "Number"), (lambda o: o.created_at, "التاريخ", "Date"), ("contact_name", "العميل", "Customer"),
              (ORDER_STATUS, "الحالة", "Status"), ("total", "الإجمالي", "Total"), ("needs_resolution", "يحتاج معالجة", "Needs resolution")],
             search=("number", "contact_name", "contact_phone"), filters=("status", "payment_status", "fulfillment_status", "needs_resolution"),
             actions=[Action("pick", "بدء التجهيز", "Start picking", "sales.order.fulfil", lambda u, o, f: sales.start_picking(u, o),
                             lambda o: o.status == "confirmed" and o.fulfillment_status == "reserved"),
                      Action("cod_collected", "تم استلام المبلغ نقداً", "Cash received", "sales.order.deliver",
                             lambda u, o, f: pay.record_cod_collection(u, o, _txt(f, "note", required=False)),
                             lambda o: o.payment_status == "pending" and o.invoices.filter(status="posted").exists() and
                             o.payment_attempts.filter(provider="cod", status="pending").exists(),
                             fields=[("note", "ملاحظة (اختياري)", "Note (optional)")]),
                      Action("cancel", "إلغاء الطلب", "Cancel order", "sales.order.cancel", _order_cancel,
                             lambda o: o.status in ("pending", "confirmed"), fields=[("reason", "السبب", "Reason")], danger=True)],
             detail="order"),
    Resource("shipments", "الشحنات", "Shipments", Shipment, "sales.order.view",
             [("number", "الرقم", "Number"), (lambda s: s.order.number, "الطلب", "Order"), ("status", "الحالة", "Status"),
              (lambda s: s.warehouse.code, "المخزن", "Warehouse"), ("tracking_number", "التتبع", "Tracking")],
             search=("number", "order__number", "tracking_number"), filters=("status",),
             actions=[Action("pack", "تغليف", "Pack", "sales.order.fulfil", lambda u, s, f: _ship(u, s, f, "pack"), lambda s: s.status == "picking"),
                      Action("dispatch", "شحن", "Dispatch", "sales.order.fulfil", lambda u, s, f: _ship(u, s, f, "dispatch"),
                             lambda s: s.status in ("packed", "failed")),
                      Action("deliver", "تأكيد التسليم", "Confirm delivery", "sales.order.deliver", lambda u, s, f: _ship(u, s, f, "deliver"),
                             lambda s: s.status == "dispatched", fields=[("proof", "إثبات التسليم", "Proof of delivery")]),
                      Action("fail", "فشل التوصيل", "Delivery failed", "sales.order.fulfil", lambda u, s, f: _ship(u, s, f, "fail"),
                             lambda s: s.status == "dispatched", fields=[("reason", "السبب", "Reason")], danger=True)],
             detail="shipment"),
    Resource("customers", "العملاء", "Customers", Customer, "sales.customer.view",
             [("name", "الاسم", "Name"), ("phone", "الهاتف", "Phone"), ("segment", "الفئة", "Segment"), ("marketing_consent", "موافقة تسويق", "Marketing consent")],
             search=("name", "phone", "email"), filters=("segment",)),
    Resource("purchase-orders", "أوامر الشراء", "Purchase orders", PurchaseOrder, "purchasing.po.view",
             [("number", "الرقم", "Number"), (lambda p: p.supplier.name_en, "المورد", "Supplier"), ("status", "الحالة", "Status"),
              ("total", "الإجمالي", "Total"), (lambda p: p.created_by.username, "أنشأه", "Created by")],
             search=("number", "supplier__name_en", "supplier__name_ar"), filters=("status",),
             actions=[Action("submit", "إرسال للاعتماد", "Submit for approval", "purchasing.po.create", lambda u, p, f: pur.submit_po(u, p), _po_status("draft")),
                      Action("approve", "اعتماد", "Approve", "purchasing.po.approve", lambda u, p, f: pur.approve_po(u, p), _po_status("pending_approval")),
                      Action("reject", "رفض", "Reject", "purchasing.po.approve", lambda u, p, f: pur.reject_po(u, p, _txt(f, "reason")),
                             _po_status("pending_approval"), fields=[("reason", "السبب", "Reason")], danger=True),
                      Action("send", "تم الإرسال للمورد", "Mark sent", "purchasing.po.create", lambda u, p, f: pur.mark_sent(u, p), _po_status("approved")),
                      Action("receive", "استلام كامل المتبقي (GRN)", "Receive remaining (GRN)", "inventory.receipt.create", _receive_all,
                             _po_status("approved", "sent", "partially_received"),
                             fields=[("delivery_ref", "رقم إشعار التسليم", "Delivery note ref"), ("lot", "الدفعة (اختياري)", "Lot (optional)"),
                                     ("expiry", "الصلاحية YYYY-MM-DD", "Expiry YYYY-MM-DD")]),
                      Action("bill", "إدخال فاتورة المورد", "Enter supplier bill", "purchasing.bill.create", _bill_from_po,
                             lambda p: p.status in ("partially_received", "received") and any(
                                 pl.qty_received > pl.qty_billed for pl in p.lines.all()),
                             fields=[("supplier_invoice_ref", "رقم فاتورة المورد", "Supplier invoice no."), ("bill_date", "التاريخ", "Date"),
                                     ("total_override", "إجمالي الفاتورة إن اختلف", "Bill total if different")])],
             detail="po"),
    Resource("bills", "فواتير الموردين", "Vendor bills", VendorBill, "purchasing.po.view",
             [("number", "الرقم", "Number"), ("supplier_invoice_ref", "مرجع المورد", "Supplier ref"), ("status", "الحالة", "Status"),
              ("total", "الإجمالي", "Total"), ("amount_paid", "المدفوع", "Paid"), (lambda b: (("✓ مطابق / matched" if not (b.match_result or {}).get("issues") else
                                                                       "✗ " + "; ".join(str(i) for i in b.match_result["issues"])[:120])
                                                                      if b.match_result else "—"), "نتيجة المطابقة", "Match")],
             search=("number", "supplier_invoice_ref"), filters=("status",),
             actions=[Action("variance", "اعتماد الفرق", "Approve variance", "purchasing.bill.variance_approve",
                             lambda u, b, f: pur.approve_variance(u, b, _txt(f, "reason")), lambda b: b.status == "variance",
                             fields=[("reason", "المبرر", "Justification")]),
                      Action("post", "ترحيل الفاتورة", "Post bill", "purchasing.bill.post", lambda u, b, f: pur.post_bill(u, b), lambda b: b.status == "matched"),
                      Action("pay", "اقتراح دفعة", "Propose payment", "purchasing.payment.propose", _pay_bill,
                             lambda b: b.status in ("posted", "partially_paid"), fields=[("amount", "المبلغ", "Amount")])]),
    Resource("vendor-payments", "مدفوعات الموردين", "Vendor payments", VendorPayment, "purchasing.po.view",
             [("number", "الرقم", "Number"), (lambda p: p.bill.number, "الفاتورة", "Bill"), ("amount", "المبلغ", "Amount"), ("status", "الحالة", "Status"),
              (lambda p: p.bank_account.iban_masked, "الحساب", "Account")],
             filters=("status",),
             actions=[Action("approve", "اعتماد الدفع", "Approve payment", "purchasing.payment.approve", lambda u, p, f: pur.approve_payment(u, p),
                             lambda p: p.status == "proposed"),
                      Action("confirm", "تأكيد التحويل البنكي", "Confirm bank transfer", "purchasing.payment.approve",
                             lambda u, p, f: pur.confirm_payment(u, p, _txt(f, "bank_reference", maxlen=60)), lambda p: p.status == "approved",
                             fields=[("bank_reference", "مرجع البنك", "Bank reference")])]),
    Resource("suppliers", "الموردون", "Suppliers", Supplier, "purchasing.supplier.view",
             [("code", "الرمز", "Code"), ("name_ar", "الاسم", "Name"), ("name_en", "Name", "Name (EN)")], search=("code", "name_ar", "name_en")),
    Resource("bank-accounts", "حسابات بنوك الموردين", "Supplier bank accounts", SupplierBankAccount, "purchasing.supplier.view",
             [(lambda b: b.supplier.code, "المورد", "Supplier"), ("bank_name", "البنك", "Bank"), ("iban_masked", "IBAN", "IBAN"), ("status", "الحالة", "Status"),
              (lambda b: b.proposed_by.username, "اقترحه", "Proposed by")],
             filters=("status",), company_field="supplier__company",
             actions=[Action("approve", "اعتماد مستقل", "Independent approval", "purchasing.bank.approve",
                             lambda u, b, f: pur.approve_bank_account(u, b), lambda b: b.status == "pending")]),
    Resource("transfers", "التحويلات المخزنية", "Transfers", Transfer, "inventory.stock.view",
             [("number", "الرقم", "Number"), (lambda t: t.source.code, "من", "From"), (lambda t: t.destination.code, "إلى", "To"), ("status", "الحالة", "Status")],
             filters=("status",),
             actions=[Action("dispatch", "إرسال", "Dispatch", "inventory.transfer.create", lambda u, t, f: inv.dispatch_transfer(u, t), lambda t: t.status == "draft"),
                      Action("receive", "استلام", "Receive", "inventory.transfer.receive", lambda u, t, f: inv.receive_transfer(u, t), lambda t: t.status == "in_transit")]),
    Resource("counts", "الجرد الدوري", "Cycle counts", CycleCount, "inventory.stock.view",
             [("number", "الرقم", "Number"), (lambda c: c.warehouse.code, "المخزن", "Warehouse"), ("status", "الحالة", "Status"), ("blind", "أعمى", "Blind")],
             filters=("status",),
             actions=[Action("submit", "إدخال الكميات المعدودة", "Submit counted quantities", "inventory.count.create", _count_submit, lambda c: c.status == "open"),
                      Action("approve", "اعتماد الفروقات", "Approve variances", "inventory.count.approve", lambda u, c, f: inv.approve_count(u, c),
                             lambda c: c.status == "submitted")],
             detail="count"),
    Resource("adjustments", "تسويات المخزون", "Stock adjustments", StockAdjustment, "inventory.stock.view",
             [("number", "الرقم", "Number"), (lambda a: a.warehouse.code, "المخزن", "Warehouse"), ("kind", "النوع", "Kind"), ("status", "الحالة", "Status"),
              ("reason", "السبب", "Reason"), (lambda a: a.requested_by.username, "طلبه", "Requested by")],
             filters=("status", "kind"),
             actions=[Action("approve", "اعتماد مستقل", "Independent approval", "inventory.count.approve", lambda u, a, f: inv.approve_adjustment(u, a),
                             lambda a: a.status == "draft")]),
    Resource("returns", "المرتجعات", "Returns", ReturnRequest, "sales.order.view",
             [("number", "الرقم", "Number"), (lambda r: r.order.number, "الطلب", "Order"), ("status", "الحالة", "Status"), ("reason", "السبب", "Reason")],
             search=("number", "order__number"), filters=("status",),
             actions=[Action("approve", "قبول", "Approve", "returns.rma.manage", lambda u, r, f: ret.decide(u, r, True, f.get("note", "")), lambda r: r.status == "requested"),
                      Action("reject", "رفض", "Reject", "returns.rma.manage", lambda u, r, f: ret.decide(u, r, False, _txt(f, "note")),
                             lambda r: r.status == "requested", fields=[("note", "السبب", "Reason")], danger=True),
                      Action("inspect", "تسجيل الفحص", "Record inspection", "returns.rma.inspect", _return_inspect, lambda r: r.status == "approved")],
             detail="return"),
    Resource("refunds", "المبالغ المستردة", "Refunds", Refund, "payments.view",
             [("number", "الرقم", "Number"), (lambda r: r.order.number, "الطلب", "Order"), ("amount", "المبلغ", "Amount"), ("status", "الحالة", "Status"),
              ("reason", "السبب", "Reason"), ("last_error", "آخر خطأ", "Last error")],
             search=("number", "order__number"), filters=("status",),
             actions=[Action("approve", "اعتماد الرد", "Approve refund", "payments.refund.approve", lambda u, r, f: pay.approve_refund(u, r),
                             lambda r: r.status == "requested"),
                      Action("confirm", "تأكيد أن المبلغ رُدّ للعميل", "Confirm money returned", "payments.refund.approve",
                             lambda u, r, f: pay.confirm_manual_refund(u, r, _txt(f, "reference", required=False, maxlen=100)), lambda r: r.status == "pending",
                             fields=[("reference", "رقم العملية من بوابة الدفع (أو «نقداً»)", "Gateway refund reference (or 'cash')")])]),
    Resource("journals", "القيود", "Journal entries", JournalEntry, "ledger.view",
             [("number", "الرقم", "Number"), ("date", "التاريخ", "Date"), ("source_type", "المصدر", "Source"), ("event_type", "الحدث", "Event"),
              ("memo", "البيان", "Memo"), ("state", "الحالة", "State")],
             search=("number", "memo", "source_id"), filters=("state", "source_type"),
             actions=[Action("approve", "اعتماد", "Approve", "ledger.journal.approve", lambda u, j, f: _journal(u, j, f, "approve"),
                             lambda j: j.state == "draft" and j.source_type == "manual"),
                      Action("post", "ترحيل", "Post", "ledger.journal.post", lambda u, j, f: _journal(u, j, f, "post"), lambda j: j.state == "approved"),
                      Action("reverse", "قيد عكسي", "Reverse", "ledger.journal.reverse", lambda u, j, f: _journal(u, j, f, "reverse"),
                             lambda j: j.state == "posted" and j.reversal_of_id is None, fields=[("reason", "السبب", "Reason")], danger=True)],
             detail="journal"),
    Resource("periods", "الفترات المالية", "Fiscal periods", FiscalPeriod, "ledger.view",
             [("year", "السنة", "Year"), ("month", "الشهر", "Month"), ("state", "الحالة", "State"), ("reopen_until", "مفتوحة حتى", "Re-opened until")],
             order="-start",
             actions=[Action("close", "إقفال", "Close", "ledger.period.close", lambda u, p, f: _period(u, p, f, "close"), lambda p: p.state == "open"),
                      Action("reopen", "إعادة فتح مؤقتة", "Temporary re-open", "ledger.period.reopen", lambda u, p, f: _period(u, p, f, "reopen"),
                             lambda p: p.state == "closed", fields=[("reason", "السبب", "Reason"), ("hours", "عدد الساعات", "Hours")], danger=True)]),
    Resource("tax-rules", "قواعد الضريبة", "Tax rules", TaxRule, "tax.rule.view",
             [("name", "الاسم", "Name"), (lambda r: r.tax_class.code, "الفئة", "Class"), ("rate", "النسبة", "Rate"), ("inclusive", "شاملة", "Inclusive"),
              ("status", "الحالة", "Status"), ("state", "الاعتماد", "Approval"), ("valid_from", "يسري من", "Valid from"), ("valid_to", "حتى", "Valid to")],
             filters=("state", "status"),
             actions=[Action("approve", "اعتماد (مدقق ثانٍ)", "Approve (second person)", "tax.rule.approve", lambda u, r, f: tax.approve_rule(u, r),
                             lambda r: r.state == "proposed")]),
    Resource("margin-exceptions", "استثناءات الهامش", "Margin exceptions", MarginException, "pricing.price.view",
             [(lambda m: m.sku.code, "الصنف", "SKU"), ("min_unit_price", "أدنى سعر للحبة", "Min unit price"), ("reason", "السبب", "Reason"),
              (lambda m: m.approved_by.username if m.approved_by else "—", "اعتمده", "Approved by"), ("valid_to", "حتى", "Valid to")],
             company_field="sku__company",
             actions=[Action("approve", "اعتماد", "Approve", "pricing.margin.override", lambda u, m, f: pricing.approve_margin_exception(u, m),
                             lambda m: m.approved_by_id is None)]),
    Resource("audit", "سجل التدقيق", "Audit log", AuditEvent, "audit.view",
             [("at", "الوقت", "Time"), ("actor_label", "المستخدم", "User"), ("action", "الإجراء", "Action"),
              (lambda e: f"{e.object_type}:{e.object_id}", "الكائن", "Object"), ("outcome", "النتيجة", "Outcome"), ("reason", "السبب", "Reason"),
              ("correlation_id", "المعرّف", "Correlation id")],
             search=("action", "object_id", "actor_label", "correlation_id"), filters=("outcome", "object_type"),
             scope=lambda qs, u: AuditEvent.objects.filter(Q(company=u.company) | Q(company__isnull=True)), company_field=None),
]
BY_SLUG = {r.slug: r for r in RESOURCES}


def visible_resources(user):
    return [r for r in RESOURCES if has_perm(user, r.perm, company=user.company)]


def cell(obj, col, lang=None):
    v = col(obj) if callable(col) else getattr(obj, col, "")
    if lang and isinstance(v, CodeList):
        return " / ".join(label(c, lang) for c in v)
    if lang and isinstance(col, str) and col in CODE_COLUMNS and isinstance(v, str):
        return label(v, lang)
    if isinstance(v, CodeList):
        return " / ".join(v)
    if isinstance(v, datetime.datetime):
        return timezone.localtime(v).strftime("%Y-%m-%d %H:%M")
    if isinstance(v, Decimal):
        return f"{v:,.3f}"
    if isinstance(v, bool):
        return "✓" if v else "—"
    if isinstance(v, dict):
        if lang and v.get("result"):
            return label(v["result"], lang)
        return v.get("result") or ", ".join(f"{k}={x}" for k, x in list(v.items())[:3])
    return "" if v is None else v
