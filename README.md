# Dar Al Chail | دار الچيل

E-commerce storefront (Arabic RTL / English LTR) with back office: catalogue, pricing, stock, purchasing, orders, payments
(sandbox), shipping, returns, double-entry ledger, configurable tax (Kuwait VAT **disabled** by default), reports, CMS and a
REST API, built to `docs/SPEC_v1.md`.

> **Status: development / staging build. Not approved for production.** No real payment, courier, messaging, DNS or bank
> connection exists. Items awaiting owner approval are listed in `docs/OWNER_DECISIONS.md`.

## Documentation

| Topic | File |
|---|---|
| Architecture and the ERP deviation | `docs/ARCHITECTURE.md` |
| Plan, next phases, 5-year maintenance | `docs/IMPLEMENTATION_PLAN.md` |
| Requirement-by-requirement status (all IDs, T01–T60) | `docs/REQUIREMENTS_TRACEABILITY.md` |
| Test and acceptance results (actual runs) | `docs/UAT_RESULTS.md`, `docs/evidence/` |
| Data model + ERD, API, roles (generated from code) | `docs/DATA_MODEL.md`, `docs/openapi.yaml`, `docs/ROLE_MATRIX.md` |
| Accounting, tax, reports | `docs/ACCOUNTING_MAP.md`, `docs/TAX_RULES.md`, `docs/REPORT_CATALOG.md` |
| Security, operations, backup/restore | `docs/SECURITY.md`, `docs/OPERATIONS_RUNBOOK.md`, `docs/BACKUP_RESTORE.md` |
| User guides | `docs/USER_GUIDE_AR.md`, `docs/USER_GUIDE_EN.md` |
| Owner decisions, limitations, licences and costs | `docs/OWNER_DECISIONS.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/LICENSES_AND_COSTS.md` |
| Import templates (CSV/XLSX) | `docs/templates/` |

## Run locally (Linux/macOS)

Requirements: Python 3.13, PostgreSQL 16. Optional: Node 22 + Playwright for the accessibility scan.

```bash
python3.13 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
```

Create a database and a role for it (choose your own password):

```bash
sudo -u postgres psql -c "CREATE ROLE dac LOGIN CREATEDB PASSWORD 'choose-a-local-password'" -c "CREATE DATABASE daralchail OWNER dac"
```

Copy the environment template and fill it in (`DJANGO_DEBUG=1`, a random `DJANGO_SECRET_KEY`, your `DATABASE_URL`):

```bash
cp .env.example .env && chmod 600 .env
```

```bash
python manage.py migrate
```

```bash
python manage.py bootstrap_company
```

Optional demo data (refuses to run when `DAC_ENVIRONMENT=production`; demo staff passwords are random and written only to
`.demo_credentials`, mode 600, git-ignored):

```bash
python manage.py seed_demo
```

```bash
python manage.py runserver
```

```bash
python manage.py run_worker --interval 15
```

Open `http://localhost:8000/ar/` (store), `/admin-panel/` (staff, MFA enrolment on first login), `/api/v1/health`.

## Tests and checks

```bash
python -m pytest tests -p no:cacheprovider
```

```bash
ruff check . && pip-audit -r requirements.txt && python manage.py makemigrations --check --dry-run
```

Load test (against a running non-production server started with `THROTTLE_ANON=100000/min`):

```bash
python scripts/loadtest.py --base http://127.0.0.1:8010 --users 100 --rounds 2 --checkout-share 0.2 --think 2
```

Accessibility + screenshots:

```bash
(cd tools/a11y && npm ci) && node tools/a11y/axe_scan.js http://127.0.0.1:8010 docs/evidence/screenshots
```

Regenerate the generated docs after model, permission or route changes:

```bash
python scripts/gen_docs.py
```

## Run with Docker (staging-like)

```bash
cp .env.example .env
```

Edit `.env` (`DJANGO_DEBUG=0`, `DAC_ENVIRONMENT=staging`, secret key, allowed hosts), then:

```bash
POSTGRES_PASSWORD='choose-a-strong-password' docker compose up --build
```

## Deploy to production (outline — only after the owner approves the go-live gates)

1. Provision managed PostgreSQL 16 **with point-in-time recovery**, two or more app instances behind HTTPS, object storage for
   media, and a WAF/CDN. Store secrets in the host's secret manager, not in files.
2. Set `DAC_ENVIRONMENT=production`, `DJANGO_DEBUG=0`, `SECURE_COOKIES=1`, `SECURE_SSL_REDIRECT=1`, `SECURE_HSTS_SECONDS`
   (start low), `MFA_REQUIRED_FOR_STAFF=1`, payment keys for the contracted gateway (see Control panel → Payment methods). The app **refuses to start** if any of these
   is unsafe.
3. Build the image from a tagged commit (`docker build`), run `python manage.py migrate`, start web and worker.
4. On the server: `python manage.py bootstrap_company` (company, roles, chart of accounts, tax classes — idempotent, no tax
   switched on), then `python manage.py create_owner --username <name>` (password typed interactively, or
   `--password-stdin` from a secret manager; refused once an owner exists). No default admin account exists. Sign in at
   `/admin-panel/`, enrol MFA, then invite staff from Users and enter master data (warehouses, zones, carriers, prices).
   Do not use `createsuperuser`: such a user has no company or role and is denied everything by design.
5. Deploy to a staging subdomain first. Change DNS for daralchail.com only with an approved plan that keeps existing MX/TXT
   records.
6. Schedule `scripts/backup.sh` daily and `scripts/restore_drill.sh` monthly (`docs/BACKUP_RESTORE.md`). Wire
   `/api/v1/health` and logs into monitoring (`docs/OPERATIONS_RUNBOOK.md`).

## Restore

See `docs/BACKUP_RESTORE.md`: `scripts/restore.sh` into a new database, then `python manage.py integrity_fingerprint`
to compare trial balance, stock valuation and record counts.

## Repository layout

```
apps/          Django apps (one per business module; rules live in services.py)
config/        settings, URLs, WSGI
templates/     storefront (store/) and admin panel (admin/) templates
static/        CSS, JS, images, fonts
tests/         pytest suite (unit, integration, acceptance T01–T51)
scripts/       backup, restore, restore drill, load test, docs generator
tools/a11y/    axe-core accessibility scan (Node)
docs/          specification and all deliverable documents
```
