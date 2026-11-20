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
    resolve_cloud_runtime_env,
    sync_cloud_daily_config,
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

    # 2026-11-16 20:00:00 +08:00 -> rolls cleanly to 2026-11-17 09:30:00 +08:00 (after winter US EOD 20:15 EST = 09:15+08)
    now2 = datetime(2026, 11, 16, 12, 0, 0, tzinfo=timezone.utc)
    next_dt2, delay2 = next_taipei_schedule_delay(now2, slots=DEFAULT_TAIPEI_SLOTS)
    assert next_dt2.isoformat() == "2026-11-17T09:30:00+08:00"
    assert delay2 == pytest.approx(13.5 * 3600.0)
    from daily_stock_report.market_data.daily_sync import latest_available_us_session
    assert latest_available_us_session(next_dt2).isoformat() == "2026-11-16"


def test_resolve_cloud_runtime_env_maps_railway_and_allows_healthcheck_host(tmp_path):
    layout = ensure_cloud_layout(tmp_path / "volume")
    env = resolve_cloud_runtime_env(
        {
            "RAILWAY_GIT_COMMIT_SHA": "A1B2C3D4E5F607",
            "RAILWAY_PUBLIC_DOMAIN": "stock-app.up.railway.app",
            "DJANGO_ALLOWED_HOSTS": "custom.example.com",
            "DJANGO_CSRF_TRUSTED_ORIGINS": "https://custom.example.com",
        },
        layout,
    )
    assert env["APP_BUILD_REF"] == "a1b2c3d4e5f607"
    assert env["DJANGO_SECRET_KEY"] == Path(layout["django_secret_file"]).read_text(encoding="utf-8").strip()
    allowed = env["DJANGO_ALLOWED_HOSTS"].split(",")
    assert {"127.0.0.1", "localhost", "healthcheck.railway.app", "stock-app.up.railway.app", "custom.example.com"} <= set(allowed)
    origins = env["DJANGO_CSRF_TRUSTED_ORIGINS"].split(",")
    assert origins == ["https://custom.example.com", "https://stock-app.up.railway.app"]

    fallback_env = resolve_cloud_runtime_env({"RAILWAY_GIT_COMMIT_SHA": "not-a-sha"}, layout)
    assert fallback_env["APP_BUILD_REF"] == "0000000"

    # End-to-end check: Railway healthcheck host hits /healthz/ -> 200 ok under private_cloud settings
    probe = _inspect_private_cloud(
        tmp_path,
        {
            "STOCK_REPORT_PRIVATE_OWNER_USE": "1",
            "STOCK_REPORT_SOURCE": "verification-daily",
            "STOCK_REPORT_OUTPUT_DIR": str((tmp_path / "outputs").resolve()),
            "DJANGO_BEHIND_TLS_PROXY": "1",
            "DJANGO_ALLOWED_HOSTS": env["DJANGO_ALLOWED_HOSTS"],
            "DJANGO_CSRF_TRUSTED_ORIGINS": env["DJANGO_CSRF_TRUSTED_ORIGINS"],
            "APP_BUILD_REF": env["APP_BUILD_REF"],
        },
    )
    assert probe.returncode == 0, probe.stderr

    check_env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("DJANGO_", "STOCK_REPORT_")) and key != "APP_BUILD_REF"
    }
    check_env.update(
        {
            **production_values(tmp_path),
            "DJANGO_SETTINGS_MODULE": "daily_stock_report.webapp.settings.private_cloud",
            "DJANGO_BEHIND_TLS_PROXY": "1",
            "DJANGO_ALLOWED_HOSTS": env["DJANGO_ALLOWED_HOSTS"],
            "DJANGO_CSRF_TRUSTED_ORIGINS": env["DJANGO_CSRF_TRUSTED_ORIGINS"],
            "APP_BUILD_REF": env["APP_BUILD_REF"],
            "STOCK_REPORT_PRIVATE_OWNER_USE": "1",
            "STOCK_REPORT_SOURCE": "demo",
        }
    )
    resp = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import django; django.setup(); "
                "from django.core.management import call_command; "
                "call_command('migrate', verbosity=0); "
                "from django.test import Client; "
                "c = Client(); "
                "h = c.get('/healthz/', HTTP_HOST='healthcheck.railway.app', HTTP_X_FORWARDED_PROTO='https'); "
                "s = c.get('/screener/', HTTP_HOST='healthcheck.railway.app', HTTP_X_FORWARDED_PROTO='https'); "
                "assert h.status_code == 200 and h.json() == {'status': 'ok'}, (h.status_code, h.content); "
                "assert s.status_code == 302, s.status_code; "
                "print('ok')"
            ),
        ],
        env=check_env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert resp.returncode == 0, resp.stderr


def test_sync_cloud_daily_config_discovers_fast_sources_and_heals_stale_paths(tmp_path):
    layout = ensure_cloud_layout(tmp_path / "volume")
    local_root = Path(layout["local_root"])
    daily_sources = Path(layout["sync_root"])
    for rel in (
        "tw-prices-20261113-v1",
        "tw-history-supplement-20261113-v1",
        "tw-official-events-20261114",
        "daily-sources/US-2026-11-13",
        "daily-sources/US-ETF-2026-11-13",
        "daily-sources/TW-EXTRAS-2026-11-16",
        "daily-sources/TW-2026-11-16-fast/source",
        "daily-sources/TW-2026-11-16-fast/daily",
    ):
        (local_root / rel).mkdir(parents=True, exist_ok=True, mode=0o700)

    # Simulate stale Mac-origin daily-update.json and current-sources.json uploaded into /data/local/
    stale_cfg = local_root / "daily-update.json"
    stale_cfg.write_text(
        json.dumps(
            {
                "schema": "daily-update-v1",
                "delivery_mode": "web_only",
                "sources": {
                    "tw_source_dir": "/Users/mac/stale/tw-source",
                    "tw_prices_dir": "/Users/mac/stale/tw-prices",
                    "us_dir": "/Users/mac/stale/us",
                },
            }
        ),
        encoding="utf-8",
    )
    stale_cfg.chmod(0o600)
    pointer = Path(layout["state_dir"]) / "current-sources.json"
    pointer.write_text(
        json.dumps(
            {
                "schema": "daily-current-sources-v1",
                "sources": {
                    "tw_source_dir": "/Users/mac/stale/tw-source",
                    "tw_prices_dir": "/Users/mac/stale/tw-prices",
                    "us_dir": "/Users/mac/stale/us",
                },
            }
        ),
        encoding="utf-8",
    )
    pointer.chmod(0o600)

    cfg_path = sync_cloud_daily_config(local_root, layout)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert cfg["prune_old_run_bundles"] is True
    assert cfg["sources"]["tw_source_dir"] == str((daily_sources / "TW-2026-11-16-fast/source").resolve())
    assert cfg["sources"]["tw_daily_dir"] == str((daily_sources / "TW-2026-11-16-fast/daily").resolve())
    assert cfg["sources"]["tw_extras_dir"] == str((daily_sources / "TW-EXTRAS-2026-11-16").resolve())
    assert cfg["sources"]["us_dir"] == str((daily_sources / "US-2026-11-13").resolve())
    assert cfg["sources"]["us_etf_dir"] == str((daily_sources / "US-ETF-2026-11-13").resolve())
    assert not pointer.exists()


def test_cloud_sync_preserves_unreadable_current_pointer_and_upgrades_marker(tmp_path, monkeypatch):
    import daily_stock_report.cloud_runtime as runtime
    layout = ensure_cloud_layout(tmp_path / 'volume')
    root = Path(layout['local_root'])
    sources = {name: str(root / name) for name in ('tw_source_dir', 'tw_prices_dir', 'us_dir')}
    for value in sources.values():
        Path(value).mkdir(mode=0o700)
    config_path = write_cloud_daily_config(root, layout, existing_sources=sources)
    config = json.loads(config_path.read_text())
    config.pop('cloud_import_root')
    config['operator_note'] = 'keep-this-setting'
    runtime.save_private_json(config_path, config, replace=True)
    pointer = Path(layout['state_dir']) / 'current-sources.json'
    runtime.save_private_json(pointer, {'schema': 'daily-current-sources-v1', 'sources': sources})
    original = pointer.read_bytes()
    load = runtime.load_private
    def unreadable(path):
        if Path(path) == pointer:
            raise ValueError('Acquisition file is not private')
        return load(path)
    monkeypatch.setattr(runtime, 'load_private', unreadable)
    sync_cloud_daily_config(root, layout)
    updated = json.loads(config_path.read_text())
    assert updated['cloud_import_root'] == str(root)
    assert updated['operator_note'] == 'keep-this-setting' and updated['sources'] == sources
    assert pointer.read_bytes() == original


def test_seed_discovery_does_not_hide_source_symlinks(tmp_path):
    layout = ensure_cloud_layout(tmp_path / 'volume')
    root = Path(layout['local_root'])
    outside = tmp_path / 'outside'
    outside.mkdir()
    alias = root / 'tw-prices-20261113-v1'
    alias.symlink_to(outside, target_is_directory=True)
    path = write_cloud_daily_config(root, layout)
    assert json.loads(path.read_text())['sources']['tw_prices_dir'] == str(alias)


def test_private_cloud_serves_verification_bundle_when_debug_is_false_and_production_stays_disabled(tmp_path):
    from tests.test_screener_web import _write_test_bundle

    outputs_dir = (tmp_path / "outputs").resolve()
    _write_test_bundle(outputs_dir)

    base_clean = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("DJANGO_", "STOCK_REPORT_")) and key != "APP_BUILD_REF"
    }
    base_vals = {
        **production_values(tmp_path),
        "DJANGO_ALLOWED_HOSTS": "app.example.ts.net",
        "DJANGO_CSRF_TRUSTED_ORIGINS": "https://app.example.ts.net",
        "DJANGO_BEHIND_TLS_PROXY": "1",
        "STOCK_REPORT_PRIVATE_OWNER_USE": "1",
        "STOCK_REPORT_SOURCE": "verification-daily",
        "STOCK_REPORT_OUTPUT_DIR": str(outputs_dir),
    }

    cloud_env = {**base_clean, **base_vals, "DJANGO_SETTINGS_MODULE": "daily_stock_report.webapp.settings.private_cloud"}
    res = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import django; django.setup(); "
                "from django.conf import settings as s; "
                "assert s.DEBUG is False and s.PRIVATE_OWNER_USE is True; "
                "from daily_stock_report.webapp.chart_source import bundle_mode_enabled; "
                "assert bundle_mode_enabled() is True, 'bundle_mode_enabled must be True in private_cloud'; "
                "from django.core.management import call_command; call_command('migrate', verbosity=0); "
                "from django.contrib.auth import get_user_model; "
                "u = get_user_model().objects.create_user(username='owner-cloud', password='LongStrongTestPass!99'); "
                "from django.test import Client; c = Client(); c.force_login(u, backend='django.contrib.auth.backends.ModelBackend'); "
                "hdrs = {'HTTP_HOST': 'app.example.ts.net', 'HTTP_X_FORWARDED_PROTO': 'https'}; "
                "r1 = c.get('/screener/?market=TW', **hdrs); assert r1.status_code == 200, r1.status_code; "
                "r2 = c.get('/screener/data/?market=TW', **hdrs); assert r2.status_code == 200 and len(r2.json()['stocks']) > 0; "
                "r3 = c.get('/sectors/?market=TW&level=small', **hdrs); assert r3.status_code == 200, r3.status_code; "
                "r4 = c.get('/charts/TW/?symbol=2330', **hdrs); assert r4.status_code == 200, r4.status_code; "
                "print('private_cloud_bundle_ok')"
            ),
        ],
        env=cloud_env,
        capture_output=True,
        text=True,
        timeout=25,
    )
    assert res.returncode == 0, res.stderr

    # Public production settings must never read verification-daily even when private flags are supplied.
    prod_env = {**base_clean, **base_vals, "DJANGO_SETTINGS_MODULE": "daily_stock_report.webapp.settings.production"}
    prod_res = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import django; django.setup(); "
                "from django.conf import settings as s; "
                "assert s.STOCK_REPORT_SOURCE == 'demo'; "
                "from daily_stock_report.webapp.chart_source import bundle_mode_enabled; "
                "assert bundle_mode_enabled() is False; "
                "print('prod_locked')"
            ),
        ],
        env=prod_env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert prod_res.returncode == 0, prod_res.stderr


def test_seed_discovery_picks_newest_plain_tw_daily_dir_ahead_of_legacy_fast(tmp_path):
    layout = ensure_cloud_layout(tmp_path / "volume")
    local_root = Path(layout["local_root"])
    daily_sources = Path(layout["sync_root"])
    for rel in (
        "tw-prices-20261113-v1",
        "daily-sources/TW-2026-11-16-fast/source",
        "daily-sources/TW-2026-11-16-fast/daily",
        "daily-sources/TW-2026-11-19/source",
        "daily-sources/TW-2026-11-19/daily",
    ):
        (local_root / rel).mkdir(parents=True, exist_ok=True, mode=0o700)

    cfg_path = write_cloud_daily_config(local_root, layout)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert cfg["sources"]["tw_source_dir"] == str((daily_sources / "TW-2026-11-19/source").resolve())
    assert cfg["sources"]["tw_daily_dir"] == str((daily_sources / "TW-2026-11-19/daily").resolve())
    assert cfg["prune_old_daily_sources"] is True


def test_caddyfiles_and_dockerfile_enable_compression_revalidation_and_locked_uv_install():
    repo_root = Path(__file__).resolve().parents[1]
    for name in ("deploy/Caddyfile", "deploy/Caddyfile.vps"):
        text = (repo_root / name).read_text(encoding="utf-8")
        assert "encode zstd gzip" in text
        assert 'header Cache-Control "no-cache, must-revalidate"' in text
    dockerfile = (repo_root / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY pyproject.toml uv.lock README.md ./" in dockerfile
    assert "uv sync --frozen --no-dev" in dockerfile
    assert '"gunicorn==23.0.0"' in dockerfile
