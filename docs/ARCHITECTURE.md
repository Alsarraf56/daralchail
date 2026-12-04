# ARCHITECTURE — Dar Al Chail / دار الچيل

Status: **Phase A–E build, development/staging only. Not approved for production.**

## 1. Environment check (performed 2026-12-04)

| Capability | Result |
|---|---|
| Python 3.13, Node 22, PostgreSQL 16, Redis 7, Docker CLI | Available |
| PyPI package registry | Reachable |
| Odoo sources (nightly.odoo.com, github.com/odoo) | **Blocked by the build environment's network policy (HTTP 403)** |
| ERPNext / Frappe sources (GitHub) | Blocked (same reason) |
| Payment providers (MyFatoorah/Tap/UPayments) | No contract, no credentials, so not contacted |

## 2. Key decision: ERP core (spec §0, ARC-01) — DEVIATION, owner decision required

The spec prefers Odoo as the system of record for accounting and inventory. Odoo could not be
installed or evaluated in this environment, so no Odoo or ERPNext fit-gap could be executed.

So that the work is not blocked, the system is built as a **Django modular monolith on PostgreSQL**
with these properties:

* All business rules (stock, reservation, pricing, tax, approvals, posting) live in **service modules**
  (`apps/*/services.py`). Views and API never write financial or stock tables directly.
* The double-entry ledger (`apps/ledger`) is an **internal posting ledger**. It enforces balance,
  immutability (PostgreSQL triggers), period locks, idempotent source keys and maker/checker.
  **It has NOT been reviewed by a Kuwaiti accountant and is not an audited accounting product.**
  It is labelled as such in the UI ("Ledger: pending accountant approval").
* Every ledger posting flows through one function, `apps.ledger.services.post_event()`, keyed by
  `unique(company, source_type, source_id, event_type, version)`. This is the **ERP adapter seam**:
  if the owner chooses Odoo/ERPNext, `post_event` becomes an outbox producer to the ERP's
  `account.move` API, and the internal ledger becomes a read projection or is retired. There is no
  scenario where two ledgers are both authoritative.

**Owner options** (see `docs/IMPLEMENTATION_PLAN.md` §Decisions):
1. Keep the internal ledger, have it reviewed by an accountant, and treat it as the book of record.
2. Run an Odoo/ERPNext fit-gap in an environment that can reach Odoo, then switch `post_event`
   and inventory valuation to the ERP through the outbox. The storefront, workflows and API stay.

## 3. Stack

| Layer | Choice | Reason |
|---|---|---|
| Language/runtime | Python 3.13 | Mature `Decimal`, supported LTS libraries |
| Web framework | Django 5.2 LTS (supported to Apr 2028) | Migrations, ORM row locks, CSRF, sessions, admin, i18n/RTL |
| API | Django REST Framework 3.x, `/api/v1/` versioned, OpenAPI file `docs/openapi.yaml` | Stable, documented |
| Database | PostgreSQL 16 | Transactions, `SELECT … FOR UPDATE`, CHECK constraints, triggers |
| Jobs | DB-backed job table plus `manage.py run_worker` (outbox, imports, expiries, reconciliation) | No extra infrastructure at launch; Redis/Celery can replace it later |
| MFA | TOTP (RFC 6238) via `pyotp` | No SMS dependency |
| PDF | ReportLab plus Arabic reshaping | Invoices and packing lists |
| Licences | MIT/BSD/Apache, plus two LGPL libraries used unmodified (psycopg, python-bidi). Full list: `LICENSES_AND_COSTS.md` | Ownership |

## 4. Module map (modular monolith)

```
apps/core        company, currency, settings (versioned), audit log, outbox, sequences, money, errors
apps/iam         users, roles, permissions, scopes, MFA, session revocation, approval thresholds, SoD
apps/catalog     categories (tree), brands, product templates, SKUs (variants), sell units (UOM), barcodes, media
apps/pricing     price lists (contract > segment > general), margin guard, coupons and redemptions
apps/tax         tax classes and treatments, dated tax rules with maker/checker, tax engine
apps/inventory   warehouses, locations, lots, append-only stock moves, quants, reservations, FEFO, transfers, counts
apps/purchasing  suppliers, bank-account maker/checker, PO, GRN, vendor bills, 3-way match, vendor payments
apps/sales       carts, orders (4 independent state machines), order lines with snapshots, invoices, credit notes
apps/payments    provider adapter, sandbox provider, attempts, webhook inbox, refunds, settlements
apps/shipping    zones, fee rules, slots, carriers (adapter plus manual fallback), shipments
apps/returns     RMA, inspection, restock/quarantine/damage, refund and credit-note path
apps/ledger      chart of accounts, fiscal periods, journal entries, posting service, reversal
apps/reports     trial balance, P&L, balance sheet, GL, aging, inventory vs GL, sales, margin, ACC-05
apps/imports     CSV/XLSX import jobs (dry run, validate, commit), formula-safe export
apps/cms         pages, versioned blocks, scheduled banners
apps/storefront  customer site (AR RTL / EN LTR)
apps/adminpanel  staff back office (dashboard, workflows, reports)
apps/api         REST API v1
```

## 5. Invariants enforced in the database (not only in code)

* `stock_quant.qty >= 0` CHECK; `stock_move` rows cannot be UPDATEd/DELETEd (trigger).
* `journal_line` debit/credit `>= 0`, exactly one side non-zero (CHECK).
* Posted `journal_entry` / lines cannot be changed or deleted (trigger). The only allowed change is
  `posted → reversed` when a reversing entry is posted.
* `audit_event` is append-only (trigger).
* Unique: SKU code per company, barcode per company, provider event id, provider payment ref,
  payment idempotency key, order idempotency key, posting source key, invoice number, order number.

## 6. Concurrency

* Reservation: `SELECT … FOR UPDATE` on the `(sku, warehouse)` stock-level row, then a conditional
  check `available >= qty`. No frontend or cache checks.
* Coupons: row lock on the coupon; `uses + reserved < max_uses`.
* Returns: row lock on the invoice line; `returned + pending + requested <= sold`.
* Number sequences: gap-free per document type via a locked sequence row.

## 7. Money and time

* All money is `Decimal` in `NUMERIC(18,3)` columns. Rounding is `ROUND_HALF_UP` to the currency's
  precision (KWD 3; precision is stored on `Currency`). Floats are rejected by `money()`.
* Stock quantities are integers in the **base unit** (piece). Sell units carry an integer factor.
* Timestamps are stored in UTC; display and business dates use `Asia/Kuwait`.

## 7a. Performance design (NFR-02)

* Listings never compute live stock per card: `Product.price_from` and `Product.in_stock` are a projection refreshed on commit
  after every stock or price change (`apps/catalog/projection.py`, `manage.py rebuild_projections`). Filters and sorts run in
  SQL with page size 24. Prices for a page of cards are resolved in **one** query (`pricing.resolve_prices`, same rule as
  `resolve_price`). Product page, cart, checkout and payment always use live stock and live prices.
* Measured: home 18 queries, category 15, search 11, `/api/v1/products` 7 (before: 171 / 86 / 82 / 74).
* Imports use `bulk_create` with deferred search indexing (10,000 rows ≈ 6 s) and run in the worker.

## 8. Security outline (detail in `SECURITY.md`)

Deny-by-default permission checks in services and API; field-level masking of cost, margin and
banking; MFA required for staff; session revocation via `session_version`; CSRF; strict CSP and
security headers; no card data stored (hosted checkout only); HMAC-verified webhooks with a
unique event id; audit log with correlation id.

## 9. What this is not

* Not connected to any real payment provider, carrier, DNS, mailbox or bank.
* Not load-tested at the NFR-02 future targets. Only the launch-scale measurements in `UAT_RESULTS.md` exist.
* Not reviewed by an accountant, lawyer or penetration tester.
