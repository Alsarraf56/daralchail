# OPERATIONS_RUNBOOK — Dar Al Chail (NFR-03, NFR-04, ARC-02)

## 1. Processes

| Process | Command | Notes |
|---|---|---|
| Web | `gunicorn config.wsgi -b 0.0.0.0:8000 -w <2×CPU+1> --timeout 60` | stateless; scale horizontally behind a TLS load balancer |
| Worker | `python manage.py run_worker --interval 15` | run **one or more**; jobs use `SELECT … FOR UPDATE SKIP LOCKED`, safe to run in parallel |
| One-off | `python manage.py migrate`, `collectstatic`, `rebuild_projections`, `integrity_fingerprint` | migrations run before the new web version starts |

The worker runs, each cycle: outbox delivery (retry with exponential backoff, dead letter after max attempts), payment
reconciliation for pending attempts, expiry of unpaid orders, expiry of stock reservations, retry of failed gateway events and
pending refunds, queued imports. One failing step is logged and does not stop the others.

## 2. Monitoring and alerts (to wire into the chosen host)

| Signal | Source | Alert when |
|---|---|---|
| Health | `GET /api/v1/health` → `{"status","db","outbox_pending","outbox_dead"}` | non-200, or `outbox_dead > 0`, or `outbox_pending` growing 15 min |
| Logs | JSON on stdout with `correlation_id` (also returned in every error response) | level ERROR, `worker step failed` |
| Payments | orders with `needs_resolution=true`, attempts in `mismatch` (admin dashboard) | any |
| Ledger | `trial-balance.balanced=false` or `inventory-vs-gl.reconciled=false` | any (should be impossible; investigate immediately) |
| Backups | exit code of `scripts/backup.sh`; monthly drill result | failure / older than 26 h |
| Capacity | DB CPU, connections, disk; p95 latency | per host thresholds |

## 3. Routine tasks

* **Daily**: backup (see BACKUP_RESTORE.md); review dashboard: failed payments, needs-resolution orders, below-reorder items.
* **Weekly**: import gateway settlement CSV (Payments → Settlements) and resolve unmatched lines; review dead-letter outbox.
* **Monthly**: restore drill (`scripts/restore_drill.sh`), record result; close accounting period after reconciliations;
  review user access (deactivate leavers); `pip-audit`.
* **Before each release**: CI green; deploy to staging; smoke test (home, search, product, cart, sandbox checkout, admin login
  with MFA, one report); then production; keep previous image for rollback.

## 4. Release and rollback

1. Build image from a tagged commit (CI builds the image on every push).
2. Back up the database (`scripts/backup.sh`).
3. `python manage.py migrate --noinput` (migrations are additive by policy; destructive changes ship in two releases).
4. Start the new web/worker containers; check `/api/v1/health`.
5. Rollback: redeploy the previous image. If a migration must be undone, restore the pre-release backup into a new
   database and switch `DATABASE_URL` (data written after the backup must be reconciled manually — see §5).

## 5. Incident playbooks

| Incident | Action |
|---|---|
| Payment provider outage | Storefront shows payment unavailable; no order is confirmed without verified capture. Worker reconciles pending attempts when the provider returns. Never mark orders paid by hand without the provider record. |
| Webhook signature failures | Audited as `webhook.rejected`. Check secret rotation; do not disable verification. |
| Order paid after expiry / sold out | Order is flagged `needs_resolution`; staff decide re-reserve or refund (T04). |
| Courier API outage | Switch shipment to manual carrier on the same shipment (T48). |
| Stock looks wrong | Run `inventory-vs-gl` and stock report; never edit quants — use an approved adjustment or count. |
| Suspected account compromise | Deactivate user (sessions revoked immediately), review audit log by actor, rotate secrets, follow §6. |
| Database loss | Restore latest backup (BACKUP_RESTORE.md), replay settlement files and gateway reports for the gap, run `integrity_fingerprint`. |

## 6. Personal-data breach (template — owner to complete)

Incident lead: _(name, phone — pending owner)_. Technical lead: _(pending)_. Legal adviser: _(pending)_.
Steps: contain → preserve logs → assess data and customers affected → notify as required by Kuwaiti law and contracts
(e.g. payment provider) → inform affected customers → post-incident review.
