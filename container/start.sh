#!/bin/sh
set -eu

if [ "${RESOLVEOPS_BOOTSTRAP:-0}" = "1" ]; then
  python -m resolveops.bootstrap /app/db/init
fi

exec uvicorn resolveops.api:create_app --factory --host 0.0.0.0 \
  --port "${PORT:-8000}" --limit-concurrency 64
