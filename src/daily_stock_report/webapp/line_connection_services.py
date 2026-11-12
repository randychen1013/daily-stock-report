"""Member-confirmed LINE connection evidence; no notification transport."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import hmac
import json
import re
from uuid import UUID

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, OperationalError, transaction
from django.http import Http404
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from daily_stock_report.integrations.line import LineWebhookError, validate_line_configuration
from .line_models import LineConnection, LineIdentity, LineLinkIntent, LineLinkReceipt, LineReauthGuard
from .services import ServiceConflict, require_member, retryable_database_error


@dataclass(frozen=True)
class LineConnectionState:
    connection_id: UUID
    kind: str
    state: str
    target_suffix: str
    created_at: datetime
    revoked_at: datetime | None


@contextmanager
def _write():
    try:
        # A caller-owned outer transaction could roll back a persisted password
        # failure after we raise. Refuse that nesting instead of losing limits.
        with transaction.atomic(durable=True):
            yield
    except IntegrityError:
        raise ServiceConflict('line_concurrent_update', 'The LINE connection conflicted with another write.') from None
    except OperationalError as error:
        if retryable_database_error(error):
            raise ServiceConflict('line_concurrent_update', 'The database is busy; retry the LINE operation.') from None
        raise


def _owned(model, owner, identifier, *, lock=True):
    try:
        key = UUID(str(identifier))
    except (ValueError, TypeError, AttributeError):
        raise Http404 from None
    try:
        query = model.objects.select_for_update(of=('self',)) if lock else model.objects
        value = query.get(pk=key)
    except model.DoesNotExist:
        raise Http404 from None
    if value.owner_id != owner.pk:
        raise PermissionDenied
    return value


def _state(connection):
    target = connection.target_id
    count = min(6, max(0, len(target) - 1))
    return LineConnectionState(connection.pk, connection.kind,
        'revoked' if connection.revoked_at is not None else 'active',
        '…' + (target[-count:] if count else ''), connection.created_at, connection.revoked_at)


@sensitive_variables('password')
def _reauth(owner, password, now):
    # Caller locks the fresh owner first. Return failure instead of raising:
    # otherwise transaction.atomic would discard the very limit we must persist.
    guard, _ = LineReauthGuard.objects.get_or_create(owner=owner)
    if guard.locked_until is not None and guard.locked_until > now:
        return 'line_reauth_limited'
    if (guard.locked_until is not None
            or guard.window_started_at is None
            or guard.window_started_at <= now - timedelta(minutes=15)):
        guard.failed_attempts, guard.window_started_at, guard.locked_until = 0, now, None
    valid = (type(password) is str and 0 < len(password) <= 1024
             and owner.has_usable_password() and owner.check_password(password))
    if valid:
        guard.failed_attempts, guard.window_started_at, guard.locked_until = 0, None, None
        guard.save()
        return None
    guard.failed_attempts += 1
    if guard.failed_attempts >= 5:
        guard.locked_until = now + timedelta(minutes=15)
    guard.save()
    return 'line_reauth_limited' if guard.locked_until is not None else 'line_password_invalid'


def _configuration():
    try:
        validate_line_configuration(channel_secret=settings.LINE_CHANNEL_SECRET, destination=settings.LINE_BOT_USER_ID)
    except LineWebhookError:
        raise ServiceConflict('line_not_configured', 'The LINE channel is not configured.') from None
    return settings.LINE_BOT_USER_ID


def _proof(intent, now):
    receipt = LineLinkReceipt.objects.filter(intent=intent).first()
    if (receipt is None or receipt.bot_user_id != intent.bot_user_id
            or intent.claimed_at is None or intent.claimed_at > now
            or not intent.claimed_actor_id or not intent.claimed_target_id
            or re.fullmatch(r'[a-f0-9]{64}', intent.code_digest) is None
            or re.fullmatch(r'[a-f0-9]{64}', receipt.fingerprint) is None):
        raise ServiceConflict('line_proof_invalid', 'The saved LINE proof is unavailable.')
    data = {'bot': intent.bot_user_id, 'event_id': receipt.event_id, 'kind': intent.kind,
            'actor': intent.claimed_actor_id, 'target': intent.claimed_target_id,
            'code_digest': intent.code_digest, 'timestamp_ms': receipt.event_timestamp_ms}
    digest = sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if not hmac.compare_digest(digest, receipt.fingerprint):
        raise ServiceConflict('line_proof_invalid', 'The saved LINE proof is unavailable.')
    if intent.kind == 'user':
        if intent.claimed_actor_id != intent.claimed_target_id:
            raise ServiceConflict('line_proof_invalid', 'The saved LINE proof is unavailable.')
        return None
    identity = LineIdentity.objects.select_for_update().filter(pk=intent.identity_id).first()
    if (identity is None or identity.owner_id != intent.owner_id or identity.bot_user_id != intent.bot_user_id
            or identity.verified_at is None or identity.revoked_at is not None
            or identity.line_user_id != intent.claimed_actor_id):
        raise ServiceConflict('line_proof_invalid', 'The saved LINE proof is unavailable.')
    return identity


@sensitive_variables('password')
def confirm_line_link_intent(user, intent_id, *, password):
    failure = None
    with _write():
        owner = require_member(user, lock=True)
        intent = _owned(LineLinkIntent, owner, intent_id)
        bot = _configuration()
        now = timezone.now()
        if intent.bot_user_id != bot:
            raise ServiceConflict('line_proof_invalid', 'The LINE channel changed; create a new request.')
        if intent.state == 'confirmed':
            raise ServiceConflict('line_intent_confirmed', 'This request was already confirmed.')
        if intent.state != 'claimed':
            raise ServiceConflict('line_intent_not_claimed', 'Wait for a valid LINE response first.')
        if intent.expires_at <= now:
            raise ServiceConflict('line_intent_expired', 'The LINE request expired; create a new one.')
        identity = _proof(intent, now)
        if (LineConnection.objects.filter(owner=owner, kind=intent.kind, revoked_at__isnull=True).exists()
                or (intent.kind == 'user' and LineIdentity.objects.filter(owner=owner,
                    verified_at__isnull=False, revoked_at__isnull=True).exists())):
            raise ServiceConflict('line_already_connected', 'Revoke the existing connection before linking another.')
        if intent.kind == 'user' and LineIdentity.objects.filter(bot_user_id=bot,
                line_user_id=intent.claimed_actor_id, verified_at__isnull=False, revoked_at__isnull=True).exists():
            raise ServiceConflict('line_identity_unavailable', 'This LINE identity is unavailable.')
        failure = _reauth(owner, password, now)
        if failure is None:
            now = timezone.now()
            if intent.expires_at <= now:
                raise ServiceConflict('line_intent_expired', 'The LINE request expired; create a new one.')
            if identity is None:
                identity = LineIdentity.objects.create(owner=owner, bot_user_id=bot,
                    line_user_id=intent.claimed_actor_id, verified_at=now)
            if not LineLinkIntent.objects.filter(pk=intent.pk, state='claimed', expires_at__gt=now,
                    owner__is_active=True).update(state='confirmed'):
                raise ServiceConflict('line_concurrent_update', 'The LINE request changed; retry.')
            connection = LineConnection.objects.create(owner=owner, identity=identity, bot_user_id=bot,
                kind=intent.kind, target_id=intent.claimed_target_id, confirmed_intent=intent)
            result = _state(connection)
    if failure is not None:
        raise ServiceConflict(failure, 'LINE confirmation needs a valid password; wait if attempts are limited.')
    return result


def list_line_connections(user):
    owner = require_member(user)
    return tuple(_state(value) for value in LineConnection.objects.filter(owner=owner))


def get_line_connection(user, connection_id):
    owner = require_member(user)
    return _state(_owned(LineConnection, owner, connection_id, lock=False))


@sensitive_variables('password')
def revoke_line_connection(user, connection_id, *, password):
    failure = None
    with _write():
        owner = require_member(user, lock=True)
        connection = _owned(LineConnection, owner, connection_id)
        identity = LineIdentity.objects.select_for_update().get(pk=connection.identity_id)
        if identity.owner_id != owner.pk or identity.bot_user_id != connection.bot_user_id:
            raise ServiceConflict('line_proof_invalid', 'The saved LINE identity is unavailable.')
        now = timezone.now()
        failure = _reauth(owner, password, now)
        if failure is None:
            if connection.revoked_at is None:
                if connection.kind == 'user':
                    LineConnection.objects.filter(owner=owner, identity=identity, revoked_at__isnull=True).update(revoked_at=now)
                    LineIdentity.objects.filter(pk=identity.pk, owner=owner, revoked_at__isnull=True).update(revoked_at=now)
                    intents = LineLinkIntent.objects.filter(owner=owner)
                else:
                    LineConnection.objects.filter(pk=connection.pk, revoked_at__isnull=True).update(revoked_at=now)
                    intents = LineLinkIntent.objects.filter(owner=owner, kind='group')
                intents.filter(state__in=('pending', 'claimed')).update(state='cancelled')
                connection.refresh_from_db()
            result = _state(connection)
    if failure is not None:
        raise ServiceConflict(failure, 'LINE revocation needs a valid password; wait if attempts are limited.')
    return result
