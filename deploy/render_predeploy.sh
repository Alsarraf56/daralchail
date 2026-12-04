#!/usr/bin/env bash
# Runs on Render before each new version goes live: database migrations, company master data,
# and (staging only, first deploy only) the demo catalogue. Creates NO user accounts.
set -euo pipefail
python manage.py migrate --noinput
python manage.py bootstrap_company
if [ "${SEED_DEMO:-0}" = "1" ] && [ "${DAC_ENVIRONMENT:-}" != "production" ]; then
  if python manage.py shell -c "from apps.catalog.models import Product; import sys; sys.exit(0 if Product.objects.exists() else 1)"; then
    echo "demo catalogue already present: skipping seed"
  else
    python manage.py seed_demo --no-users
  fi
fi
