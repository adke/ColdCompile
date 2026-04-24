#!/usr/bin/env bash
# Run the FastAPI backend and the Next.js frontend side-by-side.
#
# Usage: ./scripts/dev.sh
#
# Override backend port:  BACKEND_PORT=8001 ./scripts/dev.sh
# Override backend URL:   BACKEND_URL=http://localhost:8001 ./scripts/dev.sh

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND_PORT="${BACKEND_PORT:-8000}"
export BACKEND_URL="${BACKEND_URL:-http://localhost:${BACKEND_PORT}}"

# Turbopack + Next.js 16 opens thousands of file descriptors. macOS's default
# soft limit is 256, which causes `EMFILE: too many open files` in the watcher
# and leaves routes uncompiled (every page 404s). Bump to 8192.
if [[ "$(ulimit -n)" -lt 8192 ]]; then
  ulimit -n 8192 || true
fi

PYTHON="${PYTHON:-$ROOT/venv/bin/python}"
if [[ ! -x "$PYTHON" ]]; then
  PYTHON="python3"
fi

cleanup() {
  pids=""
  [[ -n "${BACK_PID:-}" ]] && pids="$pids $BACK_PID"
  [[ -n "${FRONT_PID:-}" ]] && pids="$pids $FRONT_PID"
  [[ -n "$pids" ]] && kill $pids 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[dev] backend  -> http://localhost:${BACKEND_PORT}"
echo "[dev] frontend -> http://localhost:3000 (proxies /api/* to ${BACKEND_URL})"

(
  cd "$ROOT"
  "$PYTHON" -m uvicorn backend.app.main:app --reload --port "$BACKEND_PORT"
) &
BACK_PID=$!

(
  cd "$ROOT/frontend"
  npm run dev
) &
FRONT_PID=$!

wait
