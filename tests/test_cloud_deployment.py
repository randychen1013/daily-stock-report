"""TDD tests for private-cloud settings, /healthz/, and Mac-independent cloud runtime."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys

import pytest

from daily_stock_report.cloud_runtime import (
    DEFAULT_TAIPEI_SLOTS,
    ensure_cloud_layout,
    next_taipei_schedule_delay,
    write_cloud_daily_config,
)
from tests.test_web_environments import production_values


def _inspect_private_cloud(tmp_path: Path, overrides: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("DJANGO_", "STOCK_REPORT_")) and key != "APP_BUILD_REF"
    }
    values = production_values(tmp_path)
    values["DJANGO_ALLOWED_HOSTS"] = "app.example.ts.net"
    values["DJANGO_CSRF_TRUSTED_ORIGINS"] = "https://app.example.ts.net"
    if overrides:
        values.update(overrides)
    env.update(values, DJANGO_SETTINGS_MODULE="daily_stock_report.webapp.settings.private_cloud")
    code = """import django, json; django.setup()
from django.conf import settings as s
print(json.dumps({
    "debug": s.DEBUG,
    "source": s.STOCK_REPORT_SOURCE,
    "output_dir": str(s.STOCK_REPORT_OUTPUT_DIR),
    "proxy_header": s.SECURE_PROXY_SSL_HEADER,
    "use_x_fwd_host": s.USE_X_FORWARDED_HOST,
    "secure_cookie": s.SESSION_COOKIE_SECURE,
    "csrf_origins": s.CSRF_TRUSTED_ORIGINS,
}))
"""
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=15)


def test_private_cloud_settings_require_owner_opt_in_and_support_tls_proxy(tmp_path):
    # Without STOCK_REPORT_PRIVATE_OWNER_USE=1, even verification-daily stays fail-closed on demo.
    r_default = _inspect_private_cloud(
        tmp_path,
        {"STOCK_REPORT_SOURCE": "verification-daily", "STOCK_REPORT_OUTPUT_DIR": str(tmp_path / "out")},
    )
    assert r_default.returncode == 0, r_default.stderr
    assert json.loads(r_default.stdout)["source"] == "demo"

    # Relative STOCK_REPORT_OUTPUT_DIR with owner opt-in must refuse startup.
    r_rel = _inspect_private_cloud(
        tmp_path,
        {
            "STOCK_REPORT_PRIVATE_OWNER_USE": "1",
            "STOCK_REPORT_SOURCE": "verification-daily",
            "STOCK_REPORT_OUTPUT_DIR": "relative-outputs",
        },
    )
    assert r_rel.returncode != 0 and "ImproperlyConfigured" in r_rel.stderr

    # Full valid owner private cloud setup behind Caddy/Railway proxy.
    out_dir = (tmp_path / "outputs").resolve()
    r_ok = _inspect_private_cloud(
        tmp_path,
        {
            "STOCK_REPORT_PRIVATE_OWNER_USE": "1",
            "STOCK_REPORT_SOURCE": "verification-daily",
            "STOCK_REPORT_OUTPUT_DIR": str(out_dir),
            "DJANGO_BEHIND_TLS_PROXY": "1",
        },
    )
    assert r_ok.returncode == 0, r_ok.stderr
    cfg = json.loads(r_ok.stdout)
    assert cfg["debug"] is False
    assert cfg["secure_cookie"] is True
    assert cfg["source"] == "verification-daily"
    assert cfg["output_dir"] == str(out_dir)
    assert cfg["proxy_header"] == ["HTTP_X_FORWARDED_PROTO", "https"]
    assert cfg["use_x_fwd_host"] is True
    assert cfg["csrf_origins"] == ["https://app.example.ts.net"]


def test_private_cloud_production_remains_strictly_demo(tmp_path):
    # Ensure existing settings.production behavior stays untouched.
    from tests.test_web_environments import inspect_settings

    values = production_values(tmp_path)
    values.update(
        STOCK_REPORT_PRIVATE_OWNER_USE="1",
        STOCK_REPORT_SOURCE="verification-daily",
        STOCK_REPORT_OUTPUT_DIR=str(tmp_path / "outputs"),
    )
    res = inspect_settings("daily_stock_report.webapp.settings.production", values)
    assert res.returncode == 0
    assert json.loads(res.stdout)["source"] == "demo"


@pytest.mark.django_db
def test_healthz_allows_unauthenticated_probe_without_leaking_secrets(client):
    # Screener remains login-protected; /healthz/ returns minimal ok JSON.
    assert client.get("/screener/").status_code == 302
    resp = client.get("/healthz/")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert "private" in resp.headers.get("Cache-Control", "")
    assert client.post("/healthz/").status_code == 405


def test_cloud_runtime_layout_secret_persistence_and_taipei_schedule(tmp_path):
    layout = ensure_cloud_layout(tmp_path / "volume")
    for key in ("data_root", "local_root", "state_dir", "outputs_dir", "web_dir"):
        p = Path(layout[key])
        assert p.is_dir() and (p.stat().st_mode & 0o077) == 0

    secret_file = Path(layout["django_secret_file"])
    first_secret = secret_file.read_text(encoding="utf-8").strip()
    assert len(first_secret) >= 50 and stat.S_IMODE(secret_file.stat().st_mode) == 0o600
    ensure_cloud_layout(tmp_path / "volume")
    assert secret_file.read_text(encoding="utf-8").strip() == first_secret

    cfg_path = write_cloud_daily_config(layout["local_root"], layout)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert cfg["delivery_mode"] == "web_only"
    assert cfg["state_dir"] == layout["state_dir"]
    assert cfg["output_root"] == layout["outputs_dir"]

    # Reject symlinks
    link = tmp_path / "bad-link"
    link.symlink_to(tmp_path / "volume", target_is_directory=True)
    with pytest.raises(ValueError):
        ensure_cloud_layout(link)

    # 2026-11-16 15:20:00 +08:00 -> next slot is 15:30:00 +08:00 (600s)
    now1 = datetime(2026, 11, 16, 7, 20, 0, tzinfo=timezone.utc)
    next_dt, delay = next_taipei_schedule_delay(now1, slots=DEFAULT_TAIPEI_SLOTS)
    assert delay == pytest.approx(600.0)
    assert next_dt.isoformat() == "2026-11-16T15:30:00+08:00"

    # 2026-11-16 20:00:00 +08:00 -> rolls cleanly to 2026-11-17 08:30:00 +08:00
    now2 = datetime(2026, 11, 16, 12, 0, 0, tzinfo=timezone.utc)
    next_dt2, delay2 = next_taipei_schedule_delay(now2, slots=DEFAULT_TAIPEI_SLOTS)
    assert next_dt2.isoformat() == "2026-11-17T08:30:00+08:00"
    assert delay2 == pytest.approx(12.5 * 3600.0)
