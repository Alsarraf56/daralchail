"""Returns / RMA (RET-01). Refunds use the ORIGINAL invoice net price and tax snapshot (T23)."""
from decimal import Decimal

from django.db import transaction

from apps.core.errors import BusinessError, ConflictError
from apps.core.money import q
from apps.core.services import audit, next_number
from apps.iam.authz import require
from apps.inventory import services as inv
from apps.ledger.services import Line, post_event
from apps.sales.models import CreditNote, Invoice, InvoiceLine

from .models import ReturnLine, ReturnRequest


def request_return(actor, invoice, lines, reason):
    """lines: [(invoice_line, qty_base)]. Row locks + DB CHECK make over-return impossible, even concurrently (T25)."""
    is_owner = getattr(getattr(actor, "customer", None), "pk", None) == invoice.order.customer_id
    if not is_owner:
        require(actor, "returns.rma.manage", company=invoice.company)
    if not lines:
        raise BusinessError("return_empty", "Select at least one item", "اختر صنفاً واحداً على الأقل")
    with transaction.atomic():
        rr = ReturnRequest.objects.create(company=invoice.company, number=next_number(invoice.company, "RMA"), order=invoice.order,
                                          invoice=invoice, reason=reason[:300], requested_by=actor if getattr(actor, "pk", None) else None)
        for il, qty in lines:
            il = InvoiceLine.objects.select_for_update().get(pk=il.pk, invoice=invoice)
            qty = int(qty)
            if qty <= 0 or il.returned_qty_base + il.pending_return_qty_base + qty > il.qty_base:
                raise ConflictError("return_exceeds_sold", f"Return quantity exceeds what was sold for {il.name_en}",
                                    f"كمية الإرجاع تتجاوز الكمية المباعة للصنف {il.name_ar}")
            il.pending_return_qty_base += qty
            il.save(update_fields=["pending_return_qty_base"])
            per_net = il.net_amount / il.qty_base
            per_tax = il.tax_amount / il.qty_base
            ReturnLine.objects.create(request=rr, invoice_line=il, qty_base=qty, refund_net=q(per_net * qty), refund_tax=q(per_tax * qty))
        audit("returns.request", "ReturnRequest", rr.pk, actor=actor if getattr(actor, "pk", None) else None, company=invoice.company)
    return rr


def decide(actor, rr, approve, note=""):
    require(actor, "returns.rma.manage", company=rr.company)
    with transaction.atomic():
        rr = ReturnRequest.objects.select_for_update().get(pk=rr.pk)
        if rr.status != "requested":
            raise BusinessError("bad_state", "Return already decided", "تم البت في المرتجع مسبقاً")
        rr.status, rr.decided_by, rr.decision_note = ("approved" if approve else "rejected"), actor, note[:300]
        rr.save()
        if not approve:
            for rl in rr.lines.all():
                il = InvoiceLine.objects.select_for_update().get(pk=rl.invoice_line_id)
                il.pending_return_qty_base -= rl.qty_base
                il.save(update_fields=["pending_return_qty_base"])
        audit("returns.decide", "ReturnRequest", rr.pk, actor=actor, company=rr.company, after={"approved": approve})
    return rr


def inspect(actor, rr, conditions):
    """conditions: {return_line_id: 'sellable'|'quarantine'|'damaged'}.

    sellable   -> back to sellable stock at the original COGS (Dr Inventory / Cr COGS)
    quarantine -> quarantine location, owned, not available (Dr Inventory / Cr COGS)
    damaged    -> NOT added to available stock; the cost becomes a loss (Dr Inventory loss / Cr COGS) — one entry,
                  no 'restock then write off' double booking (T24)
    Then a credit note at the original net price + tax, and a refund request if the invoice was paid.
    """
    require(actor, "returns.rma.inspect", company=rr.company)
    with transaction.atomic():
        rr = ReturnRequest.objects.select_for_update().get(pk=rr.pk)
        if rr.status != "approved":
            raise BusinessError("bad_state", "Return must be approved before inspection", "يجب اعتماد المرتجع قبل الفحص")
        wh = rr.invoice.shipment.warehouse if rr.invoice.shipment else rr.company.warehouse_set.first()
        restock_value, loss_value, net_t, tax_t = Decimal(0), Decimal(0), Decimal(0), Decimal(0)
        cn_lines = []
        for rl in rr.lines.select_related("invoice_line__order_line__sku"):
            cond = conditions.get(rl.pk)
            if cond not in ("sellable", "quarantine", "damaged"):
                raise BusinessError("condition_required", "Each line needs an inspection result", "كل سطر يحتاج نتيجة فحص")
            il = InvoiceLine.objects.select_for_update().get(pk=rl.invoice_line_id)
            sku = il.order_line.sku
            unit_cost = il.cogs / il.qty_base if il.qty_base else Decimal(0)
            value = q(unit_cost * rl.qty_base)
            if cond in ("sellable", "quarantine"):
                loc = inv.default_location(wh, "sellable" if cond == "sellable" else "quarantine")
                inv._move(rr.company, sku, loc, rl.qty_base, "return", "rma", rr.pk, unit_cost=unit_cost, actor=actor,
                          idem_key=f"rma:{rr.pk}:{rl.pk}")
                restock_value += value
            else:
                loc = inv.named_location(wh, "DAMAGED", "damaged")
                inv._move(rr.company, sku, loc, rl.qty_base, "damage", "rma", rr.pk, unit_cost=0, actor=actor,
                          idem_key=f"rma:{rr.pk}:{rl.pk}", valuation=False, reason="damaged return held at zero value")
                loss_value += value
            rl.condition = cond
            rl.save(update_fields=["condition"])
            il.pending_return_qty_base -= rl.qty_base
            il.returned_qty_base += rl.qty_base
            il.save(update_fields=["pending_return_qty_base", "returned_qty_base"])
            net_t += rl.refund_net
            tax_t += rl.refund_tax
            cn_lines.append({"invoice_line": il.pk, "qty_base": rl.qty_base, "net": str(rl.refund_net), "tax": str(rl.refund_tax),
                             "tax_snapshot": il.tax_snapshot, "condition": cond})
        invoice = Invoice.objects.select_for_update().get(pk=rr.invoice_id)
        cn = CreditNote.objects.create(company=rr.company, number=next_number(rr.company, "CREDIT"), invoice=invoice,
                                       return_request=rr, reason=rr.reason, net_amount=net_t, tax_amount=tax_t,
                                       total=net_t + tax_t, lines=cn_lines)
        order = rr.order
        paid = order.amount_paid > 0
        post_event(rr.company, "credit_note", cn.pk, "issue", [
            Line("sales_returns", debit=net_t, channel=order.channel),
            Line("output_tax", debit=tax_t),
            Line("refund_liability" if paid else "ar", credit=net_t + tax_t, partner_type="customer", partner_id=order.customer_id)],
            memo=f"Credit note {cn.number} for {invoice.number}")
        if restock_value + loss_value:
          post_event(rr.company, "credit_note", cn.pk, "stock", [
            Line("inventory", debit=restock_value), Line("inventory_loss", debit=loss_value),
            Line("cogs", credit=restock_value + loss_value)], memo=f"Return stock {rr.number}")
        all_returned = all(l.returned_qty_base >= l.qty_base for l in invoice.lines.all())
        invoice.status = "credited" if all_returned else "partially_credited"
        invoice.save(update_fields=["status"])
        rr.status, rr.inspected_by = "inspected", actor
        rr.save()
        if paid and rr.resolution == "refund":
            from apps.payments import services as pay
            pay.request_refund(actor, order, net_t + tax_t, f"Return {rr.number}", kind="return", credit_note=cn, system=True)
        audit("returns.inspect", "ReturnRequest", rr.pk, actor=actor, company=rr.company,
              after={"credit_note": cn.number, "net": net_t, "tax": tax_t})
    return cn
