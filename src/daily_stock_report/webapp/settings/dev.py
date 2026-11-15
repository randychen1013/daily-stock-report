"""Loopback development only; generate a private local key without committing it."""

import os
from pathlib import Path
import secrets

from .base import *

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
STATE_DIR = Path(os.environ.get("STOCK_REPORT_STATE_DIR", "data/local/web-development")).resolve()
STATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
key_file = STATE_DIR / "django-secret"
if key_file.is_symlink():
    raise RuntimeError("Development secret must be a regular private file.")
try:
    fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    pass
else:
    with os.fdopen(fd, "w") as handle:
        handle.write(secrets.token_urlsafe(64))
SECRET_KEY = key_file.read_text().strip()
if len(SECRET_KEY) < 50:
    raise RuntimeError("The development secret is invalid.")
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": STATE_DIR / "db.sqlite3", "OPTIONS": {"timeout": 10}}}
SESSION_COOKIE_NAME = "stock_report_dev_session"
CSRF_COOKIE_NAME = "stock_report_dev_csrf"
STOCK_REPORT_SOURCE = os.environ.get("STOCK_REPORT_SOURCE", "demo")
STOCK_REPORT_SAMPLE_DIR = os.environ.get("STOCK_REPORT_SAMPLE_DIR")
STOCK_REPORT_OUTPUT_DIR = os.environ.get("STOCK_REPORT_OUTPUT_DIR", "data/local/outputs")
APP_BUILD_REF = os.environ.get("APP_BUILD_REF", "local")

LINE_CHANNEL_SECRET = os.environ.get('STOCK_REPORT_LINE_CHANNEL_SECRET')
LINE_BOT_USER_ID = os.environ.get('STOCK_REPORT_LINE_BOT_USER_ID')
