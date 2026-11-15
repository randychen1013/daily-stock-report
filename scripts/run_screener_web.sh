#!/bin/sh
# One-command loopback launcher for Daily Stock Report Quick Screener & Chart Cockpit.
set -eu
umask 077
cd "$(dirname "$0")/.."

PORT=${PORT:-8000}
OUTPUT_DIR=${STOCK_REPORT_OUTPUT_DIR:-data/local/outputs}
STATE_DIR=${STOCK_REPORT_STATE_DIR:-data/local/web-development}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --port)
      [ "$#" -lt 2 ] && { echo "Missing value for --port" >&2; exit 2; }
      PORT=$2
      shift 2
      ;;
    --output-dir)
      [ "$#" -lt 2 ] && { echo "Missing value for --output-dir" >&2; exit 2; }
      OUTPUT_DIR=$2
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

case "$PORT" in
  ''|*[!0-9]*)
    echo "Invalid port number: $PORT" >&2
    exit 2
    ;;
esac
if [ "$PORT" -lt 1024 ] || [ "$PORT" -gt 65535 ]; then
  echo "Port must be between 1024 and 65535: $PORT" >&2
  exit 2
fi

export DJANGO_SETTINGS_MODULE=daily_stock_report.webapp.settings.dev
export STOCK_REPORT_SOURCE=verification-daily
export STOCK_REPORT_OUTPUT_DIR="$OUTPUT_DIR"
export STOCK_REPORT_STATE_DIR="$STATE_DIR"

.venv/bin/stock-report-web migrate --noinput >/dev/null

.venv/bin/python - <<'PY'
import os
from pathlib import Path
import secrets

import django

django.setup()
from django.conf import settings
from django.contrib.auth import get_user_model

User = get_user_model()
if User.objects.count() == 0:
    username = "member"
    password = secrets.token_urlsafe(18)
    User.objects.create_user(username=username, password=password)
    login_file = Path(settings.STATE_DIR) / "local-login.txt"
    if not login_file.is_symlink():
        fd = os.open(login_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(f"username={username}\npassword={password}\n")
    print(f"Created initial local member '{username}'. Credentials stored in: {login_file}")
PY

echo "Starting Daily Stock Report Quick Screener at http://127.0.0.1:${PORT}/screener/"
exec .venv/bin/stock-report-web runserver "127.0.0.1:${PORT}"
