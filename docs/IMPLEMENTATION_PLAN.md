# IMPLEMENTATION_PLAN — Dar Al Chail

## Phases delivered in this build (development/staging)

| Phase | Scope | Gate (all passed) |
|---|---|---|
| A. Foundation | settings, money, errors, audit, outbox, sequences, IAM (roles, permissions, SoD, MFA, session revocation), CoA, tax engine | unit tests for money/tax/ledger, T26–T33 |
| B. Catalogue & stock | categories, products, SKUs, sell units, barcodes, price lists, margin guard, warehouses, moves, reservations, lots/FEFO, transfers, counts | T01–T03, T11, T19–T22 |
| C. Orders & payments | cart/quote, orders, payment adapter + sandbox, webhooks, reconciliation, refunds, settlements, shipping, invoices, returns | T04–T10, T12–T18, T23–T25, T46–T50 |
| D. Interfaces | storefront AR/EN, admin panel with MFA, REST API v1, Django admin for master data, imports, reports, CMS | storefront/admin/API/import tests, T36–T45, T51 |
| E. Operations | Docker, compose, CI, worker, backups + restore drill, load test, accessibility scan, docs | T52–T55 (see UAT_RESULTS) |

## Next phases (proposed; each needs owner approval before starting)

| Phase | Content | Depends on |
|---|---|---|
| F. Go-live gates | accountant review of CoA/postings; lawyer-approved policies; company legal data; payment provider contract + adapter + sandbox certification; courier contract; hosting with PITR; pen test; real-device UAT and screen-reader test; staging on a subdomain; DNS change plan keeping MX/TXT | OWNER_DECISIONS.md |
| G. Launch hardening | WAF/CDN, monitoring/alerts wiring, e-mail/SMS/WhatsApp provider for notifications, AV scanning of uploads, secret manager | hosting choice |
| H. P0 gaps | favourites, address book, reorder, manual order form + payment link, PR/RFQ, supplier returns, landed costs, aging/turnover reports, cash flow, bank reconciliation, drag/drop CMS ordering | F |
| I. P1 | B2B credit sales (T56), subscriptions/bundles (T57), loyalty (T58), CRM segments, supplier portal uploads, HR (via ERP) | H |
| J. P2 | second company/country (T59), AI assistant with read-only scoped tools (T60) | I |

## Five-year maintainability plan

* Django 5.2 LTS until April 2028 → upgrade to the next LTS in 2027 on staging first; Python 3.13 until 2029.
* PostgreSQL 16 supported until Nov 2028 → upgrade with `pg_upgrade` or managed-service upgrade, after a restore drill.
* All business rules live in `apps/*/services.py`; UI, API and admin are thin. New channels (mobile app, POS) reuse the API.
* Every table is company-scoped, so a second company/country is configuration plus tests, not a rewrite.
* The ledger is reached only through `post_event`, so moving to Odoo/ERPNext later is an adapter, not a rewrite.
* Scale path (measure first): more web instances → read replica for reports → Redis cache for listings → search engine
  (OpenSearch/Meilisearch) when the SQL search slows beyond ~100k SKUs → CDN for media.
* Re-run the load test (`scripts/loadtest.py`) and restore drill before each expansion; record hardware and results.
* No claim of maintenance-free operation: monthly dependency audit, quarterly upgrade window.
