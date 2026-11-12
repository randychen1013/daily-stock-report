"""Fail-closed deployment configuration; hosting and licensed data are separate."""

import os
import re
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

from .base import *


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"Required deployment setting is missing: {name}")
    return value


SECRET_KEY = required("DJANGO_SECRET_KEY")
if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5:
    raise ImproperlyConfigured("Deployment secret does not meet the required strength.")
DEBUG = False
ALLOWED_HOSTS = [host.strip() for host in required("DJANGO_ALLOWED_HOSTS").split(",") if host.strip()]
if "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("Deployment hosts must be explicit.")
database_path = Path(required("DJANGO_DB_PATH"))
if not database_path.is_absolute():
    raise ImproperlyConfigured("Deployment database path must be absolute and environment-specific.")
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": database_path, "OPTIONS": {"timeout": 10}}}
STATIC_ROOT = Path(required("DJANGO_STATIC_ROOT"))
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SESSION_COOKIE_NAME = "stock_report_session"
CSRF_COOKIE_NAME = "stock_report_csrf"
# No trusted proxy headers or cross-origin exemptions are inferred.
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if origin.strip()]

DEPLOYMENT_ENVIRONMENT = required("DJANGO_ENVIRONMENT")
if DEPLOYMENT_ENVIRONMENT not in ("staging", "production"):
    raise ImproperlyConfigured("Choose an explicit staging or production environment.")
APP_BUILD_REF = required("APP_BUILD_REF")
if not re.fullmatch(r"[a-f0-9]{7,40}", APP_BUILD_REF):
    raise ImproperlyConfigured("A Git build reference is required.")
if not STATIC_ROOT.is_absolute():
    raise ImproperlyConfigured("Deployment static path must be absolute.")
SESSION_COOKIE_NAME = f"stock_report_{DEPLOYMENT_ENVIRONMENT}_session"
CSRF_COOKIE_NAME = f"stock_report_{DEPLOYMENT_ENVIRONMENT}_csrf"

LINE_CHANNEL_SECRET = os.environ.get('STOCK_REPORT_LINE_CHANNEL_SECRET')
LINE_BOT_USER_ID = os.environ.get('STOCK_REPORT_LINE_BOT_USER_ID')
