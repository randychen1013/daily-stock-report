"""Active members read version-bound JSON without changing product state."""

from copy import deepcopy
from datetime import timedelta
import json

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from daily_stock_report.notifications import build_report
from daily_stock_report.strategy_config import default_settings
from daily_stock_report.webapp.models import ScreeningRun, SettingPreview, Strategy
from daily_stock_report.webapp.run_services import run_strategy
from daily_stock_report.webapp.services import confirm_preview, create_preview


pytestmark = pytest.mark.django_db
BACKEND = "django.contrib.auth.backends.ModelBackend"
ENDPOINTS = ("session", "strategies", "strategy", "strategy-runs", "run", "run-report")


@pytest.fixture
def saved():
    owner = get_user_model().objects.create_user(
        "api-owner", email="owner-private@example.invalid", password="owner-private-password")
    friend = get_user_model().objects.create_user(
        "api-friend", email="friend-private@example.invalid", password="friend-private-password")
    draft = create_preview(owner, name="API confirmed settings", config=default_settings())
    strategy = confirm_preview(owner, draft.pk)
    run = run_strategy(owner, strategy.pk, expected_revision=1).run
    return owner, friend, strategy, run


def path_for(endpoint, saved):
    _, _, strategy, run = saved
    if endpoint in ("session", "strategies"):
        return f"/api/v1/{endpoint}/"
    if endpoint == "strategy":
        return f"/api/v1/strategies/{strategy.pk}/"
    if endpoint == "strategy-runs":
        return f"/api/v1/strategies/{strategy.pk}/runs/"
    if endpoint == "run":
        return f"/api/v1/runs/{run.pk}/"
    return f"/api/v1/runs/{run.pk}/report/"


def product_counts():
    return tuple(model.objects.count() for model in (Strategy, SettingPreview, ScreeningRun))


def assert_private_json(response, status=200):
    assert response.status_code == status
    assert response.headers["Content-Type"].split(";")[0] == "application/json"
    assert {"private", "no-store"} <= set(response.headers["Cache-Control"].split(", "))
    body = response.json()
    assert body["api_version"] == "1"
    return body


def assert_error(response, status, code):
    body = assert_private_json(response, status)
    assert body == {"api_version": "1", "error": {"code": code}}


def nested_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from nested_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from nested_keys(item)


def test_given_active_owner_when_reading_session_then_returns_versioned_json(saved, client):
    owner, _, _, _ = saved
    client.force_login(owner, backend=BACKEND)
    response = client.get("/api/v1/session/")
    body = assert_private_json(response)
    assert set(body["user"]) == {"id", "username"}
    assert str(body["user"]["id"]) == str(owner.pk)
    assert body["user"]["username"] == owner.username
    assert isinstance(body["csrf_token"], str) and body["csrf_token"]


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("reader", ["owner", "friend"])
def test_given_active_member_when_reading_each_endpoint_then_saved_content_is_shared_read_only(
        saved, client, monkeypatch, endpoint, reader):
    owner, friend, strategy, run = saved
    user = owner if reader == "owner" else friend
    private = create_preview(owner, name="PRIVATE UNCONFIRMED API DRAFT", config=default_settings())
    before = product_counts()

    def forbidden(*args, **kwargs):
        pytest.fail("A member read must not recalculate or contact an external source")

    monkeypatch.setattr("daily_stock_report.webapp.run_services.evaluate_settings", forbidden)
    monkeypatch.setattr("daily_stock_report.webapp.evaluation.evaluate_settings", forbidden)
    monkeypatch.setattr("urllib.request.urlopen", forbidden)
    client.force_login(user, backend=BACKEND)
    response = client.get(path_for(endpoint, saved))
    body = assert_private_json(response)
    encoded = json.dumps(body, ensure_ascii=False)
    assert not {"email", "password", "sessionid", "session_key", "session_data"} & set(nested_keys(body))
    for secret in (owner.email, friend.email, owner.password, friend.password, private.name, str(private.pk)):
        assert secret not in encoded
    assert client.session.session_key not in encoded

    if endpoint == "session":
        assert body["user"]["username"] == user.username
        assert str(body["user"]["id"]) == str(user.pk)
    elif endpoint in ("strategies", "strategy"):
        item = body["results"][0] if endpoint == "strategies" else body["strategy"]
        assert str(item["id"]) == str(strategy.pk)
        assert item["name"] == strategy.name and item["config"] == strategy.config
        assert item["revision"] == 1 and item["can_edit"] is (reader == "owner")
        assert set(item["owner"]) == {"id", "username"}
        assert str(item["owner"]["id"]) == str(owner.pk)
        assert item["owner"]["username"] == owner.username
        assert item["updated_at"]
        if endpoint == "strategy":
            assert body["result_kind"] == "run" and str(body["run_id"]) == str(run.pk)
            assert body["result"] == run.result
    elif endpoint in ("strategy-runs", "run"):
        item = body["results"][0] if endpoint == "strategy-runs" else body
        expected = {
            "id": str(run.pk), "strategy_id": str(strategy.pk), "status": run.status,
            "execution_day": run.run_day.isoformat(), "settings_revision": 1, "trigger": run.trigger,
            "source_snapshot_id": run.source_snapshot_id, "build_ref": run.build_ref,
            "result_digest": run.result_digest,
        }
        for key, value in expected.items():
            assert item[key] == value
        assert item["created_at"]
        if endpoint == "run":
            assert body["settings"] == {"name": run.revision.name, "revision": 1, "config": run.revision.config}
            assert body["result"] == run.result
    else:
        report = build_report(run_id=run.pk, name=run.revision.name, revision=1,
                              run_day=run.run_day, build_ref=run.build_ref, result=run.result)
        assert str(body["run_id"]) == str(run.pk) and body["report_version"] == "1"
        assert body["subject"] == report.subject and body["text"] == report.text
    assert product_counts() == before


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_given_anonymous_reader_when_accessing_api_then_json_401_replaces_login_redirect(saved, client, endpoint):
    before = product_counts()
    response = client.get(path_for(endpoint, saved))
    assert_error(response, 401, "authentication_required")
    assert "Location" not in response.headers
    assert product_counts() == before


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_given_deactivated_session_when_reading_api_then_saved_data_is_denied(saved, client, endpoint):
    owner, _, _, _ = saved
    client.force_login(owner, backend=BACKEND)
    get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
    before = product_counts()
    response = client.get(path_for(endpoint, saved))
    assert response.status_code in (401, 403)
    code = "authentication_required" if response.status_code == 401 else "permission_denied"
    assert_error(response, response.status_code, code)
    assert product_counts() == before


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("method", ["post", "put", "patch", "delete", "head", "options"])
def test_given_authenticated_member_when_using_non_get_then_method_is_rejected_without_writes(
        saved, client, endpoint, method):
    owner, _, _, _ = saved
    client.force_login(owner, backend=BACKEND)
    before = product_counts()
    response = getattr(client, method)(path_for(endpoint, saved))
    if method == "head":
        # HTTP HEAD omits its body even when the view rejects the method.
        assert response.status_code == 405
        assert response.headers["Content-Type"].split(";")[0] == "application/json"
        assert "no-store" in response.headers["Cache-Control"]
    else:
        assert_error(response, 405, "method_not_allowed")
    assert response.headers["Allow"] == "GET"
    assert product_counts() == before


@pytest.mark.parametrize("privileged", [False, True])
def test_given_another_members_settings_when_reader_is_staff_then_can_edit_remains_owner_only(
        saved, client, privileged):
    owner, friend, _, _ = saved
    friend.is_staff = friend.is_superuser = privileged
    friend.save(update_fields=["is_staff", "is_superuser"])
    for user, expected in ((owner, True), (friend, False)):
        client.force_login(user, backend=BACKEND)
        detail = assert_private_json(client.get(path_for("strategy", saved)))
        listing = assert_private_json(client.get(path_for("strategies", saved)))
        assert detail["strategy"]["can_edit"] is expected
        assert listing["results"][0]["can_edit"] is expected


def test_given_new_confirmation_without_run_when_reading_detail_then_current_preview_is_used(saved, client):
    owner, friend, strategy, old_run = saved
    config = default_settings()
    config["markets"]["US"]["filters"]["rs_threshold"] = 99
    draft = create_preview(owner, strategy_id=strategy.pk, expected_revision=1, name="API second version", config=config)
    confirm_preview(owner, draft.pk)
    client.force_login(friend, backend=BACKEND)
    body = assert_private_json(client.get(path_for("strategy", saved)))
    assert body["strategy"]["revision"] == 2 and body["strategy"]["name"] == "API second version"
    assert body["strategy"]["config"] == config
    assert body["result_kind"] == "confirmed_preview" and body["run_id"] is None
    assert body["result"] == draft.result
    old = assert_private_json(client.get(path_for("run", saved)))
    assert old["settings"] == {"name": old_run.revision.name, "revision": 1, "config": old_run.revision.config}
    assert old["result"] == old_run.result and old["settings_revision"] == 1
    report = assert_private_json(client.get(path_for("run-report", saved)))
    assert "API second version" not in report["text"] and "第1版" in report["text"]
    current = run_strategy(owner, strategy.pk, expected_revision=2).run
    body = assert_private_json(client.get(path_for("strategy", saved)))
    assert body["result_kind"] == "run" and str(body["run_id"]) == str(current.pk)
    assert body["result"] == current.result and body["strategy"]["revision"] == 2


@pytest.mark.parametrize("path", [
    "/api/v1/strategies/not-a-uuid/", "/api/v1/strategies/not-a-uuid/runs/",
    "/api/v1/runs/not-a-uuid/", "/api/v1/runs/not-a-uuid/report/",
    "/api/v1/strategies/00000000-0000-0000-0000-000000000099/",
    "/api/v1/strategies/00000000-0000-0000-0000-000000000099/runs/",
    "/api/v1/runs/00000000-0000-0000-0000-000000000099/",
    "/api/v1/runs/00000000-0000-0000-0000-000000000099/report/",
])
def test_given_invalid_or_unknown_identifier_when_reading_detail_then_returns_json_404(saved, client, path):
    client.force_login(saved[1], backend=BACKEND)
    assert_error(client.get(path), 404, "not_found")


@pytest.mark.parametrize("endpoint", ["strategies", "strategy-runs"])
@pytest.mark.parametrize("page", ["", "0", "-1", "+1", "1.0", " 1", "1 ", "١", "１", "1e2", "abc"])
def test_given_non_ascii_positive_integer_page_when_listing_then_returns_json_400(saved, client, endpoint, page):
    client.force_login(saved[1], backend=BACKEND)
    assert_error(client.get(path_for(endpoint, saved), {"page": page}), 400, "invalid_page")


@pytest.mark.parametrize("endpoint", ["strategies", "strategy-runs"])
def test_given_page_beyond_last_when_listing_then_returns_json_404(saved, client, endpoint):
    client.force_login(saved[1], backend=BACKEND)
    assert_error(client.get(path_for(endpoint, saved), {"page": "2"}), 404, "not_found")


@pytest.mark.parametrize("endpoint", ["strategies", "strategy-runs"])
def test_given_twenty_six_saved_items_when_paging_then_boundary_is_twenty_five_without_loss(
        saved, client, monkeypatch, endpoint):
    owner, friend, strategy, first_run = saved
    stable_result = deepcopy(first_run.result)
    if endpoint == "strategies":
        for number in range(25):
            draft = create_preview(owner, name=f"API paginated {number}", config=default_settings(),
                                   evaluator=lambda config: deepcopy(stable_result))
            confirm_preview(owner, draft.pk)
        expected_ids = {str(identifier) for identifier in Strategy.objects.values_list("pk", flat=True)}
    else:
        for number in range(1, 26):
            day = first_run.run_day + timedelta(days=number)
            monkeypatch.setattr("daily_stock_report.webapp.run_services.timezone.localdate", lambda day=day: day)
            run_strategy(owner, strategy.pk, expected_revision=1, evaluator=lambda config: deepcopy(stable_result))
        expected_ids = {str(identifier) for identifier in ScreeningRun.objects.values_list("pk", flat=True)}
    client.force_login(friend, backend=BACKEND)
    before = product_counts()
    first = assert_private_json(client.get(path_for(endpoint, saved)))
    second = assert_private_json(client.get(path_for(endpoint, saved), {"page": "2"}))
    assert first["page"] == 1 and second["page"] == 2
    for body in (first, second):
        assert body["count"] == 26 and body["page_size"] == 25 and body["total_pages"] == 2
    assert len(first["results"]) == 25 and len(second["results"]) == 1
    assert first["has_next"] is True and first["has_previous"] is False
    assert second["has_next"] is False and second["has_previous"] is True
    first_ids = {str(item["id"]) for item in first["results"]}
    second_ids = {str(item["id"]) for item in second["results"]}
    assert first_ids.isdisjoint(second_ids) and first_ids | second_ids == expected_ids
    assert_error(client.get(path_for(endpoint, saved), {"page": "3"}), 404, "not_found")
    assert product_counts() == before


def test_given_empty_collections_when_reading_first_page_then_empty_page_is_valid(client):
    owner = get_user_model().objects.create_user("api-empty-owner")
    client.force_login(owner, backend=BACKEND)
    empty = assert_private_json(client.get("/api/v1/strategies/"))
    assert empty["page"] == 1 and empty["count"] == 0 and empty["results"] == []
    assert empty["page_size"] == 25 and empty["total_pages"] == 1
    assert empty["has_next"] is False and empty["has_previous"] is False
    draft = create_preview(owner, name="API not executed", config=default_settings())
    strategy = confirm_preview(owner, draft.pk)
    runs = assert_private_json(client.get(f"/api/v1/strategies/{strategy.pk}/runs/"))
    assert runs["page"] == 1 and runs["count"] == 0 and runs["results"] == []
    assert_error(client.get(f"/api/v1/strategies/{strategy.pk}/runs/", {"page": "2"}), 404, "not_found")


def test_given_corrupted_saved_result_digest_when_reading_report_then_json_409_without_recalculation(
        saved, client, monkeypatch):
    _, friend, _, run = saved
    ScreeningRun.objects.filter(pk=run.pk).update(result_digest="0" * 64)
    before = product_counts()

    def forbidden(*args, **kwargs):
        pytest.fail("A damaged saved report must not be repaired by recalculating")

    monkeypatch.setattr("daily_stock_report.webapp.run_services.evaluate_settings", forbidden)
    client.force_login(friend, backend=BACKEND)
    assert_error(client.get(path_for("run-report", saved)), 409, "report_unavailable")
    assert product_counts() == before


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_given_documented_route_name_when_reversed_then_matches_versioned_path(saved, endpoint):
    args = []
    if endpoint in ("strategy", "strategy-runs"):
        args = [saved[2].pk]
    elif endpoint in ("run", "run-report"):
        args = [saved[3].pk]
    assert reverse("api-" + endpoint, args=args) == path_for(endpoint, saved)
