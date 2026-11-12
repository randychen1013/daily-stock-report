"""Environment configuration fails closed without exposing runtime secrets."""

import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys

import pytest


def inspect_settings(module, values):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("DJANGO_", "STOCK_REPORT_")) and key != "APP_BUILD_REF"}
    env.update(values, DJANGO_SETTINGS_MODULE=module)
    code = '''import django,json; django.setup()
from django.conf import settings as s
print(json.dumps({"debug":s.DEBUG,"database":str(s.DATABASES["default"]["NAME"]),"session":s.SESSION_COOKIE_NAME,"secure":s.SESSION_COOKIE_SECURE,"source":s.STOCK_REPORT_SOURCE,"hashers":s.PASSWORD_HASHERS,"environment":s.DEPLOYMENT_ENVIRONMENT}))
'''
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=15)


def production_values(tmp_path):
    return {"DJANGO_SECRET_KEY": secrets.token_urlsafe(64), "DJANGO_ALLOWED_HOSTS": "app.example.invalid",
            "DJANGO_DB_PATH": str(tmp_path / "production.sqlite3"), "DJANGO_STATIC_ROOT": str(tmp_path / "static"),
            "DJANGO_ENVIRONMENT": "staging", "APP_BUILD_REF": "e06167d"}


def test_production_is_https_only_and_never_loads_unlicensed_local_research(tmp_path):
    values = production_values(tmp_path)
    values.update(STOCK_REPORT_SOURCE="finmind-local", STOCK_REPORT_SAMPLE_DIR="private-data")
    result = inspect_settings("daily_stock_report.webapp.settings.production", values)
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    assert config["debug"] is False and config["secure"] is True and config["source"] == "demo"
    assert config["session"] == "stock_report_staging_session"
    assert not any("MD5" in hasher for hasher in config["hashers"])
    assert values["DJANGO_SECRET_KEY"] not in result.stdout + result.stderr


@pytest.mark.parametrize("field,value", [("DJANGO_SECRET_KEY", ""), ("DJANGO_ALLOWED_HOSTS", "*"),
    ("DJANGO_DB_PATH", "relative.db"), ("DJANGO_STATIC_ROOT", "relative-static"),
    ("APP_BUILD_REF", "unknown"), ("DJANGO_ENVIRONMENT", "development")])
def test_invalid_deployment_configuration_refuses_startup(tmp_path, field, value):
    values = production_values(tmp_path); values[field] = value
    result = inspect_settings("daily_stock_report.webapp.settings.production", values)
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    if values["DJANGO_SECRET_KEY"]:
        assert values["DJANGO_SECRET_KEY"] not in result.stderr


def test_development_key_is_private_persistent_and_separate_from_test_database(tmp_path):
    state = tmp_path / "development"
    values = {"STOCK_REPORT_STATE_DIR": str(state)}
    first = inspect_settings("daily_stock_report.webapp.settings.dev", values)
    assert first.returncode == 0, first.stderr
    original = (state / "django-secret").read_bytes()
    assert len(original) >= 50 and stat.S_IMODE((state / "django-secret").stat().st_mode) == 0o600
    second = inspect_settings("daily_stock_report.webapp.settings.dev", values)
    assert second.returncode == 0 and (state / "django-secret").read_bytes() == original
    assert original.decode() not in first.stdout + second.stdout
    assert json.loads(first.stdout)["database"] == str(state / "db.sqlite3")
    isolated = inspect_settings("daily_stock_report.webapp.settings.test", values)
    assert isolated.returncode == 0
    assert json.loads(isolated.stdout)["database"] == ":memory:"
    assert json.loads(isolated.stdout)["session"] != json.loads(first.stdout)["session"]


def test_deployment_security_checks_have_only_explicit_domain_decisions_pending(tmp_path):
    env = os.environ.copy(); env.update(production_values(tmp_path))
    env["DJANGO_SETTINGS_MODULE"] = "daily_stock_report.webapp.settings.production"
    code = '''import django,json;django.setup()
from django.core.checks import run_checks
issues=run_checks(include_deployment_checks=True)
print(json.dumps([issue.id for issue in issues]))
'''
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert set(json.loads(result.stdout)) == {"security.W005", "security.W021"}


@pytest.mark.parametrize("environment", ["dev", "production", "test"])
@pytest.mark.parametrize("configured", [False, True])
def test_line_channel_is_explicit_and_test_settings_ignore_runtime_credentials(tmp_path, environment, configured):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("DJANGO_", "STOCK_REPORT_")) and key != "APP_BUILD_REF"}
    env.update(production_values(tmp_path), STOCK_REPORT_STATE_DIR=str(tmp_path / "development"),
               DJANGO_SETTINGS_MODULE=f"daily_stock_report.webapp.settings.{environment}")
    if configured:
        env.update(STOCK_REPORT_LINE_CHANNEL_SECRET="dummy-line-secret-not-a-credential",
                   STOCK_REPORT_LINE_BOT_USER_ID="U" + "a" * 32)
    code = '''import django,json;django.setup()
from django.conf import settings as s
print(json.dumps([s.LINE_CHANNEL_SECRET is not None,s.LINE_BOT_USER_ID is not None]))
'''
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    expected = configured and environment != "test"
    assert json.loads(result.stdout) == [expected, expected]
    assert "dummy-line-secret" not in result.stdout + result.stderr
