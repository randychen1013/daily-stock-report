"""One authorization and transaction boundary for settings operations."""

from copy import deepcopy
from dataclasses import dataclass
import json
import sqlite3
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import F
from django.http import Http404
from django.utils import timezone

from daily_stock_report.models import ValidationIssue
from daily_stock_report.strategy_config import SettingsValidationError, settings_digest, validate_settings
from .models import ScreeningRun, SettingPreview, Strategy, StrategyRevision


class ServiceConflict(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def require_member(user, *, lock=False):
    if not getattr(user, "is_authenticated", False) or getattr(user, "pk", None) is None:
        raise PermissionDenied
    query = get_user_model().objects
    if lock:
        query = query.select_for_update()
    fresh = query.filter(pk=user.pk, is_active=True).first()
    if fresh is None:
        raise PermissionDenied
    return fresh


def _identifier(value):
    try:
        return UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        raise Http404 from None


def _get(model, value):
    try:
        return model.objects.get(pk=_identifier(value))
    except model.DoesNotExist:
        raise Http404 from None


def _own(user, instance):
    if instance.owner_id != user.pk:
        raise PermissionDenied


def get_strategy(user, strategy_id):
    require_member(user)
    return _get(Strategy, strategy_id)


def list_strategies(user):
    require_member(user)
    return Strategy.objects.select_related("owner").all()


@dataclass(frozen=True)
class StrategyState:
    strategy: Strategy
    revision: StrategyRevision | None
    run: ScreeningRun | None
    result: dict | None


def get_strategy_state(user, strategy_id):
    """Capture one setting revision and read only its confirmed result."""
    strategy = get_strategy(user, strategy_id)
    revision = strategy.history.select_related('preview').filter(revision=strategy.revision).first()
    run = revision.runs.first() if revision else None
    result = run.result if run else revision.preview.result if revision else None
    return StrategyState(strategy, revision, run, result)


def get_preview(user, preview_id):
    fresh = require_member(user)
    draft = _get(SettingPreview, preview_id)
    _own(fresh, draft)
    return draft


def _target(user, strategy_id, revision):
    if strategy_id is None:
        if revision is not None and (type(revision) is not int or revision != 0):
            raise ServiceConflict("stale_revision", "Start a new preview for this setting.")
        return None
    target = _get(Strategy, strategy_id)
    _own(user, target)
    if type(revision) is not int or revision < 1 or target.revision != revision:
        raise ServiceConflict("stale_revision", "The setting has changed; create a new preview.")
    return target


def create_preview(user, *, strategy_id=None, name, config, expected_revision=None, evaluator=None):
    fresh = require_member(user)
    target = _target(fresh, strategy_id, expected_revision)
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80 or any(ord(c) < 32 or 127 <= ord(c) <= 159 or 0xD800 <= ord(c) <= 0xDFFF for c in name):
        raise SettingsValidationError((ValidationIssue("invalid_value", "$.name", "Provide a name of 1 to 80 characters."),))
    normalized = validate_settings(config)
    result = {"status": "not_evaluated"} if evaluator is None else evaluator(deepcopy(normalized))
    try:
        if not isinstance(result, dict):
            raise ValueError
        encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
        if len(encoded.encode("utf-8")) > 1024 * 1024:
            raise ValueError
        result = json.loads(encoded)
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise ServiceConflict("invalid_preview", "The result cannot be preserved as a bounded preview.") from None
    # Recheck after evaluation; do not save a stale or newly unauthorized draft.
    with transaction.atomic():
        fresh = require_member(user, lock=True)
        target = _target(fresh, target.pk if target else None, expected_revision)
        return SettingPreview.objects.create(owner=fresh, strategy=target,
            expected_revision=target.revision if target else 0, name=name.strip(), config=normalized,
            config_digest=settings_digest(normalized), result=result)


def retryable_database_error(error):
    cause = error.__cause__
    sqlite_code = getattr(cause, "sqlite_errorcode", None)
    return ((isinstance(sqlite_code, int) and (sqlite_code & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED))
            or getattr(cause, "sqlstate", None) in ("40001", "40P01"))


def confirm_preview(user, preview_id):
    try:
        with transaction.atomic():
            fresh = require_member(user, lock=True)
            draft = _get(SettingPreview, preview_id)
            _own(fresh, draft)
            now = timezone.now()
            if draft.consumed_at is not None:
                raise ServiceConflict("replayed_preview", "This preview has already been used.")
            if draft.expires_at <= now:
                raise ServiceConflict("expired_preview", "This preview has expired; create a new one.")
            try:
                normalized = validate_settings(draft.config)
                valid_digest = settings_digest(normalized) == draft.config_digest
            except SettingsValidationError:
                valid_digest = False
            if not valid_digest:
                raise ServiceConflict("invalid_preview", "The preview content no longer matches its confirmation.")
            target = _target(fresh, draft.strategy_id, draft.expected_revision)
            claimed = SettingPreview.objects.filter(pk=draft.pk, owner=fresh, consumed_at__isnull=True,
                                                      expires_at__gt=now).update(consumed_at=now)
            if claimed != 1:
                raise ServiceConflict("replayed_preview", "This preview is no longer available.")
            if target is None:
                target = Strategy.objects.create(owner=fresh, name=draft.name, config=normalized, revision=1)
            else:
                changed = Strategy.objects.filter(pk=target.pk, owner=fresh, revision=draft.expected_revision).update(
                    name=draft.name, config=normalized, revision=F("revision") + 1, updated_at=now)
                if changed != 1:
                    raise ServiceConflict("stale_revision", "The setting changed; create a new preview.")
                target.refresh_from_db()
            StrategyRevision.objects.create(strategy=target, revision=target.revision,
                name=target.name, config=normalized, preview=draft)
            SettingPreview.objects.filter(pk=draft.pk).update(confirmed_strategy=target)
            return target
    except IntegrityError:
        raise ServiceConflict("concurrent_update", "The confirmation conflicted with another update; refresh the setting.") from None
    except OperationalError as error:
        if retryable_database_error(error):
            raise ServiceConflict("concurrent_update", "The database is busy; reopen the preview and retry.") from None
        raise
