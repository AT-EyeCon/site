#!/usr/bin/env bash
# Starts the app in demo mode on a throwaway database, runs the browser accessibility test, stops the app.
set -euo pipefail
cd "$(dirname "$0")/.."
TMP=$(mktemp -d)
export INVEST_DATA=demo INVEST_DB="$TMP/e2e.db"
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8765 --log-level warning &
PID=$!
trap 'kill $PID 2>/dev/null; rm -rf "$TMP"' EXIT
for _ in $(seq 1 40); do curl -sf http://127.0.0.1:8765/api/health >/dev/null && break; sleep 0.25; done
(cd tests/e2e && [ -d node_modules ] || npm ci --silent)
node tests/e2e/a11y.test.js
