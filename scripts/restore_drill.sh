#!/usr/bin/env bash
# T55 monthly restore drill: back up the live DB, restore into a separate drill database, compare fingerprints
# (trial balance, per-account balances, stock valuation, stock quantities, record counts), and time it.
# Usage: DATABASE_URL=... DRILL_DATABASE_URL=postgres://.../daralchail_drill scripts/restore_drill.sh
# The drill database must already exist and be disposable; it is overwritten.
set -euo pipefail
: "${DATABASE_URL:?}"; : "${DRILL_DATABASE_URL:?}"
cd "$(dirname "$0")/.."
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
T0=$(date +%s.%N)
python manage.py integrity_fingerprint > "$WORK/source.json"
if [ -z "${BACKUP_AGE_RECIPIENT:-}" ]; then age-keygen -o "$WORK/drill.key" 2>/dev/null; export BACKUP_AGE_RECIPIENT="$(age-keygen -y "$WORK/drill.key")"; export AGE_IDENTITY_FILE="$WORK/drill.key"; fi
DUMP="$(scripts/backup.sh "$WORK/backup")"
T1=$(date +%s.%N)
TARGET_DATABASE_URL="$DRILL_DATABASE_URL" scripts/restore.sh "$DUMP"
DATABASE_URL="$DRILL_DATABASE_URL" python manage.py migrate --check >/dev/null
DATABASE_URL="$DRILL_DATABASE_URL" python manage.py integrity_fingerprint > "$WORK/restored.json"
T2=$(date +%s.%N)
echo "backup size: $(du -h "$DUMP" | cut -f1) (encrypted)"
printf 'backup: %.1fs  restore+verify: %.1fs  total: %.1fs\n' "$(echo "$T1-$T0" | bc)" "$(echo "$T2-$T1" | bc)" "$(echo "$T2-$T0" | bc)"
if diff -u "$WORK/source.json" "$WORK/restored.json"; then echo "RESTORE DRILL PASSED: fingerprints identical"; cat "$WORK/restored.json"; else echo "RESTORE DRILL FAILED"; exit 1; fi
