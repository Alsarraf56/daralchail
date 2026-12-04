# UAT_RESULTS — Dar Al Chail

All results below come from runs executed on **2026-12-04** in the development container
(Linux x86_64, 4 vCPU, 15 GB RAM, PostgreSQL 16.15, Python 3.13, Django 5.2.20). Raw outputs are in `docs/evidence/`.
This is developer-run verification. **Owner UAT on real devices, by real staff, is still required** (see the checklist at the end).

## 1. Automated test suite — 95 passed, 0 failed (52 s)

| File | Tests | Covers |
|---|---|---|
| `test_inventory.py` | 7 | T01, T02, T03, T19, T20, T21, T22 |
| `test_orders_payments.py` | 16 | T04–T10, T13–T16, T46, T47, T49, T50, idempotency |
| `test_ledger_tax_pricing.py` | 19 | T11, T12, T26–T35, maker/checker, idempotent posting, discount residue |
| `test_purchasing_returns.py` | 9 | T17, T18, T23–T25, T38, T40, PO thresholds |
| `test_api_security.py` | 11 | T32, T36, T37, T39, T46 via API, MFA on staff API, ownership, no cost exposure, webhook signature, health |
| `test_imports.py` | 6 | T41 (10,000 rows), T42–T45, async import API |
| `test_ops.py` | 5 | T48, T51, worker expiry, outbox retry/dead letter, production bootstrap + first owner |
| `test_storefront.py` | 8 | AR/EN journey, search normalisation, guest checkout + sandbox payment + PDF invoice, failed payment retry, accounts, SEO/headers, XSS, legal pending |
| `test_adminpanel.py` | 14 | TOTP MFA, lockout, role menus + 403 + support reference, PO and journal maker/checker through UI, fulfilment + PII masking, export audit, settings, user deactivation, CMS schedule, reports, imports, Django admin RBAC |

Full list of the 95 test names and the run log: `docs/evidence/pytest_full_run.txt`. Concurrency tests (T01, T13, T25) use real
threads and real PostgreSQL transactions.

## 2. Static and configuration checks (`docs/evidence/static_checks.txt`)

| Check | Result |
|---|---|
| `ruff check .` (pycodestyle, pyflakes, bugbear, bandit security rules) | All checks passed |
| `pip-audit -r requirements.txt` | No known vulnerabilities found |
| `makemigrations --check` | No changes detected |
| `check --deploy` with staging-like settings | 0 errors; 2 warnings: HSTS include-subdomains and preload — left off on purpose until the owner confirms every subdomain of daralchail.com is HTTPS-only |
| Production fail-closed | starting with `DAC_ENVIRONMENT=production`, DEBUG on, sandbox payments, insecure cookies → refused with a clear message |
| `docker compose config` | valid |
| Docker image build | **not run** — no Docker daemon in this environment; CI builds the image on every push |

## 3. T52 / T53 — layout and accessibility (`docs/evidence/T52_T53_axe_wcag21aa.txt`, `docs/evidence/screenshots/`)

Tool: axe-core 4.14.1 in Chromium via Playwright, rules WCAG 2.0/2.1 A and AA (incl. colour contrast).
Pages: home, category, product, search, login, register, 404, cart, checkout, checkout-with-errors in AR and EN, plus admin login,
on desktop 1366×900 and mobile (Pixel 7) = **42 page scans**.

| Result | Value |
|---|---|
| axe violations | **0** (after fixing 2 found by the first run: search box `aria-expanded` without combobox role; logo link label not matching visible text) |
| Horizontal overflow / mobile zoom-out | **0** (the first run missed a mobile checkout zoom-out caused by fieldset min-content width; fixed, and the check now compares the layout width with the device screen width) |
| Browser console errors | 0 |
| Keyboard journey (skip link first, visible focus, add to cart by Tab+Enter, checkout submit by keyboard, focus moves to error summary, `aria-invalid` + `aria-describedby`) | 6/6 pass |
| Screen reader (NVDA / VoiceOver) | **not done** — needs a person |
| Real phones/tablets | **not done** — owner UAT |

## 4. T54 — performance (`docs/evidence/T54_*.txt`)

Server: gunicorn, 9 workers, `DJANGO_DEBUG=0`, staging settings; the load generator (`scripts/loadtest.py`) ran **on the same
4 vCPU machine**. Data: demo catalogue (112 products, 140 SKUs). Each simulated shopper: home → category → product → public API
list + detail → search → add to cart → cart; 20% also check out and pay through the sandbox.

Before tuning, home ran 171 SQL queries and category 86. Batching prices and using the stock projection for listings
reduced this to 18 and 15 (`ARCHITECTURE.md §7a`).

**Run A — 100 concurrent shoppers, realistic think time 2 s (±50%)**: 200 sessions, 30 checkouts, 1,873 requests, 0 errors.

| Endpoint | p50 ms | p95 ms | p99 ms | Target |
|---|---|---|---|---|
| Public API product list | 26 | **41** | 79 | p95 ≤ 500 ✔ |
| Public API product detail | 27 | **38** | 47 | p95 ≤ 500 ✔ |
| Home / category / product / search pages | 52 / 30 / 40 / 30 | 247 / 43 / 57 / 51 | — | — |
| Checkout submit (order + reservation + payment start) | 276 | **322** | 368 | ≤ 2 s ✔ |
| Payment capture callback | 60 | 68 | 68 | — |
| All requests | 33 | 125 | 282 | error rate < 1% ✔ (0%) |

**Run B — stress, 100 shoppers with zero think time** (≈ several hundred real shoppers): 300 sessions, 56 checkouts, 2,932
requests, 117 req/s, **0 errors**, overall p95 1.27 s; public API p95 0.78–0.86 s (above the 500 ms target under this
saturation, CPU-bound with the generator on the same 4 vCPUs). Remediation if real traffic reaches this level: more app
instances, separate DB host, listing cache.

Business refusals during both runs (minimum order 7.000 KWD, insufficient stock) are correct behaviour and are not counted as
errors. After the runs: trial balance balanced (9,536.856 = 9,536.856), inventory valuation = GL inventory (8,658.536),
0 negative stock quants, 74 confirmed + paid orders, 1 pending order (gateway page opened, never paid; the worker expires it).
**Not tested**: 20 concurrent admin users; the larger 10k-SKU catalogue under load (10k import itself is T41); production hardware.

## 5. T55 — backup and restore drill (`docs/evidence/T55_restore_drill.txt`)

Encrypted (age) `pg_dump` → checksum verified → restored into a separate database `daralchail_drill` → migrations check →
fingerprint comparison: **identical** (trial balance, per-account balances hash, stock valuation, stock quantities hash, record
counts of 12 tables). Backup 1.3 s, restore + verify 2.9 s, total 4.2 s, data loss 0 for the demo-sized DB.
`backup.sh` refuses to store an unencrypted backup (verified: exit code 2).

## 6. Defects found and fixed during this verification

| Found by | Defect | Fix |
|---|---|---|
| Load test | Listing pages and home ran 1 price query per sell unit and live stock per card (171 queries on home) | batch price resolution, stock projection for listings |
| axe | search box ARIA attribute not allowed; logo accessible name mismatch | `role="combobox"`; name from visible text |
| Screenshot review | mobile checkout rendered zoomed out (598 px layout on a 412 px screen) | `min-width:0` on fieldsets/grid items; stricter automated check |
| Doc review | admin error page used a `javascript:` link blocked by CSP; error pages did not show the support reference | real link; correlation id shown; test added |
| Doc review | no supported way to create company master data or the first owner in production (`createsuperuser` users have no role) | `bootstrap_company` and `create_owner` commands; test added |

## 7. Owner UAT checklist (to be signed by the owner)

- [ ] Browse, search (Arabic and English), add piece/pack/carton, checkout as guest and as customer on an iPhone and an Android phone
- [ ] Sandbox payment success, failure and retry; order page and PDF invoice print correctly
- [ ] Return request and refund approval
- [ ] Staff login with MFA on a phone authenticator; each role sees only its menus
- [ ] PO → approval by a second person → receipt → bill → payment
- [ ] Stock transfer and cycle count with variance approval
- [ ] Reports reviewed by the accountant (trial balance, P&L, inventory vs GL)
- [ ] Screen-reader pass (NVDA or VoiceOver) on home → product → checkout
- [ ] Legal texts, company legal data and delivery fees entered and approved
