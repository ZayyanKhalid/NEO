#!/usr/bin/env bash
# Installs everything and creates the demo. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3.12}
command -v "$PY" >/dev/null || { echo "Python 3.12 is needed."; exit 1; }
command -v npm >/dev/null || { echo "Node.js 20 or later is needed."; exit 1; }
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/pip install -q -r requirements-dev.txt
(cd frontend && npm ci --no-audit --no-fund)
.venv/bin/python demo/seed.py
echo "Ready. Run scripts/run-backend.sh and scripts/run-frontend.sh in two terminals."
