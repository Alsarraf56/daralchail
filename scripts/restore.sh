#!/usr/bin/env bash
# Restore a dump made by backup.sh into a database. NEVER point TARGET at production without an approved incident ticket.
# Usage: TARGET_DATABASE_URL=postgres://.../daralchail_restore scripts/restore.sh backups/db-....dump[.age]
# For .age files set AGE_IDENTITY_FILE to the private key file (kept off the server).
set -euo pipefail
: "${TARGET_DATABASE_URL:?TARGET_DATABASE_URL must be set}"
SRC="${1:?path to dump}"
DIR="$(dirname "$SRC")"; STAMP="$(basename "$SRC" | sed -E 's/^db-([0-9TZ]+)\..*/\1/')"
if [ -f "$DIR/manifest-$STAMP.sha256" ]; then ( cd "$DIR" && grep "$(basename "$SRC")" "manifest-$STAMP.sha256" | sha256sum -c - ); fi
if [[ "$SRC" == *.age ]]; then
  : "${AGE_IDENTITY_FILE:?AGE_IDENTITY_FILE needed to decrypt}"
  PLAIN="$(mktemp)"; trap 'rm -f "$PLAIN"' EXIT
  age -d -i "$AGE_IDENTITY_FILE" -o "$PLAIN" "$SRC"; SRC="$PLAIN"
fi
pg_restore --clean --if-exists --no-owner --no-privileges --exit-on-error --dbname="$TARGET_DATABASE_URL" "$SRC"
echo "restored into $(echo "$TARGET_DATABASE_URL" | sed -E 's#//[^@]*@#//***@#')"
