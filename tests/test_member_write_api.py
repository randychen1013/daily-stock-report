"""Session-authenticated writes preserve preview ownership and confirmation."""

from datetime import timedelta
from importlib.metadata import version
import json

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from daily_stock_report.strategy_config import default_settings
from daily_stock_report.webapp.evaluation import evaluate_settings
from daily_stock_report.webapp.models import ScreeningRun, SettingPreview, Strategy, StrategyRevision
from daily_stock_report.webapp.services import confirm_preview, create_preview


pytestmark = pytest.mark.django_db
BACKEND = "django.contrib.auth.backends.ModelBackend"
NEW_PREVIEW = "/api/v1/strategy-previews/"


@pytest.fixture
def members():
    users = get_user_model()
    return users.objects.create_user("write-api-owner"), users.objects.create_user("write-api-friend")


@pytest.fixture
def saved(members):
    owner, friend = members
    original = create_preview(owner, name="Original API strategy", config=default_settings())
    strategy = confirm_preview(owner, original.pk)
    draft = create_preview(owner, strategy_id=strategy.pk, name="Private API draft",
                           config=default_settings(), expected_revision=1)
    return owner, friend, strategy, draft


def product_counts():
    return tuple(model.objects.count() for model in (Strategy, StrategyRevision, SettingPreview, ScreeningRun))


def assert_json(response, status):
    assert response.status_code == status
    assert response.headers["Content-Type"].split(";")[0] == "application/json"
    assert "private" in response.headers["Cache-Control"] and "no-store" in response.headers["Cache-Control"]
    body = response.json()
    assert body["api_version"] == "1"
    return body


def assert_error(response, status, code):
    body = assert_json(response, status)
    assert body["error"]["code"] == code
    return body["error"]


def post_json(client, path, value, **headers):
    return client.post(path, json.dumps(value, ensure_ascii=True), content_type="application/json", **headers)


def endpoint(saved, operation):
    _, _, strategy, draft = saved
    if operation == "new":
        return NEW_PREVIEW, {"name": "New API preview", "config": default_settings()}
    if operation == "update":
        return f"/api/v1/strategies/{strategy.pk}/previews/", {
            "name": "Changed API preview", "config": default_settings(), "expected_revision": 1}
    if operation == "preview":
        return f"/api/v1/previews/{draft.pk}/", None
    if operation == "confirm":
        return f"/api/v1/previews/{draft.pk}/confirm/", {}
    return f"/api/v1/strategies/{strategy.pk}/run/", {"expected_revision": 1}


def test_given_member_when_creating_preview_then_saved_draft_is_returned_as_json(members, client):
    owner, _ = members
    client.force_login(owner, backend=BACKEND)
    config = default_settings()
    body = assert_json(post_json(client, NEW_PREVIEW, {"name": "API draft", "config": config}), 201)
    draft = body["preview"]
    assert set(draft) == {"id", "strategy_id", "expected_revision", "name", "config", "config_digest",
                          "result", "expires_at", "consumed_at"}
    assert draft["strategy_id"] is None and draft["expected_revision"] == 0
    assert draft["name"] == "API draft" and draft["config"] == config
    assert draft["result"] == evaluate_settings(config)
    assert draft["expires_at"] and draft["consumed_at"] is None
    assert Strategy.objects.count() == StrategyRevision.objects.count() == ScreeningRun.objects.count() == 0
    assert SettingPreview.objects.get(pk=draft["id"]).owner_id == owner.pk
    viewed = assert_json(client.get(f"/api/v1/previews/{draft['id']}/"), 200)
    assert viewed["preview"] == draft
    confirmed = assert_json(post_json(client, f"/api/v1/previews/{draft['id']}/confirm/", {}), 200)
    strategy = Strategy.objects.get(pk=confirmed["strategy"]["id"])
    assert strategy.owner_id == owner.pk and strategy.name == "API draft" and strategy.config == config
    assert confirmed["strategy"]["can_edit"] is True
    assert Strategy.objects.count() == StrategyRevision.objects.count() == 1
    assert SettingPreview.objects.get(pk=draft["id"]).consumed_at is not None


def test_given_owner_update_when_previewing_then_only_confirmation_changes_the_saved_revision(saved, client):
    owner, _, strategy, _ = saved
    client.force_login(owner, backend=BACKEND)
    config = default_settings()
    config["markets"]["US"]["filters"]["rs_threshold"] = 90
    path, payload = endpoint(saved, "update")
    payload.update(name="API revision two", config=config)
    draft = assert_json(post_json(client, path, payload), 201)["preview"]
    assert draft["strategy_id"] == str(strategy.pk) and draft["expected_revision"] == 1
    strategy.refresh_from_db()
    assert strategy.revision == 1 and strategy.name == "Original API strategy"
    response = assert_json(post_json(client, f"/api/v1/previews/{draft['id']}/confirm/", {}), 200)
    strategy.refresh_from_db()
    assert strategy.revision == 2 and strategy.config == config and strategy.name == "API revision two"
    assert response["strategy"]["revision"] == 2 and strategy.history.count() == 2


@pytest.mark.parametrize("privileged", [False, True])
@pytest.mark.parametrize("operation", ["preview", "update", "confirm", "run"])
def test_given_another_members_draft_or_strategy_when_writing_then_staff_has_no_override(
        saved, client, monkeypatch, privileged, operation):
    _, friend, _, _ = saved
    friend.is_staff = friend.is_superuser = privileged
    friend.save(update_fields=["is_staff", "is_superuser"])

    def forbidden(*args, **kwargs):
        pytest.fail("Ownership must be checked before evaluation")

    monkeypatch.setattr("daily_stock_report.webapp.evaluation.evaluate_settings", forbidden)
    monkeypatch.setattr("daily_stock_report.webapp.api_write_views.evaluate_settings", forbidden)
    monkeypatch.setattr("daily_stock_report.webapp.run_services.evaluate_settings", forbidden)
    client.force_login(friend, backend=BACKEND)
    path, payload = endpoint(saved, operation)
    before = product_counts()
    response = client.get(path) if operation == "preview" else post_json(client, path, payload)
    assert_error(response, 403, "permission_denied")
    assert product_counts() == before


@pytest.mark.parametrize("revision", [None, 0, -1, True, "1", 1.0])
@pytest.mark.parametrize("operation", ["update", "run"])
def test_given_invalid_revision_type_when_writing_then_request_is_rejected_before_changes(saved, client, revision, operation):
    client.force_login(saved[0], backend=BACKEND)
    path, payload = endpoint(saved, operation)
    payload["expected_revision"] = revision
    before = product_counts()
    assert_error(post_json(client, path, payload), 400, "invalid_request")
    assert product_counts() == before


@pytest.mark.parametrize("operation", ["update", "run"])
def test_given_old_expected_revision_when_writing_then_existing_service_conflict_is_preserved(saved, client, operation):
    owner, _, strategy, draft = saved
    confirm_preview(owner, draft.pk)
    client.force_login(owner, backend=BACKEND)
    before = product_counts()
    path, payload = endpoint(saved, operation)
    assert_error(post_json(client, path, payload), 409, "stale_revision")
    strategy.refresh_from_db()
    assert strategy.revision == 2 and product_counts() == before


@pytest.mark.parametrize("state,code", [("replayed", "replayed_preview"), ("expired", "expired_preview"), ("stale", "stale_revision")])
def test_given_unconfirmable_draft_when_confirming_then_no_extra_strategy_or_revision_is_created(saved, client, state, code):
    owner, _, strategy, draft = saved
    if state == "replayed":
        confirm_preview(owner, draft.pk)
    elif state == "expired":
        SettingPreview.objects.filter(pk=draft.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    else:
        winner = create_preview(owner, strategy_id=strategy.pk, name="Winner", config=default_settings(), expected_revision=1)
        confirm_preview(owner, winner.pk)
    client.force_login(owner, backend=BACKEND)
    before = product_counts()
    path, payload = endpoint(saved, "confirm")
    assert_error(post_json(client, path, payload), 409, code)
    assert product_counts() == before


def test_given_owner_when_running_twice_then_identical_saved_run_is_reused(saved, client):
    client.force_login(saved[0], backend=BACKEND)
    path, payload = endpoint(saved, "run")
    first = assert_json(post_json(client, path, payload), 201)
    second = assert_json(post_json(client, path, payload), 200)
    assert first["created"] is True and second["created"] is False
    assert first["run"] == second["run"] and first["run"]["settings_revision"] == 1
    assert ScreeningRun.objects.count() == 1


@pytest.mark.parametrize("content_type", ["text/plain", "application/x-www-form-urlencoded", "application/ld+json", "application/json; charset=iso-8859-1"])
def test_given_non_utf8_json_media_when_creating_draft_then_415_preserves_product_state(members, client, content_type):
    client.force_login(members[0], backend=BACKEND)
    before = product_counts()
    response = client.post(NEW_PREVIEW, json.dumps({"name": "API draft", "config": default_settings()}), content_type=content_type)
    assert_error(response, 415, "unsupported_media_type")
    assert product_counts() == before


@pytest.mark.parametrize("body", [b"", b"[]", b"null", b'"string"', b"1", b"true", b"{"])
def test_given_empty_or_non_object_json_when_creating_draft_then_400_without_product_writes(members, client, body):
    client.force_login(members[0], backend=BACKEND)
    before = product_counts()
    # Django's Client omits Content-Type automatically for an empty body.
    response = client.post(NEW_PREVIEW, body, content_type="application/json", CONTENT_TYPE="application/json")
    assert_error(response, 400, "invalid_request")
    assert product_counts() == before


@pytest.mark.parametrize("malformation", ["duplicate_root", "duplicate_nested", "nan", "infinity", "overflow_float", "invalid_utf8", "surrogate"])
def test_given_ambiguous_or_non_unicode_json_when_creating_draft_then_invalid_request(members, client, malformation):
    client.force_login(members[0], backend=BACKEND)
    body = json.dumps({"name": "API draft", "config": default_settings()})
    if malformation == "duplicate_root":
        body = body.replace('"name": "API draft"', '"name": "API draft", "name": "DUPLICATE"')
    elif malformation == "duplicate_nested":
        body = body.replace('"rs_threshold": 80', '"rs_threshold": 80, "rs_threshold": 99', 1)
    elif malformation in ("nan", "infinity", "overflow_float"):
        value = {"nan": "NaN", "infinity": "Infinity", "overflow_float": "1e10000"}[malformation]
        body = body.replace('"rs_threshold": 80', '"rs_threshold": ' + value, 1)
    elif malformation == "invalid_utf8":
        body = body.encode().replace(b"API draft", b"bad\xffname")
    else:
        body = body.replace("API draft", "bad\\ud800name")
    before = product_counts()
    assert_error(client.post(NEW_PREVIEW, body, content_type="application/json"), 400, "invalid_request")
    assert product_counts() == before


def test_given_body_over_sixty_four_kib_when_creating_draft_then_413_before_evaluation(members, client):
    client.force_login(members[0], backend=BACKEND)
    body = json.dumps({"name": "API draft", "config": default_settings()}).encode()
    body = b" " * (65537 - len(body)) + body
    before = product_counts()
    assert_error(client.post(NEW_PREVIEW, body, content_type="application/json"), 413, "payload_too_large")
    assert product_counts() == before


@pytest.mark.parametrize("operation", ["new", "update", "confirm", "run"])
@pytest.mark.parametrize("key", ["owner_id", "source", "evaluator", "recipient"])
def test_given_unknown_control_field_when_writing_then_it_is_not_accepted(saved, client, operation, key):
    client.force_login(saved[0], backend=BACKEND)
    path, payload = endpoint(saved, operation)
    payload[key] = "UNTRUSTED_OVERRIDE"
    before = product_counts()
    response = post_json(client, path, payload)
    assert_error(response, 400, "invalid_request")
    assert "UNTRUSTED_OVERRIDE" not in response.content.decode()
    assert product_counts() == before


@pytest.mark.parametrize("operation", ["new", "update", "confirm", "run"])
def test_given_missing_required_keys_when_writing_then_400_invalid_request(saved, client, operation):
    client.force_login(saved[0], backend=BACKEND)
    path, payload = endpoint(saved, operation)
    before = product_counts()
    if operation == "confirm":
        response = client.post(path, b"", content_type="application/json", CONTENT_TYPE="application/json")
    else:
        payload.pop("config" if operation in ("new", "update") else "expected_revision")
        response = post_json(client, path, payload)
    assert_error(response, 400, "invalid_request")
    assert product_counts() == before


@pytest.mark.parametrize("name", [None, True, "", "   ", "x" * 81, "bad\x00name", "bad\nname", "bad\rname", "bad\tname", "bad\x7fname", "bad\x85name"])
def test_given_invalid_name_when_creating_preview_then_400_without_storing_it(members, client, name):
    client.force_login(members[0], backend=BACKEND)
    before = product_counts()
    body = assert_json(post_json(client, NEW_PREVIEW, {"name": name, "config": default_settings()}), 400)
    assert body["error"]["code"] in ("invalid_request", "invalid_settings")
    assert product_counts() == before


def test_given_html_name_when_confirming_then_json_keeps_text_and_html_views_escape_it(members, client):
    owner, _ = members
    name = '<script>alert("preview")</script>'
    client.force_login(owner, backend=BACKEND)
    draft = assert_json(post_json(client, NEW_PREVIEW, {"name": name, "config": default_settings()}), 201)["preview"]
    assert draft["name"] == name
    html = client.get(reverse("preview-detail", args=[draft["id"]])).content.decode()
    assert "<script>alert" not in html and "&lt;script&gt;" in html
    strategy = assert_json(post_json(client, f"/api/v1/previews/{draft['id']}/confirm/", {}), 200)["strategy"]
    assert strategy["name"] == name
    html = client.get(reverse("strategy-detail", args=[strategy["id"]])).content.decode()
    assert "<script>alert" not in html and "&lt;script&gt;" in html


def test_given_invalid_settings_when_previewing_then_issues_only_expose_codes_and_schema_paths(members, client):
    client.force_login(members[0], backend=BACKEND)
    config = default_settings()
    config["markets"]["US"]["filters"]["rs_threshold"] = "PRIVATE_INVALID_VALUE"
    before = product_counts()
    response = post_json(client, NEW_PREVIEW, {"name": "Invalid settings", "config": config})
    error = assert_error(response, 400, "invalid_settings")
    assert error["issues"]
    assert all(set(issue) == {"code", "path"} for issue in error["issues"])
    assert all(isinstance(issue["code"], str) and issue["path"].startswith("$") for issue in error["issues"])
    assert "PRIVATE_INVALID_VALUE" not in response.content.decode()
    assert product_counts() == before


def test_given_unconfigured_source_when_previewing_then_unavailable_result_is_preserved_without_network(members, client, settings, monkeypatch):
    settings.STOCK_REPORT_SOURCE = "not-ready"

    def forbidden(*args, **kwargs):
        pytest.fail("An unavailable configured source must not trigger a third-party request")

    monkeypatch.setattr("urllib.request.urlopen", forbidden)
    client.force_login(members[0], backend=BACKEND)
    draft = assert_json(post_json(client, NEW_PREVIEW, {"name": "Waiting for source", "config": default_settings()}), 201)["preview"]
    assert draft["result"]["status"] == "data_unavailable"
    assert "markets" not in draft["result"] and Strategy.objects.count() == 0


@pytest.mark.parametrize("operation", ["new", "update", "run"])
def test_given_member_disabled_during_evaluation_when_service_rechecks_then_no_new_draft_or_run_is_saved(
        saved, client, monkeypatch, operation):
    owner, _, _, _ = saved
    client.force_login(owner, backend=BACKEND)
    before = product_counts()

    def deactivate(config):
        get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
        return evaluate_settings(config)

    target = "run_services" if operation == "run" else "api_write_views"
    monkeypatch.setattr(f"daily_stock_report.webapp.{target}.evaluate_settings", deactivate)
    path, payload = endpoint(saved, operation)
    assert_error(post_json(client, path, payload), 403, "permission_denied")
    assert product_counts() == before


@pytest.mark.parametrize("operation", ["update", "run"])
def test_given_strategy_changes_during_evaluation_when_service_rechecks_then_old_result_cannot_overwrite_winner(
        saved, client, monkeypatch, operation):
    owner, _, strategy, _ = saved
    winner_config = default_settings()
    winner_config["markets"]["US"]["filters"]["rs_threshold"] = 90
    winner = create_preview(owner, strategy_id=strategy.pk, name="Concurrent winning revision",
                            config=winner_config, expected_revision=1)
    client.force_login(owner, backend=BACKEND)
    previews_before = SettingPreview.objects.count()

    def change_revision(config):
        result = evaluate_settings(config)
        confirm_preview(owner, winner.pk)
        return result

    target = "run_services" if operation == "run" else "api_write_views"
    monkeypatch.setattr(f"daily_stock_report.webapp.{target}.evaluate_settings", change_revision)
    path, payload = endpoint(saved, operation)
    assert_error(post_json(client, path, payload), 409, "stale_revision")
    strategy.refresh_from_db()
    assert strategy.revision == 2 and strategy.name == "Concurrent winning revision"
    assert strategy.config == winner_config and strategy.history.count() == 2
    assert SettingPreview.objects.count() == previews_before and ScreeningRun.objects.count() == 0


@pytest.mark.parametrize("operation", ["new", "update", "preview", "confirm", "run"])
def test_given_anonymous_request_when_accessing_write_api_then_json_401(saved, client, operation):
    path, payload = endpoint(saved, operation)
    before = product_counts()
    response = client.get(path) if operation == "preview" else post_json(client, path, payload)
    assert_error(response, 401, "authentication_required")
    assert "Location" not in response.headers and product_counts() == before


@pytest.mark.parametrize("operation", ["new", "update", "preview", "confirm", "run"])
def test_given_deactivated_member_when_accessing_write_api_then_it_cannot_read_or_mutate(saved, client, operation):
    owner, _, _, _ = saved
    client.force_login(owner, backend=BACKEND)
    get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
    path, payload = endpoint(saved, operation)
    before = product_counts()
    response = client.get(path) if operation == "preview" else post_json(client, path, payload)
    assert response.status_code in (401, 403)
    code = "authentication_required" if response.status_code == 401 else "permission_denied"
    assert_error(response, response.status_code, code)
    assert product_counts() == before


@pytest.mark.parametrize("operation", ["new", "update", "confirm", "run"])
def test_given_non_post_method_when_accessing_write_endpoint_then_json_405(saved, client, operation):
    client.force_login(saved[0], backend=BACKEND)
    path, _ = endpoint(saved, operation)
    before = product_counts()
    response = client.get(path)
    assert_error(response, 405, "method_not_allowed")
    assert response.headers["Allow"] == "POST" and product_counts() == before


def test_given_post_to_private_preview_read_when_requesting_then_405_without_mutation(saved, client):
    client.force_login(saved[0], backend=BACKEND)
    before = product_counts()
    path, _ = endpoint(saved, "preview")
    response = post_json(client, path, {})
    assert_error(response, 405, "method_not_allowed")
    assert response.headers["Allow"] == "GET" and product_counts() == before


@pytest.mark.parametrize("operation", ["update", "preview", "confirm", "run"])
def test_given_invalid_target_identifier_when_accessing_write_api_then_json_404(saved, client, operation):
    client.force_login(saved[0], backend=BACKEND)
    path, payload = endpoint(saved, operation)
    identifier = str(saved[3].pk) if operation in ("preview", "confirm") else str(saved[2].pk)
    path = path.replace(identifier, "not-a-uuid")
    response = client.get(path) if operation == "preview" else post_json(client, path, payload)
    assert_error(response, 404, "not_found")


def test_given_real_csrf_checks_when_writing_then_session_token_is_required_and_sufficient(members):
    client = Client(enforce_csrf_checks=True)
    client.force_login(members[0], backend=BACKEND)
    session = assert_json(client.get("/api/v1/session/"), 200)
    payload = {"name": "CSRF protected draft", "config": default_settings()}
    before = product_counts()
    assert_error(post_json(client, NEW_PREVIEW, payload), 403, "csrf_failed")
    assert product_counts() == before
    draft = assert_json(post_json(client, NEW_PREVIEW, payload, HTTP_X_CSRFTOKEN=session["csrf_token"]), 201)["preview"]
    strategy = assert_json(post_json(client, f"/api/v1/previews/{draft['id']}/confirm/", {},
                                     HTTP_X_CSRFTOKEN=session["csrf_token"]), 200)["strategy"]
    response = post_json(client, f"/api/v1/strategies/{strategy['id']}/run/", {"expected_revision": 1},
                         HTTP_X_CSRFTOKEN=session["csrf_token"])
    assert assert_json(response, 201)["created"] is True


@pytest.mark.parametrize("operation", ["new", "update", "confirm", "run"])
def test_given_missing_csrf_header_when_posting_to_each_write_route_then_json_403_without_product_mutation(saved, operation):
    client = Client(enforce_csrf_checks=True)
    client.force_login(saved[0], backend=BACKEND)
    assert_json(client.get("/api/v1/session/"), 200)
    path, payload = endpoint(saved, operation)
    before = product_counts()
    assert_error(post_json(client, path, payload), 403, "csrf_failed")
    assert product_counts() == before


def test_given_foreign_origin_with_valid_csrf_token_when_writing_then_json_403_and_no_cors(members):
    client = Client(enforce_csrf_checks=True)
    client.force_login(members[0], backend=BACKEND)
    session = assert_json(client.get("/api/v1/session/"), 200)
    response = post_json(client, NEW_PREVIEW, {"name": "Foreign origin", "config": default_settings()},
                         HTTP_X_CSRFTOKEN=session["csrf_token"], HTTP_ORIGIN="https://untrusted.example.invalid")
    assert_error(response, 403, "csrf_failed")
    assert "Access-Control-Allow-Origin" not in response.headers and SettingPreview.objects.count() == 0


def test_given_session_when_reading_app_metadata_then_existing_identity_fields_remain_compatible(members, client, settings):
    client.force_login(members[0], backend=BACKEND)
    body = assert_json(client.get("/api/v1/session/"), 200)
    assert body["user"]["username"] == members[0].username and body["csrf_token"]
    app = body["app"]
    assert app["environment"] == settings.DEPLOYMENT_ENVIRONMENT
    assert app["version"] == version("daily-stock-report") and app["build_ref"] == settings.APP_BUILD_REF
    assert isinstance(app["source_label"], str) and "合成" in app["source_label"]
