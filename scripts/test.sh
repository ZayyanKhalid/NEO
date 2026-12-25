#!/usr/bin/env bash
# Backend suites run side by side, each with its own throwaway data folder.
set -uo pipefail
cd "$(dirname "$0")/.."
.venv/bin/ruff check . || exit 1
logs=$(mktemp -d); pids=(); names=(imaging security findings workflow models connect)
for t in "${names[@]}"; do .venv/bin/python -m pytest -q "backend/tests/test_$t.py" >"$logs/$t" 2>&1 & pids+=($!); done
fail=0
for i in "${!names[@]}"; do wait "${pids[$i]}" || fail=1; echo "== ${names[$i]}"; tail -4 "$logs/${names[$i]}"; done
exit $fail
