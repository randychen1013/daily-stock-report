"""Version-bound executions; results are append-only through application APIs."""

from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from uuid import UUID

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, OperationalError, transaction
from django.http import Http404
from django.utils import timezone

from daily_stock_report.strategy_config import settings_digest, validate_settings
from .evaluation import evaluate_settings
from .models import ScreeningRun, Strategy
from .services import ServiceConflict, get_strategy, require_member, retryable_database_error


@dataclass(frozen=True)
class RunReceipt:
    run: ScreeningRun
    created: bool


def _target(user, strategy_id, expected_revision, *, lock=False):
    fresh = require_member(user, lock=lock)
    if lock:
        try:
            target = Strategy.objects.select_for_update().get(pk=UUID(str(strategy_id)))
        except (ValueError, TypeError, Strategy.DoesNotExist):
            raise Http404 from None
    else:
        target = get_strategy(fresh, strategy_id)
    if target.owner_id != fresh.pk:
        raise PermissionDenied
    if type(expected_revision) is not int or expected_revision < 1 or target.revision != expected_revision:
        raise ServiceConflict("stale_revision", "The setting changed; reopen its current version.")
    revision = target.history.filter(revision=expected_revision).first()
    if revision is None or settings_digest(target.config) != settings_digest(revision.config):
        raise ServiceConflict("invalid_revision", "The confirmed setting cannot be verified.")
    return target, revision


def _result(value, digest):
    try:
        if not isinstance(value, dict):
            raise ValueError
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(encoded.encode()) > 1024 * 1024:
            raise ValueError
        result = json.loads(encoded)
        if result.get("status") not in ("complete", "incomplete", "data_unavailable") or result.get("settings_digest") != digest:
            raise ValueError
        source = result.get("source_snapshot_id", "")
        if not isinstance(source, str) or len(source) > 512:
            raise ValueError
        if result["status"] != "data_unavailable":
            markets = result.get("markets")
            if (not source or result.get("preview_version") != "1" or not isinstance(markets, list)
                    or len(markets) != 2 or not all(isinstance(market, dict) for market in markets)
                    or {market.get("market") for market in markets} != {"TW", "US"}):
                raise ValueError
        return result, sha256(encoded.encode()).hexdigest(), source
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise ServiceConflict("invalid_result", "The calculated result cannot be preserved safely.") from None


def run_strategy(user, strategy_id, *, expected_revision, evaluator=None, trigger="manual"):
    _, revision = _target(user, strategy_id, expected_revision)
    if trigger not in ("manual", "batch"):
        raise ServiceConflict("invalid_trigger", "Unsupported execution trigger.")
    config = validate_settings(revision.config)
    digest = settings_digest(config)
    result, fingerprint, source = _result((evaluate_settings if evaluator is None else evaluator)(deepcopy(config)), digest)
    build_ref = settings.APP_BUILD_REF
    if not isinstance(build_ref, str) or not 1 <= len(build_ref) <= 64:
        raise ServiceConflict("invalid_build", "The execution build cannot be identified.")
    try:
        with transaction.atomic():
            _, current = _target(user, strategy_id, expected_revision, lock=True)
            if current.pk != revision.pk or settings_digest(current.config) != digest:
                raise ServiceConflict("stale_revision", "The setting changed during calculation.")
            run, created = ScreeningRun.objects.get_or_create(
                revision=current, run_day=timezone.localdate(), result_digest=fingerprint,
                defaults={"config_digest": digest, "source_snapshot_id": source, "status": result["status"],
                          "trigger": trigger, "build_ref": build_ref, "result": result})
            return RunReceipt(run, created)
    except IntegrityError:
        raise ServiceConflict("concurrent_update", "A concurrent result was stored; refresh and retry.") from None
    except OperationalError as error:
        if retryable_database_error(error):
            raise ServiceConflict("concurrent_update", "The database is busy; refresh and retry.") from None
        raise


def get_run(user, run_id):
    require_member(user)
    try:
        return ScreeningRun.objects.select_related("revision__strategy__owner").get(pk=UUID(str(run_id)))
    except (ValueError, TypeError, ScreeningRun.DoesNotExist):
        raise Http404 from None


def list_runs(user, strategy_id):
    strategy = get_strategy(user, strategy_id)
    return ScreeningRun.objects.filter(revision__strategy=strategy).select_related("revision")


def latest_run(user, strategy_id):
    strategy = get_strategy(user, strategy_id)
    return ScreeningRun.objects.filter(revision__strategy=strategy, revision__revision=strategy.revision).first()
