#!/usr/bin/env bash
# Runs on Render before each new version goes live: database migrations, company master data,
# and (staging only, first deploy only) the demo catalogue. Creates NO user accounts.
set -euo pipefail
python manage.py migrate --noinput
python manage.py bootstrap_company
python manage.py load_kuwait_areas  # adds missing areas only; never changes existing zones or fees
if [ "${SEED_DEMO:-0}" = "1" ] && [ "${DAC_ENVIRONMENT:-}" != "production" ]; then
  if python manage.py shell -c "from apps.catalog.models import Product; import sys; sys.exit(0 if Product.objects.exists() else 1)"; then
    echo "demo catalogue already present: skipping seed"
    # Earlier deploys loaded the catalogue without stock (no users to make and approve the opening adjustment).
    if python manage.py shell -c "from apps.inventory.models import StockMove; import sys; sys.exit(1 if StockMove.objects.exists() else 0)"; then
      python manage.py seed_demo --stock-only
    fi
  else
    python manage.py seed_demo --no-users
  fi
fi
