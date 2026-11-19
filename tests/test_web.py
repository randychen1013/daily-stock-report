"""HTTP auth, CSRF, lockout, security headers, and operator member-creation checks."""

from io import StringIO
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, RequestFactory

from daily_stock_report.webapp.security import client_ip

pytestmark = pytest.mark.django_db


@pytest.fixture
def members():
    model = get_user_model()
    return (
        model.objects.create_user("alice", email="private-alice@example.invalid", password="Strong-Development-Password!27"),
        model.objects.create_user("bob", password="Strong-Other-Password!28"),
    )


def login(client, member):
    client.force_login(member, backend="django.contrib.auth.backends.ModelBackend")


def test_anonymous_access_is_denied_by_default(client):
    for path in ("/", "/screener/", "/sectors/", "/watchlists/", "/charts/TW/"):
        response = client.get(path)
        assert response.status_code == 302
        assert response.url.startswith("/login/?next=")
    assert client.get("/login/").status_code == 200
    assert client.get("/healthz/").json() == {"status": "ok"}
    assert client.get("/admin/").status_code == 404


def test_login_uses_framework_session_private_cookies_and_redirects_to_screener(client, members):
    response = client.post("/login/", {"username": "alice", "password": "Strong-Development-Password!27"})
    assert response.status_code == 302 and response.url == "/screener/"
    cookie = response.cookies[settings.SESSION_COOKIE_NAME]
    assert cookie["httponly"] and cookie["samesite"] == "Lax"
    page = client.get("/screener/")
    assert page.status_code == 200
    assert "private-alice@example.invalid" not in page.content.decode()
    assert page["Cache-Control"] == "private, no-store"
    assert "script-src 'self'" in page["Content-Security-Policy"]
    assert "unsafe-inline" not in page["Content-Security-Policy"]
    assert page["X-Frame-Options"] == "DENY" and page["X-Content-Type-Options"] == "nosniff"


def test_bad_unknown_and_inactive_logins_have_same_generic_error(client, members):
    errors = []
    members[1].is_active = False
    members[1].save(update_fields=["is_active"])
    for username in ("alice", "not-a-member", "bob"):
        response = client.post("/login/", {"username": username, "password": "wrong"})
        assert response.status_code == 200
        errors.append(list(response.context["form"].non_field_errors()))
    assert errors[0] == errors[1] == errors[2]


def test_login_failures_are_rate_limited_even_with_correct_password_afterwards(client, members):
    for _ in range(settings.AXES_FAILURE_LIMIT):
        response = client.post("/login/", {"username": "alice", "password": "wrong"})
    assert response.status_code == 429
    assert client.post("/login/", {"username": "alice", "password": "Strong-Development-Password!27"}).status_code == 429


def test_forwarded_ip_is_not_trusted():
    request = RequestFactory().get("/", REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR="1.2.3.4")
    assert client_ip(request) == "127.0.0.1"


def test_csrf_is_required_for_login_and_mutations(members):
    client = Client(enforce_csrf_checks=True)
    assert client.post("/login/", {"username": "alice", "password": "wrong"}).status_code == 403
    login(client, members[0])
    assert client.post("/logout/").status_code == 403
    page = client.get("/screener/")
    assert b"csrfmiddlewaretoken" in page.content
    csrf = client.cookies[settings.CSRF_COOKIE_NAME]
    assert csrf["httponly"]
    assert client.post("/logout/", {"csrfmiddlewaretoken": csrf.value}).status_code == 302


def test_deactivating_member_invalidates_access_and_logout_is_post_only(client, members):
    login(client, members[0])
    assert client.get("/logout/").status_code == 405
    members[0].is_active = False
    members[0].save(update_fields=["is_active"])
    assert client.get("/screener/").status_code == 302


def test_password_change_applies_only_to_authenticated_member(client, members):
    login(client, members[0])
    response = client.post(
        "/password/change/",
        {
            "old_password": "Strong-Development-Password!27",
            "new_password1": "Another-Strong-Passphrase!2026",
            "new_password2": "Another-Strong-Passphrase!2026",
            "username": "bob",
        },
    )
    assert response.status_code == 302
    members[0].refresh_from_db()
    members[1].refresh_from_db()
    assert members[0].check_password("Another-Strong-Passphrase!2026")
    assert members[1].check_password("Strong-Other-Password!28")


def test_operator_member_creation_never_prints_password():
    output = StringIO()
    secret = "Operator-Created-Password!2026"
    with patch("daily_stock_report.webapp.management.commands.create_member.getpass", side_effect=[secret, secret]):
        call_command("create_member", "new-member", stdout=output)
    member = get_user_model().objects.get(username="new-member")
    assert member.check_password(secret) and not member.is_staff and not member.is_superuser
    assert secret not in output.getvalue()


@pytest.mark.parametrize("target", ["https://evil.invalid/path", "//evil.invalid/path"])
def test_login_does_not_redirect_to_an_untrusted_host(client, members, target):
    response = client.post("/login/", {"username": "alice", "password": "Strong-Development-Password!27", "next": target})
    assert response.status_code == 302 and response.url == "/screener/"


def test_development_access_stays_on_loopback(client, settings):
    settings.DEBUG = True
    response = client.get("/login/", REMOTE_ADDR="203.0.113.7", HTTP_X_FORWARDED_FOR="127.0.0.1")
    assert response.status_code == 403
    assert client.get("/login/", REMOTE_ADDR="127.0.0.1").status_code == 200
