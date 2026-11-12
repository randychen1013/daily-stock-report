"""Isolated automated tests: synthetic data, ephemeral database, test-only key."""

from .base import *

SECRET_KEY = "test-only-not-a-deployment-secret-8e3e68e1f37b47dca75a"
DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SESSION_COOKIE_NAME = "stock_report_test_session"
CSRF_COOKIE_NAME = "stock_report_test_csrf"

DEPLOYMENT_ENVIRONMENT = "test"
APP_BUILD_REF = "tests"
