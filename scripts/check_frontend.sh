#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
node_version=$(cat .node-version)
case "$node_version" in *[!0-9.]*|'') printf '%s\n' 'Invalid pinned Node version' >&2; exit 2;; esac
if command -v node >/dev/null 2>&1 && [ "$(node --version)" = "v$node_version" ]; then
  node_runner=$(command -v node)
elif [ -x ".local-tools/node-v$node_version/bin/node" ]; then
  node_runner=".local-tools/node-v$node_version/bin/node"
else
  printf 'Node %s is required for frontend checks.\n' "$node_version" >&2
  exit 1
fi
"$node_runner" --check src/daily_stock_report/webapp/static/webapp/chart.mjs
"$node_runner" --check src/daily_stock_report/webapp/static/webapp/chart-model.mjs
"$node_runner" --check src/daily_stock_report/webapp/static/webapp/chart-renderer.mjs
"$node_runner" --check src/daily_stock_report/webapp/static/webapp/screener.mjs
"$node_runner" --check scripts/verification-workbook/model.mjs
"$node_runner" --check scripts/verification-workbook/render.mjs
"$node_runner" --test tests/chart_model.test.mjs tests/verification_workbook.test.mjs tests/verification_mvp_workbook.test.mjs
