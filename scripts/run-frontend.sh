#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../frontend"
exec npm run dev -- -p 3000
