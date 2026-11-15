#!/bin/sh
# Refresh completed daily data, publish website, and deliver configured notifications.
# --no-send publishes without sending; --no-refresh explicitly rebuilds cached data.
set -eu
umask 077
cd "$(dirname "$0")/.."
exec .venv/bin/python -m daily_stock_report.daily_update "$@"
