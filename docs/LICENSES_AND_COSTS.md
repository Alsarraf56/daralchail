# LICENSES_AND_COSTS — Dar Al Chail (NFR-04)

## Ownership

Custom code in this repository was written for Dar Al Chail. Ownership, copyright assignment and the licence under which the
company holds it are set by the owner's contract with the developer (**pending owner decision** — no licence file has been
added on the company's behalf). Third-party components keep their own licences, listed below.

## Runtime dependencies (`requirements.txt`, pinned)

| Package | Version | Licence | Notes |
|---|---|---|---|
| Django | 5.2.20 | BSD-3-Clause | LTS line, security support until April 2028; plan upgrade to the next LTS before then |
| djangorestframework | 3.18.3 | BSD-3-Clause | |
| asgiref, sqlparse | 3.13.0, 0.6.1 | BSD | Django dependencies |
| psycopg, psycopg-binary | 3.3.9 | LGPL-3.0 | used as an unmodified library (dynamic linking) — no obligation on our code beyond keeping the licence notice |
| gunicorn | 27.0.1 | MIT | |
| whitenoise | 6.12.0 | MIT | |
| reportlab | 5.1.3 | BSD | PDF invoices/packing lists |
| arabic-reshaper | 3.1.0 | MIT | Arabic shaping in PDFs |
| python-bidi | 0.6.12 | LGPL | unmodified library |
| openpyxl, et_xmlfile | 3.1.5, 2.0.0 | MIT | XLSX import/export |
| pillow | 13.0.0 | MIT-CMU (HPND) | |
| PyOTP | 2.12.4 | MIT | staff MFA |
| qrcode | 8.0 | BSD | MFA enrolment QR |
| charset-normalizer, packaging | 3.5.3, 26.4 | MIT / Apache-2.0 or BSD | |

Development only (`requirements-dev.txt`): pytest, pytest-django (MIT), ruff (MIT), pip-audit (Apache-2.0).
Test tooling: axe-core 4.14 (MPL-2.0, `tools/a11y`, not shipped), Playwright (Apache-2.0, preinstalled in CI image).

## Assets

| Asset | Licence |
|---|---|
| DejaVu Sans fonts (`static/fonts`) | Bitstream Vera / DejaVu free licence — `static/fonts/DEJAVU-LICENSE.txt` |
| Logo mark, hero and category SVGs (`static/img`) | drawn for this project (placeholders until the owner supplies brand assets) |

No paid licence is required to run the code.

## Recurring costs to expect (estimates to be quoted by vendors; none contracted)

| Item | Needed for | Status |
|---|---|---|
| Hosting: 2 app instances + managed PostgreSQL 16 with PITR + object storage + backups | production | owner to choose provider |
| CDN / WAF / DDoS (e.g. Cloudflare) | NFR-01 | owner decision |
| Domain daralchail.com (GoDaddy) | existing | owned by company; DNS not changed |
| Payment provider (MyFatoorah / Tap / UPayments: KNET, cards, Apple Pay) | PAY-01 | contract pending; per-transaction fees |
| SMS / WhatsApp Business / e-mail provider | notifications | not contracted — messages are recorded, not sent |
| Courier integrations | SHP-01 | manual carrier until contracts/APIs are provided |
| Error monitoring / uptime monitoring | NFR-03 | optional SaaS |
| Penetration test, accountant review, legal review of policies | go-live gates | not done |
| Odoo/ERPNext (if adopted per ARC-01) | ERP | see ARCHITECTURE.md deviation |
