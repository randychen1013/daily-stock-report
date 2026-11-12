"""HTTP behavior, CSRF and ownership are enforced by the real Django stack."""

from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

from daily_stock_report.strategy_config import default_settings
from daily_stock_report.webapp.models import SettingPreview, Strategy
from daily_stock_report.webapp.security import client_ip
from daily_stock_report.webapp.services import confirm_preview, create_preview

pytestmark = pytest.mark.django_db


@pytest.fixture
def members():
    model = get_user_model()
    return (model.objects.create_user("alice", email="private-alice@example.invalid", password="Strong-Development-Password!27"),
            model.objects.create_user("bob", password="Strong-Other-Password!28"))


def login(client, member):
    client.force_login(member, backend="django.contrib.auth.backends.ModelBackend")


def form_payload(name="我的設定", revision=0):
    data = {"name": name, "expected_revision": str(revision)}
    for prefix, benchmark in (("tw_", "TW_INDEX"), ("us_", "US_INDEX")):
        data.update({prefix + "benchmark": benchmark, prefix + "rs_threshold": "80",
                     prefix + "rs_operator": ">", prefix + "sma_enabled": "on", prefix + "rs_line_mode": ""})
    return data


def saved(member, name="已保存設定"):
    draft = create_preview(member, name=name, config=default_settings(), evaluator=lambda config: {"status": "complete"})
    return confirm_preview(member, draft.pk)


def test_anonymous_access_is_denied_by_default(client, members):
    strategy = saved(members[0])
    for path in ("/", "/strategies/new/", reverse("strategy-detail", args=[strategy.pk])):
        response = client.get(path)
        assert response.status_code == 302
        assert response.url.startswith("/login/?next=")
    assert client.get("/login/").status_code == 200


def test_login_uses_framework_session_and_private_cookies(client, members):
    response = client.post("/login/", {"username": "alice", "password": "Strong-Development-Password!27"})
    assert response.status_code == 302
    cookie = response.cookies[settings.SESSION_COOKIE_NAME]
    assert cookie["httponly"] and cookie["samesite"] == "Lax"
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "自動測試" in dashboard.content.decode()
    assert "合成示範資料" in dashboard.content.decode()
    assert "private-alice@example.invalid" not in dashboard.content.decode()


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


def test_csrf_is_required_for_login_and_setting_mutations(members):
    client = Client(enforce_csrf_checks=True)
    assert client.post("/login/", {"username": "alice", "password": "wrong"}).status_code == 403
    login(client, members[0])
    assert client.post("/strategies/new/", form_payload()).status_code == 403
    page = client.get("/strategies/new/")
    assert b'csrfmiddlewaretoken' in page.content
    csrf = client.cookies[settings.CSRF_COOKIE_NAME]
    assert csrf["httponly"]
    payload = form_payload(); payload["csrfmiddlewaretoken"] = csrf.value
    assert client.post("/strategies/new/", payload).status_code == 302


def test_reading_another_members_strategy_is_allowed_but_editing_is_denied(client, members):
    strategy = saved(members[0])
    login(client, members[1])
    detail = reverse("strategy-detail", args=[strategy.pk]); edit = reverse("strategy-edit", args=[strategy.pk])
    response = client.get(detail)
    assert response.status_code == 200 and "唯讀" in response.content.decode()
    assert edit.encode() not in response.content
    assert client.get(edit).status_code == 403
    assert client.post(edit, form_payload()).status_code == 403


def test_superuser_has_no_cross_member_edit_exception(client, members):
    strategy = saved(members[0])
    members[1].is_staff = members[1].is_superuser = True
    members[1].save()
    login(client, members[1])
    assert client.post(reverse("strategy-edit", args=[strategy.pk]), form_payload()).status_code == 403
    assert client.get("/admin/").status_code == 404


def test_preview_then_confirm_is_real_persistence_and_ignores_forged_owner(client, members):
    login(client, members[0])
    payload = form_payload(); payload["owner_id"] = str(members[1].pk)
    response = client.post("/strategies/new/", payload)
    assert response.status_code == 302
    assert Strategy.objects.count() == 0
    draft = SettingPreview.objects.get()
    page = client.get(response.url)
    assert page.status_code == 200 and "合成示範資料" in page.content.decode()
    assert draft.result["status"] == "complete"
    confirm = reverse("preview-confirm", args=[draft.pk])
    assert client.get(confirm).status_code == 405
    response = client.post(confirm, {"owner_id": members[1].pk, "config": "malicious-replacement"})
    assert response.status_code == 302
    strategy = Strategy.objects.get()
    assert strategy.owner == members[0] and strategy.config == default_settings()
    assert client.post(confirm).status_code == 409
    assert strategy.history.count() == 1


def test_private_drafts_cannot_be_read_or_confirmed_by_other_member(client, members):
    draft = create_preview(members[0], name="私有草稿", config=default_settings())
    login(client, members[1])
    assert client.get(reverse("preview-detail", args=[draft.pk])).status_code == 403
    assert client.post(reverse("preview-confirm", args=[draft.pk])).status_code == 403
    assert Strategy.objects.count() == 0


def test_expired_preview_fails_without_a_write(client, members):
    draft = create_preview(members[0], name="過期草稿", config=default_settings())
    SettingPreview.objects.filter(pk=draft.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    login(client, members[0])
    assert client.post(reverse("preview-confirm", args=[draft.pk])).status_code == 409
    assert Strategy.objects.count() == 0


def test_stale_revision_is_not_overwritten_by_old_browser_tab(client, members):
    strategy = saved(members[0]); login(client, members[0])
    edit = reverse("strategy-edit", args=[strategy.pk])
    older = client.post(edit, form_payload("older tab", revision=1))
    newer = client.post(edit, form_payload("newer tab", revision=1))
    newer_draft = SettingPreview.objects.get(pk=newer.url.rstrip("/").split("/")[-1])
    older_draft = SettingPreview.objects.get(pk=older.url.rstrip("/").split("/")[-1])
    assert client.post(reverse("preview-confirm", args=[newer_draft.pk])).status_code == 302
    assert client.post(reverse("preview-confirm", args=[older_draft.pk])).status_code == 409
    strategy.refresh_from_db()
    assert strategy.name == "newer tab" and strategy.revision == 2 and strategy.history.count() == 2


def test_enabled_swing_requires_all_explicit_values(client, members):
    login(client, members[0]); payload = form_payload(); payload["us_swing_enabled"] = "on"
    response = client.post("/strategies/new/", payload)
    assert response.status_code == 200 and "必須明示" in response.content.decode()
    assert SettingPreview.objects.count() == 0


def test_future_low_dates_remain_unavailable_instead_of_fake_zero_result(client, members):
    login(client, members[0]); payload = form_payload()
    payload.update(us_swing_enabled="on", us_swing_benchmark="US_INDEX", us_first="2027-07-01", us_second="2027-11-01", us_left="2", us_right="2", us_radius="3")
    response = client.post("/strategies/new/", payload)
    assert response.status_code == 302
    draft = SettingPreview.objects.get()
    assert draft.result["status"] == "data_unavailable"
    assert client.post(reverse("preview-confirm", args=[draft.pk])).status_code == 302
    assert Strategy.objects.get().config["markets"]["US"]["swing"]["radius"] == 3


def test_user_names_are_escaped_and_security_headers_are_present(client, members):
    strategy = saved(members[0], name='<script>alert("test")</script>')
    login(client, members[1]); page = client.get(reverse("strategy-detail", args=[strategy.pk]))
    assert b'<script>' not in page.content and b'&lt;script&gt;' in page.content
    assert page["Cache-Control"] == "private, no-store"
    assert "script-src 'self'" in page["Content-Security-Policy"]
    assert "unsafe-inline" not in page["Content-Security-Policy"]
    assert page["X-Frame-Options"] == "DENY" and page["X-Content-Type-Options"] == "nosniff"


def test_deactivating_member_invalidates_access_and_logout_is_post_only(client, members):
    login(client, members[0])
    assert client.get("/logout/").status_code == 405
    members[0].is_active = False; members[0].save(update_fields=["is_active"])
    assert client.get("/").status_code == 302


def test_password_change_applies_only_to_authenticated_member(client, members):
    login(client, members[0])
    response = client.post("/password/change/", {"old_password": "Strong-Development-Password!27", "new_password1": "Another-Strong-Passphrase!2026", "new_password2": "Another-Strong-Passphrase!2026", "username": "bob"})
    assert response.status_code == 302
    members[0].refresh_from_db(); members[1].refresh_from_db()
    assert members[0].check_password("Another-Strong-Passphrase!2026")
    assert members[1].check_password("Strong-Other-Password!28")


def test_operator_member_creation_never_prints_password():
    output = StringIO(); secret = "Operator-Created-Password!2026"
    with patch("daily_stock_report.webapp.management.commands.create_member.getpass", side_effect=[secret, secret]):
        call_command("create_member", "new-member", stdout=output)
    member = get_user_model().objects.get(username="new-member")
    assert member.check_password(secret) and not member.is_staff and not member.is_superuser
    assert secret not in output.getvalue()


@pytest.mark.parametrize("target", ["https://evil.invalid/path", "//evil.invalid/path"])
def test_login_does_not_redirect_to_an_untrusted_host(client, members, target):
    response = client.post("/login/", {"username": "alice", "password": "Strong-Development-Password!27", "next": target})
    assert response.status_code == 302 and response.url == "/"


def test_development_access_stays_on_loopback(client, settings):
    settings.DEBUG = True
    response = client.get("/login/", REMOTE_ADDR="203.0.113.7", HTTP_X_FORWARDED_FOR="127.0.0.1")
    assert response.status_code == 403
    assert client.get("/login/", REMOTE_ADDR="127.0.0.1").status_code == 200


def test_disabling_low_comparison_ignores_unused_draft_values(client, members):
    login(client, members[0]); payload = form_payload()
    payload.update(us_first="not-a-date", us_left="999", us_radius="bad", us_swing_benchmark="invalid value")
    response = client.post("/strategies/new/", payload)
    assert response.status_code == 302
    assert SettingPreview.objects.get().config["markets"]["US"]["swing"] is None
