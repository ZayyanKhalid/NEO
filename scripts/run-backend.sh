#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
.venv/bin/python -m alembic -c database/alembic.ini upgrade head
# Use the language model from run-language-model.sh when it is running. Without it, the draft uses fixed wording.
port="${NEO_LLM_PORT:-8090}"
if [ -z "${NEO_LLM_PROVIDER:-}" ] && curl -s -m 2 "http://127.0.0.1:$port/v1/models" >/dev/null 2>&1; then
  export NEO_LLM_PROVIDER=openai_compatible NEO_LLM_BASE_URL="http://127.0.0.1:$port/v1" NEO_LLM_MODEL="${NEO_LLM_MODEL:-Qwen3-4B-Instruct-2507-4bit}"
  echo "Language model found on this computer: $NEO_LLM_MODEL"
fi
# Let the pretend MRI machine (run-mri-machine.sh) send scans. Only this computer can connect. Your own settings in .env come first.
if [ -z "${NEO_DICOM_PORT:-}" ] && ! grep -qs "^NEO_DICOM_PORT=" .env; then
  export NEO_DICOM_PORT=11112 NEO_DICOM_SENDERS='{"SIMULATED-MRI": "Demo Teaching Hospital"}'
fi
cd backend && exec ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
