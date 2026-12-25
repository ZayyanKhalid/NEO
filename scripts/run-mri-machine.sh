#!/usr/bin/env bash
# A pretend MRI machine that sends a public research scan to the running NEO. Optional: a case code and a scan (demo-a, demo-b or demo-c).
set -euo pipefail
cd "$(dirname "$0")/.."
exec .venv/bin/python demo/mri_machine.py "$@"
