"""Saved settings produce version-bound, immutable and deduplicated runs."""

from copy import deepcopy
from datetime import timedelta
from io import StringIO
import json

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.core.management import call_command, CommandError
from django.http import Http404
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from daily_stock_report.strategy_config import default_settings, settings_digest
from daily_stock_report.webapp.evaluation import evaluate_settings
from daily_stock_report.webapp.models import ScreeningRun
from daily_stock_report.webapp.run_services import get_run, latest_run, list_runs, run_strategy
from daily_stock_report.webapp.services import ServiceConflict, create_preview, confirm_preview

pytestmark = pytest.mark.django_db


@pytest.fixture
def case():
    owner = get_user_model().objects.create_user("run-owner")
    friend = get_user_model().objects.create_user("run-friend")
    draft = create_preview(owner, name="saved rules", config=default_settings())
    return owner, friend, confirm_preview(owner, draft.pk)


def test_run_is_bound_to_confirmed_revision_and_repeat_is_reused(case):
    owner, friend, strategy = case
    original = deepcopy(strategy.config)
    first = run_strategy(owner, strategy.pk, expected_revision=1)
    second = run_strategy(owner, strategy.pk, expected_revision=1)
    assert first.created is True and second.created is False and first.run.pk == second.run.pk
    assert ScreeningRun.objects.count() == 1
    assert first.run.revision.revision == 1 and first.run.result["is_demo"] is True
    assert first.run.config_digest == settings_digest(original)
    strategy.refresh_from_db()
    assert strategy.revision == 1 and strategy.config == original
    assert get_run(friend, first.run.pk).pk == first.run.pk
    assert list(list_runs(friend, strategy.pk)) == [first.run]
    assert latest_run(friend, strategy.pk).pk == first.run.pk


def test_next_execution_day_preserves_source_as_of_instead_of_inventing_new_quotes(case, monkeypatch):
    owner, _, strategy = case
    first = run_strategy(owner, strategy.pk, expected_revision=1).run
    day = first.run_day + timedelta(days=1)
    monkeypatch.setattr("daily_stock_report.webapp.run_services.timezone.localdate", lambda: day)
    second = run_strategy(owner, strategy.pk, expected_revision=1).run
    assert second.pk != first.pk and second.run_day == day
    assert second.result["markets"][0]["as_of"] == first.result["markets"][0]["as_of"]


@pytest.mark.parametrize("privileged", [False, True])
def test_other_member_cannot_trigger_updates_even_as_superuser(case, privileged):
    owner, friend, strategy = case
    friend.is_staff = friend.is_superuser = privileged; friend.save()
    calls = []
    with pytest.raises(PermissionDenied):
        run_strategy(friend, strategy.pk, expected_revision=1, evaluator=lambda config: calls.append(config))
    assert calls == [] and ScreeningRun.objects.count() == 0


def test_anonymous_and_deactivated_accounts_are_rejected(case):
    owner, _, strategy = case
    with pytest.raises(PermissionDenied):
        run_strategy(AnonymousUser(), strategy.pk, expected_revision=1)
    get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
    with pytest.raises(PermissionDenied):
        run_strategy(owner, strategy.pk, expected_revision=1)
    with pytest.raises(PermissionDenied):
        list_runs(owner, strategy.pk)


@pytest.mark.parametrize("revision", [None, 0, True, "1", 2])
def test_stale_or_invalid_expected_version_stops_before_calculation(case, revision):
    owner, _, strategy = case; calls = []
    with pytest.raises(ServiceConflict):
        run_strategy(owner, strategy.pk, expected_revision=revision, evaluator=lambda config: calls.append(config))
    assert calls == [] and ScreeningRun.objects.count() == 0


def test_edit_during_calculation_does_not_attach_old_result_to_new_revision(case):
    owner, _, strategy = case
    def racing(config):
        changed = default_settings(); changed["markets"]["US"]["filters"]["rs_threshold"] = 90
        draft = create_preview(owner, strategy_id=strategy.pk, expected_revision=1, name="updated", config=changed)
        confirm_preview(owner, draft.pk)
        return evaluate_settings(config)
    with pytest.raises(ServiceConflict) as failure:
        run_strategy(owner, strategy.pk, expected_revision=1, evaluator=racing)
    assert failure.value.code == "stale_revision" and ScreeningRun.objects.count() == 0


def test_deactivation_during_calculation_does_not_preserve_a_new_run(case):
    owner, _, strategy = case
    def deactivate(config):
        get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
        return evaluate_settings(config)
    with pytest.raises(PermissionDenied):
        run_strategy(owner, strategy.pk, expected_revision=1, evaluator=deactivate)
    assert ScreeningRun.objects.count() == 0


def test_new_version_never_uses_previous_versions_run_as_current(case):
    owner, friend, strategy = case
    old = run_strategy(owner, strategy.pk, expected_revision=1).run
    draft = create_preview(owner, strategy_id=strategy.pk, expected_revision=1, name="version two", config=default_settings())
    confirm_preview(owner, draft.pk)
    assert latest_run(friend, strategy.pk) is None
    current = run_strategy(owner, strategy.pk, expected_revision=2).run
    assert current.revision.revision == 2 and old.revision.revision == 1
    assert get_run(friend, old.pk).result == old.result


def test_unavailable_data_is_retained_with_no_fabricated_empty_result(case):
    owner, _, strategy = case
    result = {"status": "data_unavailable", "settings_digest": settings_digest(strategy.config), "message": "Waiting for data"}
    run = run_strategy(owner, strategy.pk, expected_revision=1, evaluator=lambda config: result).run
    assert run.status == "data_unavailable" and "markets" not in run.result
    result["message"] = "tampered after calculation"
    run.refresh_from_db(); assert run.result["message"] == "Waiting for data"


@pytest.mark.parametrize("change", ["digest", "status", "nan"])
def test_invalid_or_mismatched_results_are_not_saved(case, change):
    owner, _, strategy = case
    def invalid(config):
        result = evaluate_settings(config)
        if change == "digest": result["settings_digest"] = "wrong"
        elif change == "status": result["status"] = "unknown"
        else: result["value"] = float("nan")
        return result
    with pytest.raises(ServiceConflict):
        run_strategy(owner, strategy.pk, expected_revision=1, evaluator=invalid)
    assert ScreeningRun.objects.count() == 0


def test_http_owner_update_and_member_read_history_are_enforced(case, client):
    owner, friend, strategy = case
    client.force_login(owner, backend="django.contrib.auth.backends.ModelBackend")
    path = reverse("strategy-run", args=[strategy.pk])
    assert client.get(path).status_code == 405
    assert client.post(path, {"expected_revision": 1}).status_code == 302
    run = ScreeningRun.objects.get()
    client.force_login(friend, backend="django.contrib.auth.backends.ModelBackend")
    assert client.get(reverse("run-detail", args=[run.pk])).status_code == 200
    assert client.get(reverse("strategy-runs", args=[strategy.pk])).status_code == 200
    assert client.post(path, {"expected_revision": 1, "owner_id": owner.pk}).status_code == 403
    assert ScreeningRun.objects.count() == 1


def test_http_refresh_requires_csrf_and_reports_stale_version(case, settings):
    owner, _, strategy = case
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner, backend="django.contrib.auth.backends.ModelBackend")
    path = reverse("strategy-run", args=[strategy.pk])
    assert client.post(path, {"expected_revision": 1}).status_code == 403
    client.get(reverse("strategy-detail", args=[strategy.pk]))
    token = client.cookies[settings.CSRF_COOKIE_NAME].value
    assert client.post(path, {"expected_revision": 2}, HTTP_X_CSRFTOKEN=token).status_code == 409
    assert client.post(path, {}, HTTP_X_CSRFTOKEN=token).status_code == 400
    assert ScreeningRun.objects.count() == 0
    assert client.post(path, {"expected_revision": 1}, HTTP_X_CSRFTOKEN=token).status_code == 302


def test_old_history_remains_readable_after_revision_and_is_not_shown_as_current(case, client):
    owner, friend, strategy = case
    old = run_strategy(owner, strategy.pk, expected_revision=1).run
    draft = create_preview(owner, strategy_id=strategy.pk, expected_revision=1, name="new version", config=default_settings())
    confirm_preview(owner, draft.pk)
    client.force_login(friend, backend="django.contrib.auth.backends.ModelBackend")
    response = client.get(reverse("strategy-detail", args=[strategy.pk]))
    assert response.context["last_run"] is None
    old_page = client.get(reverse("run-detail", args=[old.pk]))
    assert old_page.context["run"].revision.name == "saved rules"
    assert old_page.context["run"].revision.revision == 1
    client.logout()
    assert client.get(reverse("run-detail", args=[old.pk])).status_code == 302
    with pytest.raises(Http404):
        get_run(friend, "not-a-uuid")


def test_batch_command_is_idempotent_and_does_not_configure_a_scheduler(case):
    _, _, _ = case
    first, second = StringIO(), StringIO()
    call_command("run_saved_strategies", stdout=first)
    call_command("run_saved_strategies", stdout=second)
    assert json.loads(first.getvalue())["created"] == 1
    assert json.loads(second.getvalue())["reused"] == 1
    assert ScreeningRun.objects.count() == 1


def test_batch_unavailable_results_return_failure_without_claiming_delivery(case, settings):
    settings.STOCK_REPORT_SOURCE = "not-ready"
    with pytest.raises(CommandError):
        call_command("run_saved_strategies", stdout=StringIO())
    assert ScreeningRun.objects.get().status == "data_unavailable"
