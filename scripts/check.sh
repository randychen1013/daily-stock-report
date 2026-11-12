#!/bin/sh
# The same local gate can be called by a future CI runner.
set -eu
cd "$(dirname "$0")/.."
uv sync --locked
uv run --locked python -m pytest
uv run --locked stock-report-web check --settings=daily_stock_report.webapp.settings.test
uv run --locked stock-report-web makemigrations --check --dry-run --settings=daily_stock_report.webapp.settings.test
sh scripts/check_frontend.sh
uv build
