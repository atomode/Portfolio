#!/bin/sh
# Apply migrations, optionally load the synthetic demo dataset, then serve.
set -e
alembic upgrade head
if [ "${TPA_SEED_DEMO_DATA:-false}" = "true" ]; then
  python -m app.seed
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers
