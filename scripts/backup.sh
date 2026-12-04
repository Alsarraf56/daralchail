#!/usr/bin/env bash
# Database + media backup (NFR-03). Usage: DATABASE_URL=... scripts/backup.sh [output_dir]
# If BACKUP_AGE_RECIPIENT is set (an age public key), the dump and media archive are encrypted with age;
# the private key must be kept OFF the server (owner/tech custody). Without it, the script refuses unless
# BACKUP_ALLOW_PLAINTEXT=1 (local development only).
set -euo pipefail
: "${DATABASE_URL:?DATABASE_URL must be set}"
OUT="${1:-backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
MEDIA_ROOT="${MEDIA_ROOT:-media}"
mkdir -p "$OUT"; chmod 700 "$OUT"
umask 077
DUMP="$OUT/db-$STAMP.dump"
pg_dump --format=custom --no-owner --no-privileges --dbname="$DATABASE_URL" --file="$DUMP"
MEDIA="$OUT/media-$STAMP.tar.gz"
if [ -d "$MEDIA_ROOT" ]; then tar -czf "$MEDIA" -C "$MEDIA_ROOT" .; else tar -czf "$MEDIA" --files-from /dev/null; fi
if [ -n "${BACKUP_AGE_RECIPIENT:-}" ]; then
  for f in "$DUMP" "$MEDIA"; do age -r "$BACKUP_AGE_RECIPIENT" -o "$f.age" "$f" && rm -f "$f"; done
  DUMP="$DUMP.age"; MEDIA="$MEDIA.age"
elif [ "${BACKUP_ALLOW_PLAINTEXT:-0}" != "1" ]; then
  rm -f "$DUMP" "$MEDIA"; echo "refusing to keep an unencrypted backup: set BACKUP_AGE_RECIPIENT (or BACKUP_ALLOW_PLAINTEXT=1 for local dev)" >&2; exit 2
fi
( cd "$OUT" && sha256sum "$(basename "$DUMP")" "$(basename "$MEDIA")" > "manifest-$STAMP.sha256" )
echo "$DUMP"
