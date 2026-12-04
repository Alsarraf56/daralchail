# REPORT_CATALOG — Dar Al Chail (REP-01, REP-02, ACC-04)

All reports: server-side permission check per report; parameters, data source and generation time are included in the
output so a figure can be reproduced; CSV/XLSX export requires `reports.export` and is audited; exported cells starting with
`= + - @` are neutralised (T45). Financial reports read **only posted ledger entries**. Operational reports read approved
documents. API: `GET /api/v1/admin/reports/<code>?from=YYYY-MM-DD&to=YYYY-MM-DD[&format=csv|xlsx]`. Admin: Reports page.

| Code | Report | Source | Permission | Parameters | Definition / notes |
|---|---|---|---|---|---|
| `trial-balance` | Trial balance | ledger | reports.finance | from, to | opening, period debit/credit, closing per account; `balanced` flag |
| `profit-and-loss` | Profit & loss | ledger | reports.finance | from, to | income (net of discounts/returns) − COGS − expenses |
| `balance-sheet` | Balance sheet | ledger | reports.finance | to | assets = liabilities + equity + current-year result |
| `general-ledger` | General ledger for one account | ledger | reports.finance | account, from, to | running balance |
| `ap-aging` / `ar-aging` | Payables / receivables aging | open documents | reports.finance | to | buckets: current, 1–30, 31–60, 61–90, 90+ days overdue |
| `inventory-vs-gl` | Inventory valuation vs GL | valuation + ledger | reports.inventory | to | must reconcile to 0.000 (T34) |
| `sales` | Sales summary | invoices | reports.sales | from, to, group_by=day/category/sku/channel | net merchandise sales excl. tax and delivery; orders; AOV |
| `stock` | Stock on hand | stock projection | inventory.stock.view | — | on hand, reserved, available; value only with `field.cost.view` |
| `expiry` | Near-expiry lots | lots | reports.inventory | days (60) | FEFO order |
| `reorder` | Reorder suggestions | sales velocity + stock + open POs | reports.purchasing | lookback 30 days | suggested qty; never auto-orders |
| `below-margin` | Items priced below minimum margin | prices + cost | reports.sales + field.margin.view | — | PRI-03 |
| owner dashboard | KPIs on admin home (ADM-02) | live orders + ledger | any staff; ledger block only with reports.finance | from, to | live: orders, paid, cancelled, needs resolution, failed payments, awaiting fulfilment. Ledger: revenue, COGS, gross profit and margin %, operating expenses and profit, cash+bank, gateway clearing, AP, AR, inventory, customer advances |

## KPI definitions (REP-02)

* **Net merchandise sales** = invoiced line amounts − discounts − returns, excluding tax and delivery fees.
* **AOV** = net merchandise sales ÷ number of completed (invoiced, not fully returned) orders in the period.
* **Gross margin** = (net merchandise sales − COGS) ÷ net merchandise sales; excludes tax.
* **Management P&L (ACC-05)** = sales + delivery revenue − COGS − carrier − gateway fees − fulfilment − ads − provisions − fixed.
  Verified with the spec's example: 75,000 + 2,250 − 56,250 − 4,500 − 1,950 − 1,050 − 2,700 − 750 − 3,500 = **6,550** (T35).
* **Conversion rate, CAC, repeat rate**: not computed. They need web-analytics sessions and marketing spend sources that
  are not connected (deferred, see traceability).

## Deferred reports

Cash-flow statement, bank reconciliation, cost centres, budget vs actual, comparative periods UI, saved views, scheduled
e-mail delivery, drill-down from KPI to document (the API and exports provide the underlying rows). Reason: they need either
accountant-approved policies or an e-mail provider that is not contracted yet.
