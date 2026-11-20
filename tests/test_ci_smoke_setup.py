"""Smoke preparation must never reuse a development or production database."""

from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/prepare_web_smoke.py"


def invoke(state, **overrides):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("DJANGO_", "STOCK_REPORT_")) and key != "APP_BUILD_REF"}
    env.update(STOCK_REPORT_STATE_DIR=str(state), STOCK_REPORT_SOURCE="demo")
    env.update(overrides)
    return subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True, timeout=20)


def test_fresh_setup_keeps_secrets_private_and_refuses_to_overwrite_existing_state(tmp_path):
    state = tmp_path / "smoke"
    first = invoke(state)
    assert first.returncode == 0, first.stderr
    credentials = state / "local-test-accounts.json"
    accounts = json.loads(credentials.read_text())
    assert len(accounts) == 2 and stat.S_IMODE(credentials.stat().st_mode) == 0o600
    assert all(password not in first.stdout + first.stderr for password in accounts.values())
    before = sha256((state / "db.sqlite3").read_bytes()).hexdigest()
    repeated = invoke(state)
    assert repeated.returncode == 2
    assert sha256((state / "db.sqlite3").read_bytes()).hexdigest() == before
    assert json.loads(credentials.read_text()) == accounts


@pytest.mark.parametrize("override", [{"DJANGO_SETTINGS_MODULE": "daily_stock_report.webapp.settings.production"}, {"STOCK_REPORT_SOURCE": "verification-daily"}])
def test_setup_refuses_deployment_or_real_data_before_creating_files(tmp_path, override):
    state = tmp_path / "forbidden"
    result = invoke(state, **override)
    assert result.returncode == 2
    assert not state.exists()


def test_synthetic_bundle_smoke_setup_generates_isolated_sqlite_bundle(tmp_path):
    state = tmp_path / "smoke-bundle"
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("DJANGO_", "STOCK_REPORT_")) and key != "APP_BUILD_REF"}
    env.update(STOCK_REPORT_STATE_DIR=str(state), STOCK_REPORT_SOURCE="verification-daily")
    res = subprocess.run(
        [sys.executable, str(SCRIPT), "--synthetic-bundle"],
        env=env, capture_output=True, text=True, timeout=25,
    )
    assert res.returncode == 0, res.stderr
    bundle_file = state / "outputs" / "daily-web-bundle.sqlite3"
    assert bundle_file.is_file() and stat.S_IMODE(bundle_file.stat().st_mode) == 0o600


def test_conftest_blocks_outbound_non_loopback_sockets():
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="Outbound network blocked"):
            sock.connect(("1.1.1.1", 80))
    finally:
        sock.close()
