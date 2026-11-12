"""Prepare a fresh, explicit demo-only state directory for HTTP smoke checks."""

import json
import os
from pathlib import Path
import secrets
import sys


def main():
    state_value = os.environ.get("STOCK_REPORT_STATE_DIR")
    module = os.environ.get("DJANGO_SETTINGS_MODULE")
    if (not state_value or module not in (None, "daily_stock_report.webapp.settings.dev")
            or os.environ.get("STOCK_REPORT_SOURCE", "demo") != "demo"):
        print("Use an explicit fresh directory and development demo settings.", file=sys.stderr)
        return 2
    state = Path(state_value)
    if state.is_symlink() or (state.exists() and (not state.is_dir() or any(state.iterdir()))):
        print("Smoke preparation requires a fresh, empty state directory.", file=sys.stderr)
        return 2
    os.environ["DJANGO_SETTINGS_MODULE"] = "daily_stock_report.webapp.settings.dev"
    os.environ["STOCK_REPORT_STATE_DIR"] = str(state.resolve())
    import django
    django.setup()
    from django.contrib.auth import get_user_model
    from django.contrib.auth.password_validation import validate_password
    from django.core.management import call_command
    call_command("migrate", verbosity=0, interactive=False)
    accounts = {}
    for name in ("smoke-owner", "smoke-friend"):
        password = secrets.token_urlsafe(24)
        user = get_user_model()(username=name)
        validate_password(password, user=user)
        user.set_password(password)
        user.save()
        accounts[name] = password
    descriptor = os.open(state / "local-test-accounts.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(accounts, handle)
    print("Prepared a fresh synthetic development environment; credentials remain private.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
