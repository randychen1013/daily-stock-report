#!/bin/sh
# Standalone daily TW + US report builder and Gmail delivery entrypoint.
# Suitable for direct Terminal runs or macOS launchd (no IDE/CLI 5-minute limit).
set -eu
umask 077
cd "$(dirname "$0")/.."

TW_SOURCE_DIR=${TW_SOURCE_DIR:-data/local/tw-verification-source-20261113-v1}
TW_PRICES_DIR=${TW_PRICES_DIR:-data/local/tw-prices-20261113-v1}
TW_SUPPLEMENT_DIR=${TW_SUPPLEMENT_DIR:-data/local/tw-history-supplement-20261113-v1}
TW_EVENTS_DIR=${TW_EVENTS_DIR:-data/local/tw-official-events-20261114}
US_DIR=${US_DIR:-data/local/us-verification-20261112-v1}
OUTPUT_DIR=${OUTPUT_DIR:-data/local/outputs/20261114}
GMAIL_CREDENTIALS=${GMAIL_CREDENTIALS:-data/local/gmail-credentials.json}

preflight=0
send_gmail=1

while [ "$#" -gt 0 ]; do
  case "$1" in
    --preflight)
      preflight=1
      shift
      ;;
    --no-send)
      send_gmail=0
      shift
      ;;
    --output-dir)
      if [ "$#" -lt 2 ]; then
        echo "Missing path for --output-dir" >&2
        exit 2
      fi
      OUTPUT_DIR=$2
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

set -- \
  --tw-source-dir "$TW_SOURCE_DIR" \
  --tw-prices-dir "$TW_PRICES_DIR" \
  --tw-supplement-dir "$TW_SUPPLEMENT_DIR" \
  --tw-events-dir "$TW_EVENTS_DIR" \
  --us-dir "$US_DIR" \
  --output-dir "$OUTPUT_DIR"

if [ "$send_gmail" = "1" ]; then
  set -- "$@" --gmail-credentials "$GMAIL_CREDENTIALS" --send-gmail
fi
if [ "$preflight" = "1" ]; then
  set -- "$@" --preflight
fi

exec .venv/bin/python -m daily_stock_report.verification_runner "$@"
