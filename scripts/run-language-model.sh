#!/usr/bin/env bash
# Optional, Apple silicon only. Runs a small language model on this computer to word the draft. It listens to this computer only and never goes online.
# NEO_LLM_DIR holds the model folder, NEO_LLM_ENV a Python environment with mlx-lm. See docs/10-deployment.md.
set -euo pipefail
cd "$(dirname "$0")/.."
dir="${NEO_LLM_DIR:-../neo-language-model}"; env="$(cd "${NEO_LLM_ENV:-../neo-tools/env}" && pwd)"
cd "$dir"
mkdir -p .cache
export HF_HUB_CACHE="$PWD/.cache" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
exec "$env/bin/python" -m mlx_lm server --model "${NEO_LLM_MODEL:-Qwen3-4B-Instruct-2507-4bit}" --host 127.0.0.1 --allowed-origins http://127.0.0.1:8000 --port "${NEO_LLM_PORT:-8090}"
