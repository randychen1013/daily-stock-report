#!/bin/sh
# The same local gate can be called by a future CI runner.
set -eu
cd "$(dirname "$0")/.."
uv sync --locked
uv run --locked python -m pytest
uv build
