#!/usr/bin/env bash
# Start the app on this computer only (127.0.0.1). Opens at http://127.0.0.1:8000
# Demo data:  INVEST_DATA=demo ./run.sh        Live data: ./run.sh
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; }
[ -f .env ] && set -a && . ./.env && set +a
exec .venv/bin/uvicorn app.main:app --host "${HOST:-127.0.0.1}" --port "${PORT:-8000}"
