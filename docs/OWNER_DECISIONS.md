# OWNER_DECISIONS — items that must be approved by Dar Al Chail before go-live

Nothing below has been invented or activated. Each item is shown in the system as **Pending approval** or is disabled.

| # | Decision / input needed | Why | Current state in the system |
|---|---|---|---|
| 1 | ERP core: keep the internal ledger (with accountant review) or run an Odoo/ERPNext fit-gap | ARC-01; Odoo was unreachable from the build environment | internal ledger, labelled “pending accountant approval” |
| 2 | Accountant approval of chart of accounts, posting map, inventory costing (weighted average), period close policy | ACC-01/02 | ACCOUNTING_MAP.md proposal |
| 3 | Tax: whether any VAT/excise applies, rate, effective date, legal basis, product classes | TAX-01 | Kuwait VAT **disabled** |
| 4 | Company legal data: legal name, commercial licence number, address, tax registration if any | TAX-03, STO-10 | invoices print “Pending approval” |
| 5 | Legal texts: terms of sale, privacy, returns, delivery, about/contact | STO-10 | pages marked “Pending legal approval” |
| 6 | Payment provider (MyFatoorah / Tap / UPayments), contract, methods (KNET, cards, Apple Pay), credentials in a secret manager | PAY-01 | sandbox only; production refuses to start with sandbox |
| 7 | Couriers and delivery policy: zones, fees, free-delivery threshold, minimum order (defaults 7.000 KWD minimum, 1.000/0.750/0 tiers, free ≥30 KWD) | SHP-01 | defaults editable in Settings, marked not approved for publication |
| 8 | Approval limits per role (defaults: PO ≤250 purchasing manager, ≤1000 general manager, above → owner; support refund ≤10 KWD) | RBAC-02 | defaults editable in Settings |
| 9 | Minimum margin policy (default 15%, block) | PRI-03 | editable in Settings |
| 10 | Hosting provider with managed PostgreSQL + PITR, region, budget | NFR-03/04 | **staging on Render** (owner-approved, Frankfurt, starter web + basic-256mb Postgres, `render.yaml`); production plan, backups/PITR level and budget still to confirm |
| 11 | DNS change plan for daralchail.com (keep MX/TXT), staging subdomain | NFR-04 | owner pointed `@` (A 216.24.57.1) and `www` (CNAME daralchail.onrender.com) to Render at GoDaddy; NS/other records untouched |
| 12 | Messaging provider (SMS/WhatsApp/e-mail) | notifications | messages recorded, not sent |
| 13 | Who holds the backup decryption key; breach-response contacts | NFR-03, SECURITY | placeholders |
| 14 | First real staff accounts (owner creates them; no default admin is published) | RBAC | `seed_demo` creates demo users only in non-production, passwords in a local 600 file |
| 15 | Brand assets (logo, photos) | UX-01 | **Logo approved by the owner (2026-12-04):** "Door of the Dar" mark (white arch, orange threshold and the three dots of چ on a blue tile) with the name دار الچيل / DAR AL CHAIL, blue #1F5FA8 + orange #F28C28 on navy #0F2A4A. Vector files in `static/img/brand/` (regenerate with `tools/brand/gen_logo.py`); app icons from `static/img/logo-mark.svg` (`node tools/pwa/gen_icons.js`). Product photos are still placeholders. |
| 16 | Code ownership / licence terms with the developer | NFR-04 | not set |
| 17 | Push notifications: which events (order status to customers, new-order alerts to staff, offers), opt-in wording, VAPID keys in the host's secret store | notifications | service worker handles `push`; subscription storage and sending not built |
| 18 | App-store listing (Apple App Store / Google Play): developer accounts, native features, store texts | distribution | site is an installable PWA; no store package |
