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
