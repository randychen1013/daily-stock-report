#!/bin/sh
# Use a dedicated temporary state and port; never alter an existing app database.
set -eu
cd "$(dirname "$0")/.."
: "${STOCK_REPORT_STATE_DIR:?Provide a new temporary state directory}"
smoke_port=${STOCK_REPORT_SMOKE_PORT:-8766}
# The ordinary smoke verifies the disabled-channel path, never runtime secrets.
unset STOCK_REPORT_LINE_CHANNEL_SECRET STOCK_REPORT_LINE_BOT_USER_ID
uv run --locked python - "$smoke_port" <<'PY'
import socket,sys
port=int(sys.argv[1])
if not 1 <= port <= 65535: raise SystemExit("Invalid smoke port")
with socket.socket() as probe: probe.bind(('127.0.0.1',port))
PY
uv run --locked python scripts/prepare_web_smoke.py
.venv/bin/python -m daily_stock_report.webapp.manage runserver "127.0.0.1:$smoke_port" --noreload > "$STOCK_REPORT_STATE_DIR/server.log" 2>&1 &
web_process_pid=$!
cleanup() {
  kill "$web_process_pid" 2>/dev/null || true
  wait "$web_process_pid" 2>/dev/null || true
}
trap cleanup EXIT HUP INT TERM
uv run --locked python scripts/smoke_web.py --port "$smoke_port"
