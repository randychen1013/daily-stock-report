"""Private LINE JSON adapters retain owner, password and callback boundaries."""

import base64
from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256
import hmac
import json
import re
from uuid import UUID, uuid4

import pytest
from django.contrib.auth import get_user_model
from django.http.request import HttpRequest, UnreadablePostError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from daily_stock_report.integrations.line import binding_message
from daily_stock_report.webapp.line_connection_services import confirm_line_link_intent, list_line_connections
from daily_stock_report.webapp.line_services import create_line_link_intent, receive_line_binding_webhook
from daily_stock_report.webapp.models import LineConnection, LineIdentity, LineLinkIntent, LineLinkReceipt, LineReauthGuard

pytestmark = pytest.mark.django_db
BACKEND = "django.contrib.auth.backends.ModelBackend"
BASE = "/api/v1/line/"
SECRET = "dummy-private-line-api-channel-secret"
BOT = "U" + "0" * 32
ACTOR = "private_line_api_actor_001"
GROUP = "private_line_api_group_001"
PASSWORD = "local-line-api-current-password"
ENDPOINTS = ("list", "connection", "create", "intent", "cancel", "confirm", "revoke")


@pytest.fixture(autouse=True)
def configuration(settings):
    settings.LINE_CHANNEL_SECRET = SECRET
    settings.LINE_BOT_USER_ID = BOT


@pytest.fixture
def members():
    users = get_user_model()
    return users.objects.create_user("line-api-owner", password=PASSWORD), users.objects.create_user("line-api-friend", password=PASSWORD)


def wire_event(code, *, kind="user", event_id=None):
    source = {"type": kind, "userId": ACTOR}
    if kind == "group":
        source["groupId"] = GROUP
    return {"type": "message", "mode": "active", "webhookEventId": event_id or "api_event_" + uuid4().hex,
            "timestamp": 123, "deliveryContext": {"isRedelivery": False}, "source": source,
            "message": {"type": "text", "text": binding_message(code)}}


def signed_body(events):
    body = json.dumps({"destination": BOT, "events": events}, ensure_ascii=False).encode("utf-8")
    signature = base64.b64encode(hmac.digest(SECRET.encode("ascii"), body, "sha256")).decode("ascii")
    return body, signature


def claim(owner, *, kind="user"):
    ticket = create_line_link_intent(owner, kind=kind)
    body, signature = signed_body([wire_event(ticket.code, kind=kind)])
    assert receive_line_binding_webhook(body, signature).claimed == 1
    return ticket


@pytest.fixture
def case(members):
    owner, friend = members
    personal = claim(owner)
    state = confirm_line_link_intent(owner, personal.intent_id, password=PASSWORD)
    group = claim(owner, kind="group")
    return owner, friend, LineConnection.objects.get(pk=state.connection_id), group


def path_for(case, endpoint):
    _, _, connection, ticket = case
    paths = {"list": BASE + "connections/", "connection": f"{BASE}connections/{connection.pk}/",
             "create": BASE + "requests/", "intent": f"{BASE}requests/{ticket.intent_id}/",
             "cancel": f"{BASE}requests/{ticket.intent_id}/cancel/", "confirm": f"{BASE}requests/{ticket.intent_id}/confirm/",
             "revoke": f"{BASE}connections/{connection.pk}/revoke/"}
    return paths[endpoint]


def payload_for(endpoint):
    return {"kind": "user"} if endpoint == "create" else {} if endpoint == "cancel" else {"password": PASSWORD}


def post_json(client, path, payload, **headers):
    return client.post(path, json.dumps(payload, ensure_ascii=True), content_type="application/json", **headers)


def counts():
    return tuple(model.objects.count() for model in (LineLinkIntent, LineLinkReceipt, LineIdentity, LineConnection, LineReauthGuard))


def assert_json(response, status=200):
    assert response.status_code == status
    assert response.headers["Content-Type"].split(";")[0] == "application/json"
    assert "private" in response.headers["Cache-Control"] and "no-store" in response.headers["Cache-Control"]
    assert "Access-Control-Allow-Origin" not in response.headers
    body = response.json()
    assert body["api_version"] == "1"
    for private in (ACTOR, GROUP, BOT, SECRET, PASSWORD):
        assert private not in response.content.decode()
    return body


def assert_error(response, status, code):
    body = assert_json(response, status)
    assert body["error"]["code"] == code
    return body


def assert_connection(value):
    assert set(value) == {"id", "kind", "state", "target_suffix", "created_at", "revoked_at"}
    assert str(UUID(value["id"])) == value["id"]
    assert value["state"] in ("active", "revoked")
    assert datetime.fromisoformat(value["created_at"]).utcoffset() is not None
    if value["revoked_at"] is not None:
        assert datetime.fromisoformat(value["revoked_at"]).utcoffset() is not None


def assert_intent(value):
    assert set(value) == {"id", "kind", "state", "expires_at", "claimed_at", "target_suffix"}
    assert str(UUID(value["id"])) == value["id"]
    assert datetime.fromisoformat(value["expires_at"]).utcoffset() is not None
    if value["claimed_at"] is not None:
        assert datetime.fromisoformat(value["claimed_at"]).utcoffset() is not None


def test_given_member_when_listing_private_line_connections_then_versioned_json_is_available(members, client):
    owner, _ = members
    client.force_login(owner, backend=BACKEND)
    response = client.get("/api/v1/line/connections/")
    body = assert_json(response)
    assert body["results"] == [] and body["page"] == body["total_pages"] == 1
    assert body["count"] == 0 and body["page_size"] == 25


def test_given_new_request_when_created_then_only_ticket_response_contains_message_and_get_cannot_recover_code(members, client):
    owner, _ = members
    client.force_login(owner, backend=BACKEND)
    ticket = assert_json(post_json(client, BASE + "requests/", {"kind": "user"}), 201)["ticket"]
    assert set(ticket) == {"id", "kind", "message", "expires_at"} and ticket["kind"] == "user"
    match = re.fullmatch(r"綁定選股 ([A-Za-z0-9_-]{32})", ticket["message"])
    assert match is not None
    code = match.group(1)
    assert datetime.fromisoformat(ticket["expires_at"]).utcoffset() is not None
    assert code not in json.dumps(dict(client.session))
    intent = LineLinkIntent.objects.get(pk=ticket["id"])
    assert intent.code_digest == sha256(code.encode("ascii")).hexdigest()
    assert code not in str(LineLinkIntent.objects.values().get(pk=intent.pk))
    before = counts()
    response = client.get(f"{BASE}requests/{intent.pk}/")
    dto = assert_json(response)["intent"]
    assert_intent(dto)
    assert dto["state"] == "pending" and dto["claimed_at"] is None and dto["target_suffix"] is None
    assert code not in response.content.decode() and "message" not in dto and counts() == before
    cancelled = assert_json(post_json(client, f"{BASE}requests/{intent.pk}/cancel/", {}))["intent"]
    assert_intent(cancelled)
    assert cancelled["state"] == "cancelled"


def test_given_second_member_when_creating_and_cancelling_own_request_then_no_first_member_privilege_is_required(case, client):
    _, friend, _, _ = case
    client.force_login(friend, backend=BACKEND)
    ticket = assert_json(post_json(client, BASE + "requests/", {"kind": "user"}), 201)["ticket"]
    assert LineLinkIntent.objects.get(pk=ticket["id"]).owner_id == friend.pk
    dto = assert_json(client.get(f"{BASE}requests/{ticket['id']}/"))["intent"]
    assert dto["state"] == "pending"
    assert assert_json(post_json(client, f"{BASE}requests/{ticket['id']}/cancel/", {}))["intent"]["state"] == "cancelled"


@pytest.mark.parametrize("kind", [None, True, "", "room", [], {}])
def test_given_kind_outside_user_or_group_when_creating_then_invalid_request_without_intent(members, client, kind):
    client.force_login(members[0], backend=BACKEND)
    before = counts()
    assert_error(post_json(client, BASE + "requests/", {"kind": kind}), 400, "invalid_request")
    assert counts() == before


def test_given_owner_when_getting_connection_and_intent_then_dtos_are_private_and_reads_do_not_write(case, client):
    owner, _, connection, ticket = case
    client.force_login(owner, backend=BACKEND)
    before = counts()
    listed = assert_json(client.get(path_for(case, "list")))
    assert listed["count"] == 1 and len(listed["results"]) == 1
    value = assert_json(client.get(path_for(case, "connection")))["connection"]
    assert_connection(value)
    assert value["id"] == str(connection.pk) and value["target_suffix"].endswith(ACTOR[-6:])
    dto = assert_json(client.get(path_for(case, "intent")))["intent"]
    assert_intent(dto)
    assert dto["id"] == str(ticket.intent_id) and dto["state"] == "claimed"
    assert dto["target_suffix"].endswith(GROUP[-6:])
    assert counts() == before


def test_given_api_created_requests_when_callback_claims_then_dm_and_group_require_explicit_api_confirmation(members, client):
    owner, _ = members
    client.force_login(owner, backend=BACKEND)
    public = Client(enforce_csrf_checks=True)
    for kind in ("user", "group"):
        ticket = assert_json(post_json(client, BASE + "requests/", {"kind": kind}), 201)["ticket"]
        code = ticket["message"].removeprefix("綁定選股 ")
        body, signature = signed_body([wire_event(code, kind=kind)])
        acknowledged = public.post("/integrations/line/webhook/", body, content_type="application/json", HTTP_X_LINE_SIGNATURE=signature)
        assert acknowledged.status_code == 200 and acknowledged.json() == {"ok": True}
        assert LineConnection.objects.count() == (0 if kind == "user" else 1)
        response = post_json(client, f"{BASE}requests/{ticket['id']}/confirm/", {"password": PASSWORD})
        connection = assert_json(response)["connection"]
        assert_connection(connection)
        assert connection["kind"] == kind and connection["state"] == "active"
        assert_error(post_json(client, f"{BASE}requests/{ticket['id']}/confirm/", {"password": PASSWORD}), 409, "line_intent_confirmed")
    group = LineConnection.objects.get(owner=owner, kind="group")
    personal = LineConnection.objects.get(owner=owner, kind="user")
    assert group.identity_id == personal.identity_id and LineIdentity.objects.count() == 1
    revoked = assert_json(post_json(client, f"{BASE}connections/{group.pk}/revoke/", {"password": PASSWORD}))["connection"]
    assert revoked["state"] == "revoked" and revoked["revoked_at"]
    personal.refresh_from_db()
    assert personal.revoked_at is None
    assert_json(post_json(client, f"{BASE}connections/{personal.pk}/revoke/", {"password": PASSWORD}))
    assert LineIdentity.objects.get().revoked_at is not None and LineLinkReceipt.objects.count() == 2


@pytest.mark.parametrize("privileged", [False, True])
@pytest.mark.parametrize("endpoint", ["connection", "intent", "cancel", "confirm", "revoke"])
def test_given_another_members_private_uuid_when_accessed_then_staff_has_no_override_and_owner_check_precedes_parser(case, client, privileged, endpoint):
    _, friend, _, _ = case
    friend.is_staff = friend.is_superuser = privileged
    friend.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(friend, backend=BACKEND)
    before = counts()
    response = client.get(path_for(case, endpoint)) if endpoint in ("connection", "intent") else client.post(
        path_for(case, endpoint), b"deliberately not json", content_type="application/json")
    assert_error(response, 403, "permission_denied")
    assert assert_json(client.get(path_for(case, "list")))["results"] == []
    assert counts() == before


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_given_anonymous_request_when_using_line_api_then_json_401_replaces_login_html(case, client, endpoint):
    before = counts()
    response = client.get(path_for(case, endpoint)) if endpoint in ("list", "connection", "intent") else post_json(
        client, path_for(case, endpoint), payload_for(endpoint))
    assert_error(response, 401, "authentication_required")
    assert "Location" not in response.headers and counts() == before


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_given_deactivated_session_when_using_line_api_then_fresh_membership_denies_access(case, client, endpoint):
    owner, _, _, _ = case
    client.force_login(owner, backend=BACKEND)
    get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
    before = counts()
    response = client.get(path_for(case, endpoint)) if endpoint in ("list", "connection", "intent") else post_json(
        client, path_for(case, endpoint), payload_for(endpoint))
    assert response.status_code in (401, 403)
    assert_error(response, response.status_code, "authentication_required" if response.status_code == 401 else "permission_denied")
    assert counts() == before


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_given_wrong_method_when_using_line_endpoint_then_json_405_without_product_change(case, client, endpoint):
    client.force_login(case[0], backend=BACKEND)
    read = endpoint in ("list", "connection", "intent")
    before = counts()
    response = post_json(client, path_for(case, endpoint), {}) if read else client.get(path_for(case, endpoint))
    assert_error(response, 405, "method_not_allowed")
    assert response.headers["Allow"] == ("GET" if read else "POST") and counts() == before


@pytest.mark.parametrize("endpoint", ["connection", "intent", "cancel", "confirm", "revoke"])
@pytest.mark.parametrize("identifier", ["not-a-uuid", "00000000-0000-0000-0000-000000000099"])
def test_given_invalid_or_missing_private_uuid_when_using_line_api_then_json_404(case, client, endpoint, identifier):
    client.force_login(case[0], backend=BACKEND)
    old = str(case[2].pk) if endpoint in ("connection", "revoke") else str(case[3].intent_id)
    path = path_for(case, endpoint).replace(old, identifier)
    response = client.get(path) if endpoint in ("connection", "intent") else post_json(client, path, payload_for(endpoint))
    assert_error(response, 404, "not_found")


@pytest.mark.parametrize("endpoint", ["create", "cancel", "confirm", "revoke"])
@pytest.mark.parametrize("key", ["owner", "target", "actor", "bot", "verified", "secret", "evaluator"])
def test_given_forbidden_control_key_when_writing_then_exact_schema_rejects_it_without_echo(case, client, endpoint, key):
    client.force_login(case[0], backend=BACKEND)
    payload = payload_for(endpoint)
    payload[key] = "PRIVATE_OVERRIDE_VALUE"
    before = counts()
    response = post_json(client, path_for(case, endpoint), payload)
    assert_error(response, 400, "invalid_request")
    assert "PRIVATE_OVERRIDE_VALUE" not in response.content.decode() and counts() == before


@pytest.mark.parametrize("body", [b"", b"[]", b"null", b'"string"', b"true", b"{"])
def test_given_empty_or_non_object_json_when_creating_then_fixed_400(members, client, body):
    client.force_login(members[0], backend=BACKEND)
    before = counts()
    response = client.post(BASE + "requests/", body, content_type="application/json", CONTENT_TYPE="application/json")
    assert_error(response, 400, "invalid_request")
    assert counts() == before


@pytest.mark.parametrize("body", [b'{"kind":"user","kind":"group"}', b'{"kind":{"nested":1,"nested":2}}',
                                  b'{"kind":NaN}', b'{"kind":Infinity}', b'{"kind":1e9999}', b'{"kind":"\\ud800"}',
                                  b'{"kind":"bad\xffutf8"}'])
def test_given_ambiguous_or_invalid_utf8_json_when_creating_then_strict_shared_reader_rejects_it(members, client, body):
    client.force_login(members[0], backend=BACKEND)
    before = counts()
    assert_error(client.post(BASE + "requests/", body, content_type="application/json"), 400, "invalid_request")
    assert counts() == before


@pytest.mark.parametrize("content_type", ["text/plain", "application/x-www-form-urlencoded", "application/json; charset=iso-8859-1"])
def test_given_non_utf8_json_media_when_creating_then_415_without_mutation(members, client, content_type):
    client.force_login(members[0], backend=BACKEND)
    before = counts()
    response = client.post(BASE + "requests/", b'{"kind":"user"}', content_type=content_type)
    assert_error(response, 415, "unsupported_media_type")
    assert counts() == before


@pytest.mark.parametrize("limit", [64, 65536])
def test_given_configured_body_cap_when_creating_then_exact_limit_is_allowed_and_next_byte_rejected(members, client, settings, limit):
    client.force_login(members[0], backend=BACKEND)
    settings.DATA_UPLOAD_MAX_MEMORY_SIZE = limit
    small = b'{"kind":"user"}'
    body = b" " * (limit - len(small)) + small
    assert_json(client.post(BASE + "requests/", body, content_type="application/json"), 201)
    before = counts()
    assert_error(client.post(BASE + "requests/", body + b" ", content_type="application/json"), 413, "payload_too_large")
    assert counts() == before


def test_given_request_stream_read_error_when_creating_then_fixed_json_400_does_not_echo_exception(members, client, monkeypatch):
    client.force_login(members[0], backend=BACKEND)

    def unreadable(*args, **kwargs):
        raise UnreadablePostError("PRIVATE_STREAM_FAILURE")

    monkeypatch.setattr(HttpRequest, "read", unreadable)
    before = counts()
    response = post_json(client, BASE + "requests/", {"kind": "user"})
    assert_error(response, 400, "invalid_request")
    assert "PRIVATE_STREAM_FAILURE" not in response.content.decode() and counts() == before


@pytest.mark.parametrize("password", [None, True, [], {}, "", "X" * 1025])
@pytest.mark.parametrize("endpoint", ["confirm", "revoke"])
def test_given_invalid_password_schema_when_posting_then_no_reauth_failure_is_recorded(case, client, endpoint, password):
    client.force_login(case[0], backend=BACKEND)
    before = list(LineReauthGuard.objects.values())
    assert_error(post_json(client, path_for(case, endpoint), {"password": password}), 400, "invalid_request")
    assert list(LineReauthGuard.objects.values()) == before


def test_given_wrong_password_across_api_operations_when_fifth_failure_occurs_then_counter_is_durable_and_values_never_echo(case, client):
    owner, _, connection, ticket = case
    client.force_login(owner, backend=BACKEND)
    for attempt in range(1, 6):
        endpoint = "confirm" if attempt % 2 else "revoke"
        response = post_json(client, path_for(case, endpoint), {"password": "PRIVATE_WRONG_PASSWORD"})
        assert_error(response, 409, "line_password_invalid" if attempt < 5 else "line_reauth_limited")
        assert "PRIVATE_WRONG_PASSWORD" not in response.content.decode()
        assert LineReauthGuard.objects.get(owner=owner).failed_attempts == attempt
    assert_error(post_json(client, path_for(case, "confirm"), {"password": PASSWORD}), 409, "line_reauth_limited")
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "claimed"
    assert LineConnection.objects.get(pk=connection.pk).revoked_at is None


@pytest.mark.parametrize("endpoint", ["create", "cancel", "confirm", "revoke"])
def test_given_real_csrf_checks_when_private_line_post_has_no_token_then_json_csrf_failure(case, endpoint):
    client = Client(enforce_csrf_checks=True)
    client.force_login(case[0], backend=BACKEND)
    assert_json(client.get("/api/v1/session/"))
    before = counts()
    assert_error(post_json(client, path_for(case, endpoint), payload_for(endpoint)), 403, "csrf_failed")
    assert counts() == before


def test_given_valid_session_csrf_token_when_confirming_and_revoking_then_same_origin_api_is_operable(case):
    client = Client(enforce_csrf_checks=True)
    client.force_login(case[0], backend=BACKEND)
    token = assert_json(client.get("/api/v1/session/"))["csrf_token"]
    result = assert_json(post_json(client, path_for(case, "confirm"), {"password": PASSWORD}, HTTP_X_CSRFTOKEN=token))
    assert_connection(result["connection"])
    assert_json(post_json(client, f"{BASE}connections/{result['connection']['id']}/revoke/", {"password": PASSWORD}, HTTP_X_CSRFTOKEN=token))
    created = assert_json(post_json(client, BASE + "requests/", {"kind": "user"}, HTTP_X_CSRFTOKEN=token), 201)["ticket"]
    assert_json(post_json(client, f"{BASE}requests/{created['id']}/cancel/", {}, HTTP_X_CSRFTOKEN=token))


@pytest.mark.parametrize("page", ["", "0", "-1", "+1", "1.0", " 1", "١", "１", "abc"])
def test_given_invalid_page_when_listing_then_standard_invalid_page_error(members, client, page):
    client.force_login(members[0], backend=BACKEND)
    assert_error(client.get(BASE + "connections/", {"page": page}), 400, "invalid_page")


def test_given_duplicate_or_out_of_range_page_when_listing_then_standard_errors(members, client):
    client.force_login(members[0], backend=BACKEND)
    assert_error(client.get(BASE + "connections/?page=1&page=2"), 400, "invalid_page")
    assert_error(client.get(BASE + "connections/", {"page": "2"}), 404, "not_found")


def test_given_twenty_six_private_dtos_when_paging_then_created_at_and_id_descending_boundary_is_stable(case, client, monkeypatch):
    owner, _, _, _ = case
    seed = list_line_connections(owner)[0]
    now = timezone.now()
    values = tuple(replace(seed, connection_id=UUID(int=number + 1), state="revoked" if number % 2 else "active",
                           created_at=now - timedelta(minutes=number // 3),
                           revoked_at=now if number % 2 else None) for number in range(26))
    expected = sorted(values, key=lambda item: (item.created_at, item.connection_id), reverse=True)
    monkeypatch.setattr("daily_stock_report.webapp.api_line_views.list_line_connections", lambda user: values)
    client.force_login(owner, backend=BACKEND)
    before = counts()
    first = assert_json(client.get(BASE + "connections/"))
    second = assert_json(client.get(BASE + "connections/", {"page": "2"}))
    assert first["count"] == second["count"] == 26 and first["page_size"] == second["page_size"] == 25
    assert first["total_pages"] == second["total_pages"] == 2
    assert first["has_next"] is True and first["has_previous"] is False
    assert second["has_next"] is False and second["has_previous"] is True
    assert [row["id"] for row in first["results"]] == [str(item.connection_id) for item in expected[:25]]
    assert [row["id"] for row in second["results"]] == [str(expected[25].connection_id)]
    for row in [*first["results"], *second["results"]]:
        assert_connection(row)
    assert counts() == before


def test_given_disabled_channel_when_owner_reads_cancels_or_revokes_then_private_controls_still_work(case, client, settings):
    owner, _, _, _ = case
    client.force_login(owner, backend=BACKEND)
    settings.LINE_CHANNEL_SECRET = settings.LINE_BOT_USER_ID = None
    for endpoint in ("list", "connection", "intent"):
        assert_json(client.get(path_for(case, endpoint)))
    assert_error(post_json(client, path_for(case, "create"), {"kind": "user"}), 409, "line_not_configured")
    assert_error(post_json(client, path_for(case, "confirm"), {"password": PASSWORD}), 409, "line_not_configured")
    assert assert_json(post_json(client, path_for(case, "cancel"), {}))["intent"]["state"] == "cancelled"
    assert assert_json(post_json(client, path_for(case, "revoke"), {"password": PASSWORD}))["connection"]["state"] == "revoked"


def test_given_documented_route_names_when_reversed_then_all_seven_paths_match(case):
    names = {"list": "api-line-connections", "connection": "api-line-connection", "create": "api-line-request-create",
             "intent": "api-line-request", "cancel": "api-line-request-cancel", "confirm": "api-line-request-confirm", "revoke": "api-line-connection-revoke"}
    for endpoint, name in names.items():
        args = [case[2].pk] if endpoint in ("connection", "revoke") else [case[3].intent_id] if endpoint in ("intent", "cancel", "confirm") else []
        assert reverse(name, args=args) == path_for(case, endpoint)
