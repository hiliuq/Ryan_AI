#!/bin/sh
set -eu

PORT="${PORT:-8000}"

case "$PORT" in
  ''|*[!0-9]*)
    echo "[BOOT] Invalid PORT value; using 8000" >&2
    PORT=8000
    ;;
esac

echo "[BOOT] Starting Ryan_AI on 0.0.0.0:${PORT}"
exec python3 -m uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "$PORT"
