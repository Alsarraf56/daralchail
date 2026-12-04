# SECURITY — Dar Al Chail (NFR-01, SEC-01, RBAC-01/02)

Basis: OWASP ASVS 4.0 level 2 as a checklist (not a formal certification). An independent penetration test is
**required before go-live** and has not been done.

## Implemented controls

| Area | Control | Evidence |
|---|---|---|
| Secrets | Only `.env.example` in the repo; `.env`, `.demo_credentials` git-ignored; settings refuse to start without `DJANGO_SECRET_KEY` outside DEBUG; production refuses DEBUG, sandbox payments, MFA off or insecure cookies (fail closed). Docker image is built without secrets. | `config/settings.py`, Dockerfile |
| Staff auth | Password policy (min 10, common/numeric/similarity checks), PBKDF2; lockout after 5 failures in 15 min (counted from audit log); **TOTP MFA mandatory** for every staff URL (`/admin-panel/`, `/django-admin/`, `/api/v1/admin/`); session rotation on login; session revocation on deactivation or role change (`session_version`) | `test_login_mfa_enrol_and_verify`, `test_login_lockout_after_failures`, T39, `test_staff_api_requires_mfa` |
| Customers | Separate storefront login; staff cannot log in through the storefront; guest orders reachable only by owner token/session | `test_register_login_account_orders`, `test_customer_cannot_see_other_customers_orders` |
| Authorisation | Deny by default; permission check in the service layer for every action (UI, API, Django admin share the same services); row scopes (customer, delivery agent, supplier) in queries; out-of-scope records → 404; field-level masking of cost/margin (`field.cost.view`, `field.margin.view`) and PII (`field.pii.view`) incl. exports | T36, T37, `test_order_fulfilment_through_ui_and_pii_mask`, `test_public_api_never_exposes_cost` |
| Separation of duties | conflicting role pairs refused without audited override; maker ≠ checker on PO, journal, bank-account change, tax rule, margin exception, refund, count variance, period reopen | ROLE_MATRIX.md, T38, T40 |
| Input / output | Django ORM only (no string SQL); template auto-escaping; autocomplete renders with `textContent`; CSRF on all forms; strict CSP `default-src 'self'` without inline scripts on the storefront and admin panel; `X-Frame-Options: DENY`, `nosniff`, Referrer-Policy, Permissions-Policy, COOP; HSTS configurable | `test_xss_in_search_is_escaped`, `test_seo_robots_sitemap_404_and_security_headers` |
| Prices & money | Server computes every price, discount, tax, delivery fee and total; client prices ignored; hidden/unpublished SKUs refused; Decimal 3 dp; no floats | T46 |
| Payments | Hosted payment page only; **PAN/CVV never touch or are stored by the system** (no fields exist); webhooks verified by HMAC signature, amount and currency; idempotent and order-independent; reconciliation job for customers who never return | T05–T09 |
| Files | Imports: size limit 20 MB, 100k rows, CSV/XLSX/ZIP only, executable content and zip path traversal refused; formula injection neutralised in exports | T44, T45 |
| Audit | Append-only `AuditEvent` with actor, time, company, object, action, before/after, reason, outcome, IP, correlation id; covers logins (incl. failures), denials, prices, taxes, imports, exports, journals, payments, webhooks, settings, role changes | T08, `test_list_search_filter_export_audited` |
| Rate limits | DRF throttles (anon 120/min, user 600/min, configurable); login lockout. **WAF/DDoS protection must be provided by the hosting edge (e.g. Cloudflare) — not in code.** | — |
| Dependencies | Pinned `requirements.txt`; `pip-audit` in CI (0 known vulnerabilities on 2026-12-04); `ruff` with bandit rules (S) | CI workflow |
| Privacy | Marketing consent stored separately from order consent; data export/deletion requests are recorded and queued to staff (legal retention of accounting records applies); robots `Disallow: /` and `noindex` outside production | `account_data_request` |

## Not done / owner or hosting responsibilities

* Penetration test and ASVS review by an independent party.
* Encryption at rest: provided by managed PostgreSQL / disk encryption at the host (to be confirmed with the hosting choice).
  Backups are encrypted with `age` by `scripts/backup.sh` (refuses to store plaintext).
* Antivirus scanning of uploaded images/documents (ClamAV or provider service) — not installed.
* Secret manager (e.g. cloud secret store) for production instead of an `.env` file.
* Breach-response contacts and notification procedure: template in OPERATIONS_RUNBOOK §6, names to be filled by the owner.
* Argon2 password hashing (needs `argon2-cffi`, to be approved as a dependency).

## Reporting a vulnerability

Send details privately to the technical owner (address to be set by the owner). Do not open public issues for security bugs.
