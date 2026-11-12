"""Persistent member settings enforce authorization and preview confirmation."""

from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.utils import timezone

from daily_stock_report.strategy_config import SettingsValidationError, default_settings
from daily_stock_report.webapp.models import SettingPreview, Strategy, StrategyRevision
from daily_stock_report.webapp.services import (
    ServiceConflict, confirm_preview, create_preview, get_preview, get_strategy, list_strategies,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def members():
    users = get_user_model()
    return users.objects.create_user(username="owner"), users.objects.create_user(username="friend")


def save(user, *, name="My screening", config=None):
    draft = create_preview(user, name=name, config=default_settings() if config is None else config,
                           evaluator=lambda value: {"status": "complete", "matched_symbols": ["DEMO"]})
    return confirm_preview(user, draft.pk)


def test_preview_is_private_draft_and_confirmation_creates_immutable_history(members):
    owner, friend = members
    config = default_settings()
    draft = create_preview(owner, name="  My screening  ", config=config,
                           evaluator=lambda value: {"status": "complete", "matched_symbols": ["DEMO"]})
    assert Strategy.objects.count() == StrategyRevision.objects.count() == 0
    assert draft.name == "My screening"
    assert draft.expected_revision == 0 and draft.strategy_id is None
    assert draft.owner_id == owner.pk and draft.consumed_at is None
    assert timedelta(minutes=14) < draft.expires_at - draft.created_at <= timedelta(minutes=16)
    assert get_preview(owner, draft.pk).pk == draft.pk
    with pytest.raises(PermissionDenied):
        get_preview(friend, draft.pk)
    strategy = confirm_preview(owner, draft.pk)
    assert strategy.owner_id == owner.pk and strategy.revision == 1
    assert strategy.config == config
    revision = strategy.history.get()
    assert revision.revision == 1 and revision.config == config and revision.preview_id == draft.pk
    draft.refresh_from_db()
    assert draft.confirmed_strategy_id == strategy.pk and draft.consumed_at is not None


def test_authenticated_members_can_read_each_others_confirmed_settings_and_results(members):
    owner, friend = members
    strategy = save(owner)
    assert get_strategy(friend, strategy.pk).pk == strategy.pk
    assert list(list_strategies(friend).values_list("pk", flat=True)) == [strategy.pk]
    assert get_strategy(friend, strategy.pk).history.get().preview.result["matched_symbols"] == ["DEMO"]


@pytest.mark.parametrize("operation", ["list", "get", "preview", "confirm", "get_preview"])
def test_anonymous_cannot_access_service_even_without_http_layer(members, operation):
    owner, _ = members
    strategy = save(owner)
    draft = create_preview(owner, name="draft", config=default_settings())
    actions = {
        "list": lambda: list_strategies(AnonymousUser()),
        "get": lambda: get_strategy(AnonymousUser(), strategy.pk),
        "preview": lambda: create_preview(AnonymousUser(), name="new", config=default_settings()),
        "confirm": lambda: confirm_preview(AnonymousUser(), draft.pk),
        "get_preview": lambda: get_preview(AnonymousUser(), draft.pk),
    }
    with pytest.raises(PermissionDenied):
        actions[operation]()


def test_deactivation_is_checked_against_database_not_stale_user_object(members):
    owner, _ = members
    draft = create_preview(owner, name="new", config=default_settings())
    get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
    assert owner.is_active is True
    with pytest.raises(PermissionDenied):
        confirm_preview(owner, draft.pk)
    with pytest.raises(PermissionDenied):
        list_strategies(owner)
    assert Strategy.objects.count() == 0


@pytest.mark.parametrize("privileged", [False, True])
def test_other_member_cannot_preview_update_or_confirm_even_when_superuser(members, privileged):
    owner, friend = members
    friend.is_staff = friend.is_superuser = privileged
    friend.save()
    strategy = save(owner)
    calls = []
    with pytest.raises(PermissionDenied):
        create_preview(friend, strategy_id=strategy.pk, name="stolen", config=default_settings(),
                       expected_revision=1, evaluator=lambda value: calls.append(value))
    draft = create_preview(owner, strategy_id=strategy.pk, name="owner edit", config=default_settings(), expected_revision=1)
    with pytest.raises(PermissionDenied):
        confirm_preview(friend, draft.pk)
    assert calls == []
    strategy.refresh_from_db()
    assert strategy.name == "My screening" and strategy.revision == 1


def test_updates_use_saved_preview_data_and_preserve_all_prior_revisions(members):
    owner, _ = members
    strategy = save(owner)
    original = deepcopy(strategy.config)
    changed = default_settings(); changed["markets"]["US"]["filters"]["rs_threshold"] = 90
    draft = create_preview(owner, strategy_id=strategy.pk, name="strong", config=changed, expected_revision=1)
    changed["markets"]["US"]["filters"]["rs_threshold"] = 1
    updated = confirm_preview(owner, draft.pk)
    assert updated.pk == strategy.pk and updated.revision == 2 and updated.name == "strong"
    assert updated.config["markets"]["US"]["filters"]["rs_threshold"] == 90
    assert list(updated.history.order_by("revision").values_list("revision", flat=True)) == [1, 2]
    assert updated.history.get(revision=1).config == original


def test_two_tabs_with_same_revision_cannot_overwrite_the_confirmed_winner(members):
    owner, _ = members
    strategy = save(owner)
    first = create_preview(owner, strategy_id=strategy.pk, name="first", config=default_settings(), expected_revision=1)
    second = create_preview(owner, strategy_id=strategy.pk, name="second", config=default_settings(), expected_revision=1)
    confirm_preview(owner, first.pk)
    with pytest.raises(ServiceConflict) as failure:
        confirm_preview(owner, second.pk)
    assert failure.value.code == "stale_revision"
    strategy.refresh_from_db(); second.refresh_from_db()
    assert strategy.name == "first" and strategy.revision == 2
    assert second.consumed_at is None and second.confirmed_strategy_id is None
    assert strategy.history.count() == 2


@pytest.mark.parametrize("revision", [None, 0, True, "1", -1, 2])
def test_invalid_or_stale_expected_revision_is_rejected_before_evaluation(members, revision):
    owner, _ = members
    strategy = save(owner)
    calls = []
    with pytest.raises(ServiceConflict):
        create_preview(owner, strategy_id=strategy.pk, name="edit", config=default_settings(),
                       expected_revision=revision, evaluator=lambda value: calls.append(value))
    assert calls == []


def test_confirmation_is_single_use_and_cannot_duplicate_new_strategy(members):
    owner, _ = members
    draft = create_preview(owner, name="new", config=default_settings())
    strategy = confirm_preview(owner, draft.pk)
    with pytest.raises(ServiceConflict) as failure:
        confirm_preview(owner, draft.pk)
    assert failure.value.code == "replayed_preview"
    assert Strategy.objects.count() == StrategyRevision.objects.count() == 1
    assert Strategy.objects.get().pk == strategy.pk


def test_expired_preview_does_not_write_any_strategy_or_history(members):
    owner, _ = members
    draft = create_preview(owner, name="new", config=default_settings())
    SettingPreview.objects.filter(pk=draft.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    with pytest.raises(ServiceConflict) as failure:
        confirm_preview(owner, draft.pk)
    assert failure.value.code == "expired_preview"
    assert Strategy.objects.count() == StrategyRevision.objects.count() == 0
    draft.refresh_from_db(); assert draft.consumed_at is None


def test_modified_preview_configuration_is_rejected(members):
    owner, _ = members
    draft = create_preview(owner, name="new", config=default_settings())
    config = default_settings(); config["markets"]["TW"]["filters"]["rs_threshold"] = 99
    SettingPreview.objects.filter(pk=draft.pk).update(config=config)
    with pytest.raises(ServiceConflict) as failure:
        confirm_preview(owner, draft.pk)
    assert failure.value.code == "invalid_preview"
    assert Strategy.objects.count() == 0


def test_owner_change_after_preview_cannot_be_used_to_modify_another_members_strategy(members):
    owner, friend = members
    strategy = save(owner)
    draft = create_preview(owner, strategy_id=strategy.pk, name="old owner", config=default_settings(), expected_revision=1)
    Strategy.objects.filter(pk=strategy.pk).update(owner=friend)
    with pytest.raises(PermissionDenied):
        confirm_preview(owner, draft.pk)
    strategy.refresh_from_db(); draft.refresh_from_db()
    assert strategy.revision == 1 and draft.consumed_at is None


@pytest.mark.parametrize("name", ["", "  ", "x" * 81, "bad\x00name", None])
def test_invalid_names_and_configs_do_not_create_drafts(members, name):
    owner, _ = members
    with pytest.raises(SettingsValidationError):
        create_preview(owner, name=name, config=default_settings())
    assert SettingPreview.objects.count() == 0


def test_invalid_config_is_rejected_before_evaluator_or_database_write(members):
    owner, _ = members
    calls = []
    with pytest.raises(SettingsValidationError):
        create_preview(owner, name="bad", config={"token": "must not be stored"},
                       evaluator=lambda value: calls.append(value))
    assert calls == [] and SettingPreview.objects.count() == 0


def test_evaluator_cannot_mutate_saved_config_or_return_non_json_results(members):
    owner, _ = members
    config = default_settings()
    def mutate(value):
        value["markets"]["US"]["filters"]["rs_threshold"] = 1
        return {"status": "complete"}
    draft = create_preview(owner, name="safe", config=config, evaluator=mutate)
    assert draft.config["markets"]["US"]["filters"]["rs_threshold"] == 80
    with pytest.raises(ServiceConflict):
        create_preview(owner, name="bad", config=config, evaluator=lambda value: {"value": float("nan")})
    assert SettingPreview.objects.count() == 1


@pytest.mark.parametrize("lookup", ["not-a-uuid", None, uuid4()])
def test_unknown_or_malformed_identifiers_have_safe_not_found_response(members, lookup):
    owner, _ = members
    with pytest.raises(Http404):
        get_strategy(owner, lookup)
    with pytest.raises(Http404):
        get_preview(owner, lookup)


def test_history_failure_rolls_back_strategy_and_single_use_claim(members, monkeypatch):
    from django.db import IntegrityError
    owner, _ = members
    draft = create_preview(owner, name="rollback", config=default_settings())
    def fail(*args, **kwargs):
        raise IntegrityError("simulated history failure")
    monkeypatch.setattr(StrategyRevision.objects, "create", fail)
    with pytest.raises(ServiceConflict):
        confirm_preview(owner, draft.pk)
    draft.refresh_from_db()
    assert draft.consumed_at is None and draft.confirmed_strategy_id is None
    assert Strategy.objects.count() == StrategyRevision.objects.count() == 0


def test_deactivation_during_evaluation_cannot_create_a_draft(members):
    owner, _ = members
    def deactivate(config):
        get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
        return {"status": "complete"}
    with pytest.raises(PermissionDenied):
        create_preview(owner, name="late", config=default_settings(), evaluator=deactivate)
    assert SettingPreview.objects.count() == 0
