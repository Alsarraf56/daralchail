"""Reports. Financial reports read ONLY the ledger (posted entries). Operational reports read approved documents.
Each result carries its parameters, source and generation time so it can be reproduced (ACC-04)."""
import datetime
from collections import defaultdict
from decimal import Decimal

from django.db.models import F, Sum
from django.utils import timezone

from apps.core.money import D, q
from apps.iam.authz import has_perm, require
from apps.inventory.models import StockLevel, StockQuant, Valuation, Warehouse
from apps.ledger.models import Account, JournalLine
from apps.ledger.services import account_for

POSTED = ["posted", "reversed"]  # a reversed entry stays in the books; its reversal is a separate posted entry


def _meta(name, company, params, source):
    return {"report": name, "company": company.code, "currency": company.currency_id, "params": params, "source": source,
            "generated_at": timezone.now().isoformat(), "status_note": "Ledger pending accountant approval (see ARCHITECTURE.md)"}


def _lines(company, date_from=None, date_to=None):
    qs = JournalLine.objects.filter(entry__company=company, entry__state__in=POSTED)
    if date_from:
        qs = qs.filter(entry__date__gte=date_from)
    if date_to:
        qs = qs.filter(entry__date__lte=date_to)
    return qs


def trial_balance(actor, company, date_from, date_to):
    require(actor, "reports.finance", company=company)
    opening = {r["account"]: (r["d"] or 0) - (r["c"] or 0) for r in _lines(company, None, date_from - datetime.timedelta(days=1))
               .values("account").annotate(d=Sum("debit"), c=Sum("credit"))}
    period = {r["account"]: (r["d"] or Decimal(0), r["c"] or Decimal(0)) for r in _lines(company, date_from, date_to)
              .values("account").annotate(d=Sum("debit"), c=Sum("credit"))}
    rows, tot = [], defaultdict(Decimal)
    for acc in Account.objects.filter(company=company, is_group=False).order_by("code"):
        op = opening.get(acc.pk, Decimal(0))
        d, c = period.get(acc.pk, (Decimal(0), Decimal(0)))
        close = op + d - c
        if not (op or d or c):
            continue
        row = {"code": acc.code, "name_ar": acc.name_ar, "name_en": acc.name_en, "type": acc.type,
               "opening_debit": max(op, 0), "opening_credit": max(-op, 0), "period_debit": d, "period_credit": c,
               "closing_debit": max(close, 0), "closing_credit": max(-close, 0)}
        rows.append(row)
        for k in ("opening_debit", "opening_credit", "period_debit", "period_credit", "closing_debit", "closing_credit"):
            tot[k] += row[k]
    return {**_meta("trial_balance", company, {"from": date_from, "to": date_to}, "ledger"), "rows": rows, "totals": dict(tot),
            "balanced": tot["period_debit"] == tot["period_credit"] and tot["closing_debit"] == tot["closing_credit"]}


def _sum_by_subtype(company, date_from, date_to):
    out = defaultdict(Decimal)
    for r in _lines(company, date_from, date_to).values("account__code", "account__type", "account__subtype", "account__name_en", "account__name_ar") \
            .annotate(d=Sum("debit"), c=Sum("credit")):
        amount = (r["c"] or 0) - (r["d"] or 0) if r["account__type"] == "income" else (r["d"] or 0) - (r["c"] or 0)
        out[(r["account__type"], r["account__subtype"], r["account__code"], r["account__name_en"], r["account__name_ar"])] += amount
    return out


def profit_and_loss(actor, company, date_from, date_to):
    require(actor, "reports.finance", company=company)
    data = _sum_by_subtype(company, date_from, date_to)
    sec = defaultdict(list)
    for (typ, sub, code, en, ar), amt in sorted(data.items(), key=lambda kv: kv[0][2]):
        if typ not in ("income", "expense"):
            continue
        key = {"revenue": "revenue", "contra_revenue": "revenue", "cogs": "cogs", "operating": "operating",
               "other": "other", "other_income": "other", "tax": "tax"}.get(sub, "other")
        sec[key].append({"code": code, "name_en": en, "name_ar": ar,
                         "amount": amt if typ == "income" else (amt if key != "other" else -amt)})
    revenue = sum((r["amount"] for r in sec["revenue"]), Decimal(0))
    cogs = sum((r["amount"] for r in sec["cogs"]), Decimal(0))
    opex = sum((r["amount"] for r in sec["operating"]), Decimal(0))
    other = sum((r["amount"] for r in sec["other"]), Decimal(0))  # income positive, expense negative
    tax = sum((r["amount"] for r in sec["tax"]), Decimal(0))
    gross = revenue - cogs
    operating = gross - opex
    net = operating + other - tax
    return {**_meta("profit_and_loss", company, {"from": date_from, "to": date_to}, "ledger"), "sections": dict(sec),
            "revenue": revenue, "cogs": cogs, "gross_profit": gross,
            "gross_margin_pct": q(gross / revenue * 100, 2) if revenue else None,
            "operating_expenses": opex, "operating_profit": operating,
            "operating_margin_pct": q(operating / revenue * 100, 2) if revenue else None,
            "other": other, "income_tax": tax, "net_profit": net}


def balance_sheet(actor, company, as_of):
    require(actor, "reports.finance", company=company)
    bal = defaultdict(Decimal)
    rows = defaultdict(list)
    for r in _lines(company, None, as_of).values("account__code", "account__name_en", "account__name_ar", "account__type") \
            .annotate(d=Sum("debit"), c=Sum("credit")):
        typ = r["account__type"]
        amt = (r["d"] or 0) - (r["c"] or 0)
        if typ in ("liability", "equity", "income"):
            amt = -amt
        if typ in ("asset", "liability", "equity"):
            rows[typ].append({"code": r["account__code"], "name_en": r["account__name_en"], "name_ar": r["account__name_ar"], "amount": amt})
        bal[typ] += amt
    current_earnings = bal["income"] - bal["expense"]
    assets = bal["asset"]
    liab_eq = bal["liability"] + bal["equity"] + current_earnings
    return {**_meta("balance_sheet", company, {"as_of": as_of}, "ledger"), "rows": dict(rows), "assets": assets,
            "liabilities": bal["liability"], "equity": bal["equity"], "current_year_earnings": current_earnings,
            "liabilities_and_equity": liab_eq, "balanced": assets == liab_eq}


def general_ledger(actor, company, account_code, date_from, date_to):
    require(actor, "reports.finance", company=company)
    acc = Account.objects.get(company=company, code=account_code)
    qs = _lines(company, date_from, date_to).filter(account=acc).select_related("entry").order_by("entry__date", "entry__id", "id")
    opening = _lines(company, None, date_from - datetime.timedelta(days=1)).filter(account=acc).aggregate(d=Sum("debit"), c=Sum("credit"))
    running = (opening["d"] or 0) - (opening["c"] or 0)
    out = []
    for ln in qs:
        running += ln.debit - ln.credit
        out.append({"date": ln.entry.date, "entry": ln.entry.number, "entry_id": ln.entry_id, "source": f"{ln.entry.source_type}:{ln.entry.source_id}",
                    "memo": ln.memo or ln.entry.memo, "debit": ln.debit, "credit": ln.credit, "balance": running})
    return {**_meta("general_ledger", company, {"account": account_code, "from": date_from, "to": date_to}, "ledger"),
            "account": {"code": acc.code, "name_en": acc.name_en, "name_ar": acc.name_ar},
            "opening": (opening["d"] or 0) - (opening["c"] or 0), "rows": out}


def inventory_valuation_vs_gl(actor, company, as_of=None):
    """INV-04 / T34: sum of weighted-average valuation must equal the inventory GL accounts."""
    require(actor, "reports.inventory", company=company)
    sub = Valuation.objects.filter(company=company).aggregate(v=Sum("value"))["v"] or Decimal(0)
    transit = Decimal(0)
    from apps.inventory.models import StockMove
    transit = StockMove.objects.filter(company=company, location__code="TRANSIT-IN").aggregate(v=Sum("value"))["v"] or Decimal(0)
    inv_acc, transit_acc = account_for(company, "inventory"), account_for(company, "inventory_transit")
    gl_inv = _lines(company, None, as_of).filter(account=inv_acc).aggregate(d=Sum("debit"), c=Sum("credit"))
    gl_tr = _lines(company, None, as_of).filter(account=transit_acc).aggregate(d=Sum("debit"), c=Sum("credit"))
    gl = (gl_inv["d"] or 0) - (gl_inv["c"] or 0) + (gl_tr["d"] or 0) - (gl_tr["c"] or 0)
    return {**_meta("inventory_valuation_vs_gl", company, {"as_of": as_of}, "valuation+ledger"),
            "subledger_value": sub, "in_transit_value": transit, "gl_inventory": gl, "difference": sub - gl,
            "reconciled": sub == gl}


def aging(actor, company, kind="ap", as_of=None):
    """AP aging from vendor bills / AR aging from invoices not covered by prepayment (open AR lines)."""
    require(actor, "reports.finance", company=company)
    as_of = as_of or timezone.localdate()
    buckets = {"current": Decimal(0), "1_30": Decimal(0), "31_60": Decimal(0), "61_90": Decimal(0), "90_plus": Decimal(0)}
    rows = []
    if kind == "ap":
        from apps.purchasing.models import VendorBill
        for b in VendorBill.objects.filter(company=company, status__in=["posted", "partially_paid"]).select_related("supplier"):
            due = b.total - b.amount_paid
            days = (as_of - b.due_date).days
            rows.append({"doc": b.number, "partner": b.supplier.name_en, "due_date": b.due_date, "amount": due, "days_overdue": max(days, 0)})
    else:
        ar = account_for(company, "ar")
        by_key = _lines(company, None, as_of).filter(account=ar).exclude(match_key="").values("match_key", "partner_id") \
            .annotate(d=Sum("debit"), c=Sum("credit"), first=Sum(0))
        from apps.sales.models import Invoice
        for r in by_key:
            due = (r["d"] or 0) - (r["c"] or 0)
            if due <= 0:
                continue
            inv = Invoice.objects.filter(pk=int(r["match_key"].split(":")[1])).first() if r["match_key"].startswith("inv:") else None
            date = inv.issued_at.date() if inv else as_of
            rows.append({"doc": inv.number if inv else r["match_key"], "partner": r["partner_id"], "due_date": date, "amount": due,
                         "days_overdue": max((as_of - date).days, 0)})
    for r in rows:
        d = r["days_overdue"]
        k = "current" if d <= 0 else "1_30" if d <= 30 else "31_60" if d <= 60 else "61_90" if d <= 90 else "90_plus"
        buckets[k] += r["amount"]
    return {**_meta(f"{kind}_aging", company, {"as_of": as_of}, "documents"), "rows": rows, "buckets": buckets,
            "total": sum(buckets.values(), Decimal(0))}


def sales_summary(actor, company, date_from, date_to, group_by="day"):
    """Operational sales from posted invoices (net of tax, discounts and shipping shown separately)."""
    require(actor, "reports.sales", company=company)
    from apps.sales.models import InvoiceLine, Invoice, CreditNote
    inv = Invoice.objects.filter(company=company, issued_at__date__gte=date_from, issued_at__date__lte=date_to)
    lines = InvoiceLine.objects.filter(invoice__in=inv)
    show_margin = has_perm(actor, "field.margin.view", company=company)
    gross_sales = sum(((l.net_amount + l.discount) for l in lines), Decimal(0))
    discounts = sum((l.discount for l in lines), Decimal(0))
    net_merch = gross_sales - discounts
    cogs = sum((l.cogs for l in lines), Decimal(0))
    returns = CreditNote.objects.filter(invoice__in=inv).aggregate(s=Sum("net_amount"))["s"] or Decimal(0)
    groups = defaultdict(lambda: {"orders": set(), "net": Decimal(0)})
    for l in lines.select_related("invoice", "order_line__sku__product__category"):
        if group_by == "category":
            key = l.order_line.sku.product.category.name_en
        elif group_by == "sku":
            key = l.order_line.sku.code
        elif group_by == "channel":
            key = l.invoice.order.channel
        else:
            key = timezone.localtime(l.invoice.issued_at).date().isoformat()
        groups[key]["orders"].add(l.invoice.order_id)
        groups[key]["net"] += l.net_amount
    orders = inv.values("order").distinct().count()
    res = {**_meta("sales_summary", company, {"from": date_from, "to": date_to, "group_by": group_by}, "invoices"),
           "gross_sales": gross_sales, "discounts": discounts, "net_merchandise": net_merch, "returns": returns,
           "shipping": inv.aggregate(s=Sum("shipping_fee"))["s"] or Decimal(0), "tax": inv.aggregate(s=Sum("tax_total"))["s"] or Decimal(0),
           "orders": orders, "aov": q(net_merch / orders) if orders else None,
           "groups": [{"key": k, "orders": len(v["orders"]), "net": v["net"]} for k, v in sorted(groups.items())]}
    if show_margin:
        res["cogs"], res["gross_margin_pct"] = cogs, (q((net_merch - cogs) / net_merch * 100, 2) if net_merch else None)
    return res


def stock_report(actor, company, warehouse=None):
    require(actor, "inventory.stock.view", company=company)
    from apps.catalog.models import SKU
    from apps.inventory.services import available, expired_sellable_qty
    show_cost = has_perm(actor, "field.cost.view", company=company)
    rows = []
    whs = [warehouse] if warehouse else list(Warehouse.objects.filter(company=company))
    for sku in SKU.objects.filter(company=company).select_related("product").order_by("code"):
        for wh in whs:
            lvl = StockLevel.objects.filter(sku=sku, warehouse=wh).first()
            if lvl is None:
                continue
            other = StockQuant.objects.filter(sku=sku, location__warehouse=wh).exclude(location__kind="sellable") \
                .values("location__kind").annotate(s=Sum("qty"))
            r = {"sku": sku.code, "name_en": sku.product.name_en, "name_ar": sku.product.name_ar, "warehouse": wh.code,
                 "on_hand": lvl.on_hand_sellable, "reserved": lvl.reserved, "available": available(sku, wh),
                 "expired": expired_sellable_qty(sku, wh), "reorder_point": sku.reorder_point,
                 "below_reorder": available(sku, wh) <= sku.reorder_point, **{f"{o['location__kind']}": o["s"] for o in other}}
            if show_cost:
                v = Valuation.objects.filter(company=company, sku=sku).first()
                r["avg_cost"] = q(v.value / v.qty, 3) if v and v.qty else None
            rows.append(r)
    return {**_meta("stock", company, {"warehouse": getattr(warehouse, "code", None)}, "stock_quants"), "rows": rows}


def expiry_report(actor, company, days=60):
    require(actor, "reports.inventory", company=company)
    limit = timezone.localdate() + datetime.timedelta(days=days)
    qs = StockQuant.objects.filter(sku__company=company, qty__gt=0, lot__expiry_date__isnull=False, lot__expiry_date__lte=limit) \
        .select_related("sku", "lot", "location__warehouse").order_by("lot__expiry_date")
    return {**_meta("expiry", company, {"days": days}, "stock_quants"),
            "rows": [{"sku": x.sku.code, "lot": x.lot.code, "expiry": x.lot.expiry_date, "qty": x.qty, "location": str(x.location),
                      "expired": x.lot.expiry_date < timezone.localdate()} for x in qs]}


def reorder_suggestions(actor, company, lookback_days=30):
    """INV-04: suggest PO quantity = max(reorder_point, velocity*lead_time + safety) - available - incoming."""
    require(actor, "reports.purchasing", company=company)
    from apps.catalog.models import SKU
    from apps.inventory.models import StockMove
    from apps.inventory.services import available_all
    from apps.purchasing.models import POLine
    since = timezone.now() - datetime.timedelta(days=lookback_days)
    rows = []
    for sku in SKU.objects.filter(company=company, active=True):
        sold = -(StockMove.objects.filter(sku=sku, move_type="sale", qty__lt=0, created_at__gte=since, location__code="OUTBOUND")
                 .aggregate(s=Sum("qty"))["s"] or 0)
        velocity = Decimal(sold) / lookback_days
        incoming = POLine.objects.filter(sku=sku, po__status__in=["approved", "sent", "partially_received"]) \
            .aggregate(s=Sum(F("qty") - F("qty_received")))["s"] or 0
        avail = available_all(sku)
        target = max(Decimal(sku.reorder_point), velocity * sku.lead_time_days + sku.safety_stock)
        suggest = int(max(target - avail - incoming, 0))
        if suggest > 0 or avail <= sku.reorder_point:
            rows.append({"sku": sku.code, "available": avail, "incoming": incoming, "velocity_per_day": q(velocity, 2),
                         "days_cover": q(Decimal(avail) / velocity, 1) if velocity else None, "suggested_qty": suggest})
    return {**_meta("reorder_suggestions", company, {"lookback_days": lookback_days}, "stock_moves"), "rows": rows}


def below_margin(actor, company):
    require(actor, "reports.sales", company=company)
    if not has_perm(actor, "field.margin.view", company=company):
        from apps.core.errors import PermissionDeniedError
        raise PermissionDeniedError("field.margin.view")
    from apps.pricing.models import PriceListItem
    from apps.pricing.services import min_allowed_price
    rows = []
    for it in PriceListItem.objects.filter(price_list__company=company, price_list__active=True).select_related("sell_unit__sku", "price_list"):
        floor = min_allowed_price(it.sell_unit)
        if floor and it.price < floor:
            rows.append({"sku": it.sell_unit.sku.code, "unit": it.sell_unit.unit, "price_list": it.price_list.name, "price": it.price, "min_price": floor})
    return {**_meta("below_margin", company, {}, "price_lists"), "rows": rows}


def management_pnl(revenue_merch, delivery_rev, cogs, carrier, gateway_fees, fulfilment, ads, provisions, fixed):
    """ACC-05 management view (pure function, used for the seed/target check T35). Not a ledger posting."""
    revenue = D(revenue_merch) + D(delivery_rev)
    gross = revenue - D(cogs)
    operating = gross - D(carrier) - D(gateway_fees) - D(fulfilment) - D(ads) - D(provisions) - D(fixed)
    return {"revenue": revenue, "gross_after_cogs": gross, "operating_profit": operating,
            "operating_margin_pct": q(operating / revenue * 100, 2) if revenue else None}


def owner_dashboard(actor, company, date_from, date_to):
    """ADM-02: finance figures from the ledger; operations figures from live documents (labelled)."""
    from apps.payments.models import PaymentAttempt
    from apps.sales.models import Order
    orders = Order.objects.filter(company=company, created_at__date__gte=date_from, created_at__date__lte=date_to)
    out = {"period": {"from": date_from, "to": date_to},
           "live": {"orders": orders.count(), "paid": orders.filter(payment_status__in=["captured", "partially_refunded"]).count(),
                    "cancelled": orders.filter(status="cancelled").count(),
                    "needs_resolution": Order.objects.filter(company=company, needs_resolution=True).count(),
                    "payment_failed": PaymentAttempt.objects.filter(company=company, status__in=["failed", "mismatch"],
                                                                    created_at__date__gte=date_from).count(),
                    "awaiting_fulfilment": Order.objects.filter(company=company, status__in=["confirmed", "processing"]).count()}}
    if has_perm(actor, "reports.finance", company=company):
        pnl = profit_and_loss(actor, company, date_from, date_to)
        out["ledger"] = {k: pnl[k] for k in ("revenue", "cogs", "gross_profit", "gross_margin_pct", "operating_expenses", "operating_profit")}
        out["ledger"]["cash_bank"] = sum((_bal(company, k, date_to) for k in ("cash", "bank")), Decimal(0))
        out["ledger"]["gateway_clearing"] = sum((_bal(company, f"clearing.{k}", date_to) for k in
                                                ("sandbox", "myfatoorah", "tap", "upayments", "hesabe", "cod")), Decimal(0))
        out["ledger"]["ap"] = -_bal(company, "ap", date_to)
        out["ledger"]["ar"] = _bal(company, "ar", date_to)
        out["ledger"]["inventory"] = _bal(company, "inventory", date_to)
        out["ledger"]["customer_advances"] = -_bal(company, "customer_advances", date_to)
    return out


def _bal(company, key, upto):
    acc = account_for(company, key)
    agg = _lines(company, None, upto).filter(account=acc).aggregate(d=Sum("debit"), c=Sum("credit"))
    return (agg["d"] or 0) - (agg["c"] or 0)
