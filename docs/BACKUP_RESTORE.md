# BACKUP_RESTORE — Dar Al Chail (NFR-03, T55)

Targets from the spec: **RPO 15 min, RTO 2 h**, daily encrypted backups, monthly restore drill. The RPO of 15 minutes needs
**continuous WAL archiving / point-in-time recovery from the managed PostgreSQL provider**; a daily `pg_dump` alone gives an
RPO of up to 24 h. Choose a host with PITR (owner decision, see OWNER_DECISIONS.md).

## Scripts

| Script | What it does |
|---|---|
| `scripts/backup.sh [dir]` | `pg_dump` (custom format) + media tarball, encrypted with `age` to `BACKUP_AGE_RECIPIENT`, plus a SHA-256 manifest. **Refuses to keep plaintext** unless `BACKUP_ALLOW_PLAINTEXT=1` (local dev only). Files are mode 600 in a 700 directory. |
| `scripts/restore.sh <dump>` | verifies the checksum, decrypts with `AGE_IDENTITY_FILE`, `pg_restore --clean --exit-on-error` into `TARGET_DATABASE_URL`. |
| `scripts/restore_drill.sh` | fingerprint live DB → backup → restore into a separate drill DB → `migrate --check` → fingerprint → diff → timings. |
| `python manage.py integrity_fingerprint` | JSON: trial-balance totals, hash of per-account balances, stock valuation, hash of stock quantities, record counts. |

The age **private key must not be stored on the application server**; keep it offline with the owner and technical lead.
Copy encrypted backups to separate storage (other account/region, versioning on, 30–90 days retention configurable; accounting
records kept as long as the law requires).

## Daily backup (cron on a backup host)

```bash
DATABASE_URL=... BACKUP_AGE_RECIPIENT=age1... MEDIA_ROOT=/var/lib/daralchail/media scripts/backup.sh /srv/backups/daralchail
```

## Restore (incident)

```bash
createdb daralchail_restore
```

```bash
TARGET_DATABASE_URL=postgres://.../daralchail_restore AGE_IDENTITY_FILE=/secure/key.txt scripts/restore.sh /srv/backups/daralchail/db-<stamp>.dump.age
```

Then: restore media (`age -d … | tar -xz -C $MEDIA_ROOT`), point `DATABASE_URL` to the restored DB, run
`python manage.py migrate --check` and `integrity_fingerprint`, compare trial balance with the last known report, start the
app, then reconcile the gap since the backup from gateway settlement files and courier reports.

## Drill record (T55) — actual run

Run on 2026-12-04 in the development container (PostgreSQL 16, 4 vCPU), with the demo database after the load test
(75 orders, 76 journal entries, 187 stock moves, 170 audit events):

```
db-20261204T130113Z.dump.age: OK
backup size: 684K (encrypted)
backup: 1.3s  restore+verify: 2.9s  total: 4.2s
RESTORE DRILL PASSED: fingerprints identical
trial_balance: debit 9536.856 = credit 9536.856 (balanced); stock_valuation 8658.536
```

Data loss in the drill: none (identical fingerprints). Full output: `docs/evidence/T55_restore_drill.txt`.
A production-size drill must be repeated on the real host and its time recorded against the 2-hour RTO.
