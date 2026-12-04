# ACCOUNTING_MAP — Dar Al Chail (ACC-01, ACC-02)

> **Status: pending approval by a Kuwaiti chartered accountant.** The chart of accounts and every posting below are a
> working proposal implemented in code (`apps/ledger/coa.py`, `apps/*/services.py`). They must not be used for statutory
> filings until the accountant approves them (or changes them through `MAPPINGS`, without code changes to business flows).

## 1. Ledger rules enforced by the system

| Rule | How it is enforced | Test |
|---|---|---|
| Every entry balances (Σ debit = Σ credit, functional currency KWD, 3 decimals) | service check **and** a PostgreSQL constraint trigger on post | T31 (both, including raw SQL) |
| Posted entries are immutable | DB triggers refuse UPDATE/DELETE of posted entries/lines; API DELETE/PATCH → 409 `posted_immutable`; correction = reversal entry | T32 |
| One posting per business event | `unique(company, source_type, source_id, event_type, version)`; re-posting returns the existing entry | `test_posting_is_idempotent_per_source_event` |
| Closed periods refuse posting | period lock; reopen needs an approved request by a different user | T33 |
| Manual journals: maker ≠ checker | creator cannot approve or post | `test_manual_journal_maker_checker` |
| Perpetual inventory: valuation sub-ledger = GL inventory | weighted-average cost per SKU/warehouse; report `inventory-vs-gl` | T34, load test check |
| Prepayment is a liability, not revenue | capture → Customer advances (2030); revenue only on invoice at delivery | T14, T15 |

Money is `Decimal`/`NUMERIC(18,3)`; rounding is half-up to 3 decimals at line level; discount residue is allocated to the last line
(`test_discount_allocation_residue`).

## 2. Account roles (`MAPPINGS`) → chart of accounts

| Role key | Account | Role key | Account |
|---|---|---|---|
| cash | 1010 Cash on hand | ap | 2010 Accounts payable |
| bank | 1020 Bank | grni | 2020 Goods received not invoiced |
| clearing.sandbox | 1031 Gateway clearing – sandbox | customer_advances | 2030 Customer advances |
| clearing.cod | 1032 COD clearing (courier) | output_tax | 2040 Output tax payable |
| ar | 1100 Accounts receivable | refund_liability | 2050 Refund liability |
| inventory | 1200 Inventory | accrued | 2060 Accrued expenses |
| inventory_transit | 1210 Inventory in internal transit | capital / retained_earnings / opening_equity | 3010 / 3030 / 3040 |
| supplier_advances | 1300 Supplier advances | sales.web, sales.retail, sales.manual | 4010 Retail sales |
| input_tax | 1400 Recoverable input tax | sales.wholesale / sales.b2b | 4020 / 4030 |
| cogs | 5010 COGS | delivery_revenue | 4040 Delivery revenue |
| price_variance | 5020 Price variance | sales_discounts / sales_returns | 4090 / 4095 (contra revenue) |
| inventory_loss | 5030 Inventory losses | gateway_fees | 6040 Payment gateway fees |
| salaries, rent, delivery_expense, fulfilment, marketing, technology, depreciation, provisions | 6010–6090 | | |

A real payment provider adds its own clearing account (e.g. `clearing.myfatoorah` → 103x) once contracted. Full list:
`apps/ledger/coa.py` (58 accounts, groups 1000–8000).

## 3. Posting engine by event (ACC-02)

| # | Business event (source → event) | Debit | Credit | When |
|---|---|---|---|---|
| 1 | Payment captured (`payment_attempt` → `captured`) | Gateway clearing | Customer advances | verified webhook / reconciliation |
| 2 | Invoice issued at delivery (`invoice` → `issue`) | Customer advances (paid part), AR (unpaid part), Sales discounts | Sales by channel, Delivery revenue, Output tax (only if a tax rule is active) | delivery confirmed |
| 3 | Cost of goods (`invoice` → `cogs`) | COGS (per warehouse/channel) | Inventory | same transaction as 2 |
| 4 | Gateway settlement (`settlement` → `payout`) | Bank (net), Gateway fees; Clearing for refunds | Gateway clearing (gross captures) | settlement CSV import |
| 5 | Refund succeeded (`refund` → `succeeded`) | Refund liability / Customer advances | Gateway clearing | provider confirms refund |
| 6 | Credit note (`credit_note` → `issue`) | Sales returns, Output tax | Refund liability (if paid) or AR | return approved |
| 7 | Return to stock (`credit_note` → `stock`) | Inventory (sellable), Inventory losses (damaged) | COGS | inspection result |
| 8 | Goods receipt (`grn` → `receipt`) | Inventory | GRNI | receipt posted |
| 9 | Vendor bill (`bill` → `post`) | GRNI, Price variance, Input tax | AP | 3-way match passed (T17, T18) |
| 10 | Vendor payment (`vendor_payment` → `paid`) | AP | Bank | maker/checker approved + bank reference |
| 11 | Transfer dispatch / receive | Inventory in transit / Inventory (dest.) | Inventory (source) / Inventory in transit | two-sided transfer (T19) |
| 12 | Cycle count variance (`count` → `variance`) | Inventory losses | Inventory | variance approved (T20) |
| 13 | Opening stock (`adjustment` → `opening`) | Inventory | Opening balance equity | approved opening adjustment |
| 14 | Other stock adjustment (damage, loss, found) | Inventory losses / Inventory | Inventory / Inventory losses | approved adjustment |
| 15 | Reversal of any entry | mirror lines | mirror lines | `event_type.reversal`, original stays in the books |

## 4. Not implemented (deferred) — requires accountant input

Fixed-asset register and depreciation runs, accruals/prepayments schedules, cost centres and budgets, bank reconciliation
screen, cash-flow statement, FX revaluation, landed-cost allocation, year-end close. Accounts exist so these can be added
without changing the chart. See `REQUIREMENTS_TRACEABILITY.md` (ACC-03, ACC-04, PRI-02).
