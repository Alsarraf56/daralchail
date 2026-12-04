"""Print a JSON fingerprint of the books and stock, used by the restore drill (T55) and after any restore.

Two databases holding the same data produce the same fingerprint. Read-only; safe in production.
"""
import hashlib
import json

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db.models import Sum

from apps.inventory.models import StockQuant, Valuation
from apps.ledger.models import JournalLine

TABLES = ["sales.Order", "sales.Invoice", "payments.PaymentAttempt", "ledger.JournalEntry", "ledger.JournalLine", "inventory.StockMove",
          "purchasing.PurchaseOrder", "returns.ReturnRequest", "catalog.Product", "catalog.SKU", "core.AuditEvent", "iam.User"]


class Command(BaseCommand):
    help = "Print a deterministic fingerprint of ledger, stock and record counts"

    def handle(self, *args, **opts):
        posted = JournalLine.objects.filter(entry__state__in=["posted", "reversed"])
        tb = posted.aggregate(d=Sum("debit"), c=Sum("credit"))
        per_account = list(posted.values("account__code").annotate(d=Sum("debit"), c=Sum("credit")).order_by("account__code"))
        stock = list(StockQuant.objects.values("sku_id", "location_id").annotate(q=Sum("qty")).order_by("sku_id", "location_id"))
        counts = {}
        for label in TABLES:
            try:
                counts[label] = apps.get_model(label).objects.count()
            except LookupError:
                continue
        out = {
            "trial_balance": {"debit": str(tb["d"] or 0), "credit": str(tb["c"] or 0), "balanced": (tb["d"] or 0) == (tb["c"] or 0)},
            "accounts_hash": hashlib.sha256(json.dumps(per_account, default=str).encode()).hexdigest(),
            "stock_valuation": str(Valuation.objects.aggregate(v=Sum("value"))["v"] or 0),
            "stock_qty_hash": hashlib.sha256(json.dumps(stock, default=str).encode()).hexdigest(),
            "counts": counts,
        }
        self.stdout.write(json.dumps(out, indent=2, sort_keys=True))
