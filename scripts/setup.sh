#!/usr/bin/env bash
# First-time setup: create a Python venv, install backend deps, install
# frontend deps via npm.
#
# Usage: ./scripts/setup.sh

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [[ ! -d "$ROOT/venv" ]]; then
  echo "[setup] creating venv at $ROOT/venv"
  python3 -m venv "$ROOT/venv"
fi

echo "[setup] installing backend deps"
"$ROOT/venv/bin/pip" install --upgrade pip
"$ROOT/venv/bin/pip" install -r "$ROOT/backend/requirements.txt"

echo "[setup] installing frontend deps"
(cd "$ROOT/frontend" && npm install)

echo ""
echo "[setup] done. start both servers with:"
echo "    ./scripts/dev.sh"
