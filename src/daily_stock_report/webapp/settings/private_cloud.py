"""Private single-owner/authorized-personal cloud settings; public production stays demo."""

import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

from .production import *  # noqa: F401,F403

PRIVATE_OWNER_USE = os.environ.get("STOCK_REPORT_PRIVATE_OWNER_USE", "").strip() == "1"
_requested_source = os.environ.get("STOCK_REPORT_SOURCE", "").strip()

if PRIVATE_OWNER_USE and _requested_source == "verification-daily":
    _output_dir = Path(required("STOCK_REPORT_OUTPUT_DIR"))
    if not _output_dir.is_absolute():
        raise ImproperlyConfigured("STOCK_REPORT_OUTPUT_DIR must be absolute in private_cloud mode.")
    STOCK_REPORT_SOURCE = "verification-daily"
    STOCK_REPORT_OUTPUT_DIR = _output_dir
else:
    STOCK_REPORT_SOURCE = "demo"
    STOCK_REPORT_OUTPUT_DIR = None

if os.environ.get("DJANGO_BEHIND_TLS_PROXY", "").strip().lower() in ("1", "true", "yes"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    USE_X_FORWARDED_HOST = True
