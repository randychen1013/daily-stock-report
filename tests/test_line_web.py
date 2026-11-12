"""Private HTML management and raw signed callback stay separate trust paths."""

import base64
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
import hmac
import json
import re
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import Client
from django.urls import reverse
from django.utils.html import escape
from django.utils import timezone

from daily_stock_report.integrations.line import binding_message
from daily_stock_report.strategy_config import default_settings
from daily_stock_report.webapp.line_connection_services import confirm_line_link_intent, get_line_connection
from daily_stock_report.webapp.line_connection_services import list_line_connections
from daily_stock_report.webapp.line_services import create_line_link_intent, receive_line_binding_webhook
from daily_stock_report.webapp.models import LineConnection, LineIdentity, LineLinkIntent, LineLinkReceipt, LineReauthGuard
from daily_stock_report.webapp.services import ServiceConflict, create_preview, confirm_preview

pytestmark = pytest.mark.django_db
BACKEND = "django.contrib.auth.backends.ModelBackend"
MANAGEMENT = "/connections/line/"
CREATE = "/connections/line/requests/"
WEBHOOK = "/integrations/line/webhook/"
SECRET = "dummy-webhook-local-tests-only-channel-secret"
BOT = "U" + "0" * 32
ACTOR = "private_web_line_actor_001"
GROUP = "private_web_line_group_001"
PASSWORD = "local-line-web-current-password"


@pytest.fixture(autouse=True)
def channel(settings):
    settings.LINE_CHANNEL_SECRET = SECRET
    settings.LINE_BOT_USER_ID = BOT


@pytest.fixture
def members():
    users = get_user_model()
    return users.objects.create_user("line-web-owner", password=PASSWORD), users.objects.create_user("line-web-friend", password=PASSWORD)


def form_post(client, path, fields=(), **headers):
    return client.post(path, urlencode(fields, doseq=True), content_type="application/x-www-form-urlencoded",
                       CONTENT_TYPE="application/x-www-form-urlencoded", **headers)


def event_for(code, *, kind="user", actor=ACTOR, target=GROUP, event_id=None):
    source = {"type": kind, "userId": actor}
    if kind == "group":
        source["groupId"] = target
    return {"type": "message", "mode": "active", "webhookEventId": event_id or "web_event_" + uuid4().hex,
            "timestamp": 123, "deliveryContext": {"isRedelivery": False}, "source": source,
            "message": {"type": "text", "text": binding_message(code)}}


def encoded(events):
    return json.dumps({"destination": BOT, "events": events}, ensure_ascii=False).encode("utf-8")


def signature(body):
    return base64.b64encode(hmac.digest(SECRET.encode("ascii"), body, "sha256")).decode("ascii")


def callback(client, events):
    body = encoded(events)
    return client.post(WEBHOOK, body, content_type="application/json", HTTP_X_LINE_SIGNATURE=signature(body))


def claimed(owner, *, kind="user", actor=ACTOR, target=GROUP):
    ticket = create_line_link_intent(owner, kind=kind)
    body = encoded([event_for(ticket.code, kind=kind, actor=actor, target=target)])
    assert receive_line_binding_webhook(body, signature(body)).claimed == 1
    return ticket


def connected(owner, *, kind="user", actor=ACTOR, target=GROUP):
    ticket = claimed(owner, kind=kind, actor=actor, target=target)
    state = confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD)
    return ticket, LineConnection.objects.get(pk=state.connection_id)


def detail(intent_id):
    return f"{CREATE}{intent_id}/"


def revoke(connection_id):
    return f"{MANAGEMENT}{connection_id}/revoke/"


def counts():
    return tuple(model.objects.count() for model in (LineLinkIntent, LineLinkReceipt, LineIdentity, LineConnection, LineReauthGuard))


def assert_private(response, status=200):
    assert response.status_code == status
    assert "private" in response.headers["Cache-Control"] and "no-store" in response.headers["Cache-Control"]
    assert SECRET not in response.content.decode() and BOT not in response.content.decode()
    return response.content.decode()


def assert_callback(response, status):
    assert response.status_code == status
    assert response.headers["Content-Type"].split(";")[0] == "application/json"
    body = response.json()
    if status == 200:
        assert body == {"ok": True}
    for private in (SECRET, BOT, ACTOR, GROUP, PASSWORD):
        assert private not in response.content.decode()
    return body


def issue_from_web(client, *, kind="user"):
    response = form_post(client, CREATE, {"kind": kind})
    text = assert_private(response)
    match = re.search(r"綁定選股 ([A-Za-z0-9_-]{32})", text)
    assert match is not None
    code = match.group(1)
    intent = LineLinkIntent.objects.get(code_digest=sha256(code.encode("ascii")).hexdigest())
    return code, intent, response


def test_given_member_when_opening_line_management_then_private_html_is_available(members, client):
    owner, _ = members
    client.force_login(owner, backend=BACKEND)
    response = client.get("/connections/line/")
    assert_private(response)
    assert response.headers["Content-Type"].startswith("text/html")


def test_given_new_request_when_created_on_web_then_code_is_once_only_and_not_stored_in_url_session_or_db(members, client):
    owner, _ = members
    client.force_login(owner, backend=BACKEND)
    code, intent, response = issue_from_web(client)
    text = response.content.decode()
    assert text.count(code) == 1
    assert code not in json.dumps(dict(client.session))
    assert code not in str(LineLinkIntent.objects.values().get(pk=intent.pk))
    assert code not in str(dict(response.headers))
    before = counts()
    body = assert_private(client.get(detail(intent.pk)))
    assert code not in body and binding_message(code) not in body
    assert detail(intent.pk) + "confirm/" not in body
    assert counts() == before


def test_given_user_and_group_web_roundtrip_when_callback_is_signed_then_claim_still_requires_owner_password(members, client):
    owner, _ = members
    client.force_login(owner, backend=BACKEND)
    public = Client(enforce_csrf_checks=True)
    code, intent, _ = issue_from_web(client)
    assert_callback(callback(public, [event_for(code)]), 200)
    assert LineIdentity.objects.count() == LineConnection.objects.count() == 0
    body = assert_private(client.get(detail(intent.pk)))
    assert detail(intent.pk) + "confirm/" in body and ACTOR not in body
    assert ACTOR[-6:] in body and code not in body
    confirmed = form_post(client, detail(intent.pk) + "confirm/", {"password": PASSWORD})
    assert confirmed.status_code == 302 and confirmed.headers["Location"] == MANAGEMENT
    identity = LineIdentity.objects.get(owner=owner)
    assert identity.verified_at is not None
    group_code, group_intent, _ = issue_from_web(client, kind="group")
    assert_callback(callback(public, [event_for(group_code, kind="group")]), 200)
    assert LineConnection.objects.count() == LineIdentity.objects.count() == 1
    body = assert_private(client.get(detail(group_intent.pk)))
    assert GROUP not in body and GROUP[-6:] in body and group_code not in body
    assert form_post(client, detail(group_intent.pk) + "confirm/", {"password": PASSWORD}).status_code == 302
    group = LineConnection.objects.get(owner=owner, kind="group")
    personal = LineConnection.objects.get(owner=owner, kind="user")
    assert group.identity_id == personal.identity_id == identity.pk
    assert form_post(client, revoke(group.pk), {"password": PASSWORD}).status_code == 302
    group.refresh_from_db(); personal.refresh_from_db()
    assert group.revoked_at is not None and personal.revoked_at is None
    assert form_post(client, revoke(personal.pk), {"password": PASSWORD}).status_code == 302
    identity.refresh_from_db()
    assert identity.revoked_at is not None and LineLinkReceipt.objects.count() == 2


def test_given_group_without_personal_evidence_when_requesting_on_web_then_safe_conflict(members, client):
    client.force_login(members[0], backend=BACKEND)
    body = assert_private(form_post(client, CREATE, {"kind": "group"}), 409)
    assert "個人" in body and "personal_link_required" not in body
    assert LineLinkIntent.objects.count() == 0


@pytest.mark.parametrize("privileged", [False, True])
@pytest.mark.parametrize("operation", ["detail", "cancel", "confirm", "revoke"])
def test_given_another_members_private_target_when_requesting_then_owner_check_precedes_form_parsing(members, client, privileged, operation):
    owner, friend = members
    ticket, connection = connected(owner)
    pending = claimed(owner, kind="group")
    friend.is_staff = friend.is_superuser = privileged
    friend.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(friend, backend=BACKEND)
    path = revoke(connection.pk) if operation == "revoke" else detail(pending.intent_id) + (operation + "/" if operation != "detail" else "")
    before = counts()
    response = client.get(path) if operation == "detail" else client.post(path, b"not a form", content_type="application/json")
    assert_private(response, 403)
    assert counts() == before
    body = assert_private(client.get(MANAGEMENT))
    assert str(ticket.intent_id) not in body and str(connection.pk) not in body and ACTOR not in body


@pytest.mark.parametrize("operation", ["create", "detail", "cancel", "confirm", "revoke"])
def test_given_anonymous_request_when_accessing_private_route_then_login_is_required(members, client, operation):
    owner, _ = members
    ticket, connection = connected(owner)
    path = CREATE if operation == "create" else revoke(connection.pk) if operation == "revoke" else detail(ticket.intent_id) + (operation + "/" if operation in ("cancel", "confirm") else "")
    before = counts()
    response = client.get(path) if operation == "detail" else form_post(client, path, {"password": PASSWORD})
    assert response.status_code == 302 and "/login/" in response.headers["Location"]
    assert counts() == before


def test_given_deactivated_session_when_reading_or_writing_then_private_data_and_mutation_are_denied(members, client):
    owner, _ = members
    ticket = claimed(owner)
    client.force_login(owner, backend=BACKEND)
    get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
    before = counts()
    for response in (client.get(MANAGEMENT), client.get(detail(ticket.intent_id)), form_post(client, CREATE, {"kind": "user"})):
        assert response.status_code in (302, 403)
        assert ticket.code not in response.content.decode() and ACTOR not in response.content.decode()
    assert counts() == before


@pytest.mark.parametrize("operation", ["create", "cancel", "confirm", "revoke"])
@pytest.mark.parametrize("malformed", ["unknown", "duplicate", "duplicate_csrf", "non_form", "missing"])
def test_given_malformed_private_form_when_posting_then_400_without_password_attempt_or_mutation(members, client, operation, malformed):
    owner, _ = members
    ticket, connection = connected(owner)
    pending = claimed(owner, kind="group")
    path = CREATE if operation == "create" else revoke(connection.pk) if operation == "revoke" else detail(pending.intent_id) + operation + "/"
    fields = {"kind": "user"} if operation == "create" else {} if operation == "cancel" else {"password": PASSWORD}
    if malformed == "unknown":
        fields["owner_id"] = "UNTRUSTED_OWNER_OVERRIDE"
    elif malformed == "duplicate":
        key = "kind" if operation == "create" else "password" if operation != "cancel" else "unexpected"
        fields = [*fields.items(), (key, "duplicate"), (key, "second")]
    elif malformed == "duplicate_csrf":
        fields = [*fields.items(), ("csrfmiddlewaretoken", "first"), ("csrfmiddlewaretoken", "second")]
    elif malformed == "missing":
        if operation == "cancel":
            fields = {"unexpected": "value"}
        else:
            fields = {}
    client.force_login(owner, backend=BACKEND)
    before = counts()
    failures_before = list(LineReauthGuard.objects.values())
    response = client.post(path, json.dumps(fields), content_type="application/json") if malformed == "non_form" else form_post(client, path, fields)
    body = assert_private(response, 400)
    assert PASSWORD not in body and "UNTRUSTED_OWNER_OVERRIDE" not in body
    assert counts() == before and list(LineReauthGuard.objects.values()) == failures_before


@pytest.mark.parametrize("password", ["", "X" * 1025])
@pytest.mark.parametrize("operation", ["confirm", "revoke"])
def test_given_out_of_bounds_password_form_when_posting_then_no_reauth_attempt_is_counted(members, client, password, operation):
    owner, _ = members
    if operation == "confirm":
        ticket = claimed(owner)
        path = detail(ticket.intent_id) + "confirm/"
    else:
        _, connection = connected(owner)
        path = revoke(connection.pk)
    client.force_login(owner, backend=BACKEND)
    before = list(LineReauthGuard.objects.values())
    assert_private(form_post(client, path, {"password": password}), 400)
    assert list(LineReauthGuard.objects.values()) == before


def test_given_wrong_password_when_confirming_then_safe_html_has_no_password_echo_and_counter_persists(members, client):
    owner, _ = members
    ticket = claimed(owner)
    client.force_login(owner, backend=BACKEND)
    bad_password = '<script>PRIVATE_PASSWORD_INPUT</script>'
    body = assert_private(form_post(client, detail(ticket.intent_id) + "confirm/", {"password": bad_password}), 409)
    assert bad_password not in body and str(escape(bad_password)) not in body
    assert "PRIVATE_PASSWORD_INPUT" not in body and "line_password_invalid" not in body and "密碼" in body
    assert ACTOR not in body and ticket.code not in body
    assert LineReauthGuard.objects.get(owner=owner).failed_attempts == 1
    assert LineIdentity.objects.count() == LineConnection.objects.count() == 0


def test_given_pending_request_when_cancelled_on_web_then_owner_gets_safe_detail_redirect(members, client):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    client.force_login(owner, backend=BACKEND)
    response = form_post(client, detail(ticket.intent_id) + "cancel/")
    assert response.status_code == 302 and response.headers["Location"] == detail(ticket.intent_id)
    assert ticket.code not in response.headers["Location"]
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "cancelled"


@pytest.mark.parametrize("operation", ["create", "cancel", "confirm", "revoke"])
def test_given_real_csrf_checks_when_private_form_lacks_token_then_only_signed_callback_is_exempt(members, operation):
    owner, _ = members
    ticket, connection = connected(owner)
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner, backend=BACKEND)
    assert_private(client.get(MANAGEMENT))
    path = CREATE if operation == "create" else revoke(connection.pk) if operation == "revoke" else detail(ticket.intent_id) + operation + "/"
    fields = {"kind": "user"} if operation == "create" else {} if operation == "cancel" else {"password": PASSWORD}
    before = counts()
    assert form_post(client, path, fields).status_code == 403
    assert counts() == before


def test_given_real_csrf_token_when_creating_private_request_then_form_is_operable(members, settings):
    client = Client(enforce_csrf_checks=True)
    client.force_login(members[0], backend=BACKEND)
    assert_private(client.get(MANAGEMENT))
    token = client.cookies[settings.CSRF_COOKIE_NAME].value
    response = form_post(client, CREATE, {"kind": "user", "csrfmiddlewaretoken": token})
    assert_private(response)
    assert LineLinkIntent.objects.count() == 1


def test_given_strict_csrf_client_when_confirming_and_revoking_then_current_token_makes_forms_operable(members, settings):
    owner, _ = members
    ticket = claimed(owner)
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner, backend=BACKEND)
    assert_private(client.get(MANAGEMENT))
    token = client.cookies[settings.CSRF_COOKIE_NAME].value
    response = form_post(client, detail(ticket.intent_id) + "confirm/", {"password": PASSWORD}, HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 302 and response.headers["Location"] == MANAGEMENT
    connection = LineConnection.objects.get(owner=owner)
    response = form_post(client, revoke(connection.pk), {"password": PASSWORD, "csrfmiddlewaretoken": token})
    assert response.status_code == 302 and response.headers["Location"] == MANAGEMENT
    connection.refresh_from_db()
    assert connection.revoked_at is not None


def test_given_repeated_wrong_password_forms_when_confirming_then_durable_limit_is_preserved_through_html_error_handling(members, client):
    owner, _ = members
    ticket = claimed(owner)
    client.force_login(owner, backend=BACKEND)
    for _ in range(5):
        body = assert_private(form_post(client, detail(ticket.intent_id) + "confirm/", {"password": "PRIVATE_WRONG_PASSWORD"}), 409)
        assert "PRIVATE_WRONG_PASSWORD" not in body and "line_password_invalid" not in body and "line_reauth_limited" not in body
    guard = LineReauthGuard.objects.get(owner=owner)
    assert guard.failed_attempts == 5 and guard.locked_until is not None
    assert_private(form_post(client, detail(ticket.intent_id) + "confirm/", {"password": PASSWORD}), 409)
    assert LineIdentity.objects.count() == LineConnection.objects.count() == 0


def test_given_revocation_history_out_of_creation_order_when_opening_management_then_only_latest_ten_revocations_are_shown(members, client, monkeypatch):
    owner, _ = members
    connected(owner)
    active = list_line_connections(owner)[0]
    now = timezone.now()
    history = tuple(replace(active, connection_id=uuid4(), state="revoked", target_suffix=f"…R{number:05d}",
                            created_at=now - timedelta(days=number), revoked_at=now - timedelta(hours=12 - number))
                    for number in range(12))
    monkeypatch.setattr("daily_stock_report.webapp.line_views.list_line_connections", lambda user: (*history, active))
    client.force_login(owner, backend=BACKEND)
    before = counts()
    body = assert_private(client.get(MANAGEMENT))
    assert active.target_suffix in body
    assert all(history[number].target_suffix in body for number in range(2, 12))
    assert history[0].target_suffix not in body and history[1].target_suffix not in body
    assert counts() == before


def test_given_private_connection_when_friend_reads_shared_strategy_api_then_no_private_link_metadata_is_serialized(members, client):
    owner, friend = members
    ticket, connection = connected(owner)
    draft = create_preview(owner, name="Public member screening", config=default_settings())
    strategy = confirm_preview(owner, draft.pk)
    client.force_login(friend, backend=BACKEND)
    response = client.get(f"/api/v1/strategies/{strategy.pk}/")
    assert response.status_code == 200
    body = response.content.decode()
    for private in (ACTOR, GROUP, SECRET, ticket.code, str(connection.pk), str(connection.identity_id), str(ticket.intent_id)):
        assert private not in body


def test_given_html_like_username_when_opening_private_page_then_existing_template_autoescaping_is_kept(members, client):
    owner, _ = members
    owner.username = '<script>PRIVATE_HTML_NAME</script>'
    owner.save(update_fields=["username"])
    client.force_login(owner, backend=BACKEND)
    body = assert_private(client.get(MANAGEMENT))
    assert "<script>PRIVATE_HTML_NAME" not in body and "&lt;script&gt;PRIVATE_HTML_NAME" in body


def test_given_disabled_channel_when_owner_manages_existing_connection_then_read_and_revoke_remain_available(members, client, settings):
    owner, _ = members
    _, connection = connected(owner)
    settings.LINE_CHANNEL_SECRET = settings.LINE_BOT_USER_ID = None
    client.force_login(owner, backend=BACKEND)
    body = assert_private(client.get(MANAGEMENT))
    assert "尚未" in body or "未完成" in body
    assert form_post(client, revoke(connection.pk), {"password": PASSWORD}).status_code == 302
    connection.refresh_from_db()
    assert connection.revoked_at is not None


def test_given_new_owner_only_connection_get_when_reading_then_private_dto_has_no_write_or_channel_dependency(members, settings):
    owner, friend = members
    _, connection = connected(owner)
    settings.LINE_CHANNEL_SECRET = settings.LINE_BOT_USER_ID = None
    before = counts()
    state = get_line_connection(owner, connection.pk)
    assert state.connection_id == connection.pk and state.target_suffix.endswith(ACTOR[-6:])
    assert ACTOR not in repr(state) and counts() == before
    friend.is_staff = friend.is_superuser = True
    friend.save(update_fields=["is_staff", "is_superuser"])
    with pytest.raises(PermissionDenied):
        get_line_connection(friend, connection.pk)
    get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
    with pytest.raises(PermissionDenied):
        get_line_connection(owner, connection.pk)


@pytest.mark.parametrize("path,method", [
    (MANAGEMENT, "post"), (CREATE, "get"), ("/connections/line/requests/not-a-uuid/cancel/", "get"),
    ("/connections/line/requests/not-a-uuid/confirm/", "get"), ("/connections/line/not-a-uuid/revoke/", "get"),
])
def test_given_wrong_private_route_method_when_authenticated_then_405(members, client, path, method):
    client.force_login(members[0], backend=BACKEND)
    response = client.get(path) if method == "get" else form_post(client, path)
    assert response.status_code == 405


@pytest.mark.parametrize("operation", ["detail", "cancel", "confirm", "revoke"])
def test_given_invalid_private_identifier_when_requesting_then_safe_404(members, client, operation):
    client.force_login(members[0], backend=BACKEND)
    path = revoke("not-a-uuid") if operation == "revoke" else detail("not-a-uuid") + (operation + "/" if operation != "detail" else "")
    response = client.get(path) if operation == "detail" else form_post(client, path, {"password": PASSWORD} if operation != "cancel" else {})
    assert response.status_code == 404


def test_given_anonymous_signed_callback_when_received_then_no_csrf_or_session_is_required_and_no_link_is_activated(members):
    ticket = create_line_link_intent(members[0], kind="user")
    client = Client(enforce_csrf_checks=True)
    assert_callback(callback(client, [event_for(ticket.code)]), 200)
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "claimed"
    assert LineLinkReceipt.objects.count() == 1 and LineIdentity.objects.count() == LineConnection.objects.count() == 0


def test_given_original_raw_unicode_bytes_when_callback_is_signed_then_whitespace_is_not_reencoded(members, client):
    ticket = create_line_link_intent(members[0], kind="user")
    payload = {"destination": BOT, "events": [event_for(ticket.code)], "ignored": "漢😀"}
    body = (" \n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n ").encode("utf-8")
    response = client.post(WEBHOOK, body, content_type="application/json", HTTP_X_LINE_SIGNATURE=signature(body))
    assert_callback(response, 200)


@pytest.mark.parametrize("fault", ["missing", "modified", "non_ascii"])
def test_given_invalid_callback_signature_when_received_then_403_without_claim(members, client, fault):
    ticket = create_line_link_intent(members[0], kind="user")
    body = encoded([event_for(ticket.code)])
    headers = {} if fault == "missing" else {"HTTP_X_LINE_SIGNATURE": signature(body + b"modified") if fault == "modified" else "非ASCII"}
    assert_callback(client.post(WEBHOOK, body, content_type="application/json", **headers), 403)
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "pending" and LineLinkReceipt.objects.count() == 0


@pytest.mark.parametrize("body", [b"{", b"[]", b'{"events":[],"events":[]}', b'\xff'])
def test_given_signed_invalid_payload_when_callback_receives_then_fixed_400(client, body):
    assert_callback(client.post(WEBHOOK, body, content_type="application/json", HTTP_X_LINE_SIGNATURE=signature(body)), 400)


@pytest.mark.parametrize("size,status", [(65537, 200), (262144, 200), (262145, 413)])
def test_given_callback_body_limits_when_reading_then_callback_has_independent_bounded_raw_limit(client, size, status):
    body = encoded([])
    body = b" " * (size - len(body)) + body
    assert_callback(client.post(WEBHOOK, body, content_type="application/json", HTTP_X_LINE_SIGNATURE=signature(body)), status)


def test_given_callback_empty_events_when_receiving_then_fixed_ack_without_any_state_changes(client):
    before = counts()
    assert_callback(callback(client, []), 200)
    assert counts() == before


def test_given_excessive_event_array_when_callback_receives_then_payload_error_is_fixed_400(client):
    assert_callback(callback(client, [{"type": "follow"}] * 101), 400)


def test_given_callback_disabled_when_received_then_fixed_503_without_server_configuration_leak(client, settings):
    settings.LINE_CHANNEL_SECRET = settings.LINE_BOT_USER_ID = None
    assert_callback(callback(client, []), 503)


@pytest.mark.parametrize("code,status", [("line_concurrent_update", 503), ("line_not_configured", 503), ("line_event_conflict", 409), ("line_request_limited", 409)])
def test_given_expected_service_failure_when_callback_receives_then_status_is_fixed_without_exception_message(client, monkeypatch, code, status):
    def fail(*args, **kwargs):
        raise ServiceConflict(code, "PRIVATE_EXCEPTION_BODY_MUST_NOT_ESCAPE")

    monkeypatch.setattr("daily_stock_report.webapp.line_webhook_view.receive_line_binding_webhook", fail)
    response = callback(client, [])
    assert_callback(response, status)
    assert "PRIVATE_EXCEPTION_BODY_MUST_NOT_ESCAPE" not in response.content.decode()


def test_given_redelivery_and_conflicting_event_when_public_callback_receives_then_receipt_is_durable_and_no_activation(members, client):
    ticket = create_line_link_intent(members[0], kind="user")
    event = event_for(ticket.code, event_id="web_persisted_event")
    assert_callback(callback(client, [event]), 200)
    event["deliveryContext"]["isRedelivery"] = True
    assert_callback(callback(client, [event]), 200)
    assert LineLinkReceipt.objects.count() == 1
    event["source"]["userId"] = "conflicting_private_actor"
    assert_callback(callback(client, [event]), 409)
    assert LineLinkReceipt.objects.count() == 1
    assert LineIdentity.objects.count() == LineConnection.objects.count() == 0


@pytest.mark.parametrize("method", ["get", "put", "delete", "options"])
def test_given_non_post_public_callback_when_requested_then_405_without_login_redirect(client, method):
    response = getattr(client, method)(WEBHOOK)
    assert response.status_code == 405 and response.headers["Allow"] == "POST"
    assert "Location" not in response.headers


def test_given_documented_route_names_when_reversed_then_urls_match_public_contract():
    identifier = uuid4()
    assert reverse("line-connections") == MANAGEMENT
    assert reverse("line-intent-create") == CREATE
    assert reverse("line-intent-detail", args=[identifier]) == detail(identifier)
    assert reverse("line-intent-cancel", args=[identifier]) == detail(identifier) + "cancel/"
    assert reverse("line-intent-confirm", args=[identifier]) == detail(identifier) + "confirm/"
    assert reverse("line-connection-revoke", args=[identifier]) == revoke(identifier)
    assert reverse("line-webhook") == WEBHOOK
