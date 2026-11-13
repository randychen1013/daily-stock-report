"""Private pending link requests; no service here activates an identity."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
import hmac
import json
import re
import secrets
from uuid import UUID

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, OperationalError, transaction
from django.http import Http404
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from daily_stock_report.integrations.line import LineWebhookError, binding_message, validate_line_configuration, verify_binding_events
from .line_models import LineIdentity, LineLinkIntent, LineLinkReceipt
from .services import ServiceConflict, require_member, retryable_database_error


@dataclass(frozen=True)
class LineLinkTicket:
    intent_id: UUID
    code: str = field(repr=False)
    message: str = field(repr=False)
    expires_at: datetime


@dataclass(frozen=True)
class LineIntentState:
    intent_id: UUID
    kind: str
    state: str
    expires_at: datetime
    claimed_at: datetime | None
    target_suffix: str | None


@dataclass(frozen=True)
class LineIntakeSummary:
    claimed: int
    ignored: int
    reused: int


@contextmanager
def _write():
    try:
        with transaction.atomic():
            yield
    except IntegrityError:
        raise ServiceConflict('line_concurrent_update', 'The LINE request conflicted with another write.') from None
    except OperationalError as error:
        if retryable_database_error(error):
            raise ServiceConflict('line_concurrent_update', 'The database is busy; retry the LINE request.') from None
        raise


def _configuration():
    secret, bot = settings.LINE_CHANNEL_SECRET, settings.LINE_BOT_USER_ID
    try:
        validate_line_configuration(channel_secret=secret, destination=bot)
    except LineWebhookError:
        raise ServiceConflict('line_not_configured', 'The LINE channel is not configured.') from None
    return secret, bot


def _digest(code):
    return sha256(code.encode('ascii')).hexdigest()


def _state(intent):
    state = intent.state
    if state in ('pending', 'claimed') and intent.expires_at <= timezone.now():
        state = 'expired'
    target = intent.claimed_target_id
    count = min(6, max(0, len(target) - 1))
    suffix = ('…' + target[-count:] if count else '…') if target else None
    return LineIntentState(intent.pk, intent.kind, state, intent.expires_at, intent.claimed_at, suffix)


def _owned(user, intent_id, *, lock=False):
    fresh = require_member(user, lock=lock)
    try:
        identifier = UUID(str(intent_id))
    except (TypeError, ValueError, AttributeError):
        raise Http404 from None
    query = LineLinkIntent.objects.select_for_update(of=('self',)) if lock else LineLinkIntent.objects
    try:
        intent = query.get(pk=identifier)
    except LineLinkIntent.DoesNotExist:
        raise Http404 from None
    if intent.owner_id != fresh.pk:
        raise PermissionDenied
    return intent


@sensitive_variables()
def create_line_link_intent(user, *, kind):
    with _write():
        owner = require_member(user, lock=True)
        if kind not in ('user', 'group'):
            raise ServiceConflict('invalid_line_kind', 'Choose a personal or group LINE target.')
        _, bot = _configuration()
        identity = None
        if kind == 'group':
            identity = LineIdentity.objects.filter(owner=owner, bot_user_id=bot,
                verified_at__isnull=False, revoked_at__isnull=True).first()
            if identity is None:
                raise ServiceConflict('personal_link_required', 'Verify the personal LINE identity first.')
        now = timezone.now()
        if LineLinkIntent.objects.filter(owner=owner, created_at__gt=now - timedelta(minutes=1)).count() >= 5:
            raise ServiceConflict('line_request_limited', 'Too many LINE link requests; wait before retrying.')
        code = secrets.token_urlsafe(24)
        message = binding_message(code)
        LineLinkIntent.objects.filter(owner=owner, kind=kind, state__in=('pending', 'claimed')).update(state='cancelled')
        intent = LineLinkIntent.objects.create(owner=owner, bot_user_id=bot, kind=kind, identity=identity,
            code_digest=_digest(code), expires_at=now + timedelta(minutes=15))
        return LineLinkTicket(intent.pk, code, message, intent.expires_at)


def get_line_link_intent(user, intent_id):
    return _state(_owned(user, intent_id))


def cancel_line_link_intent(user, intent_id):
    with _write():
        intent = _owned(user, intent_id, lock=True)
        if intent.state == 'confirmed':
            raise ServiceConflict('line_intent_confirmed', 'This request was already confirmed.')
        if intent.state != 'cancelled':
            LineLinkIntent.objects.filter(pk=intent.pk, state__in=('pending', 'claimed')).update(state='cancelled')
            intent.refresh_from_db()
        return _state(intent)


def _fingerprint(event, bot):
    data = {'bot': bot, 'event_id': event.event_id, 'kind': event.source_type,
            'actor': event.actor_id, 'target': event.target_id, 'code_digest': _digest(event.binding_code),
            'timestamp_ms': event.timestamp_ms}
    return sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _group_matches(intent, event, bot):
    identity = intent.identity
    return (identity is not None and identity.owner_id == intent.owner_id and identity.bot_user_id == bot
            and identity.verified_at is not None and identity.revoked_at is None
            and identity.line_user_id == event.actor_id)


@sensitive_variables()
def receive_line_binding_webhook(body, signature):
    secret, bot = _configuration()
    events = verify_binding_events(body, signature, channel_secret=secret, destination=bot)
    if not events:
        return LineIntakeSummary(0, 0, 0)
    claimed = ignored = reused = 0
    with _write():
        codes = {_digest(event.binding_code) for event in events}
        owners = LineLinkIntent.objects.filter(bot_user_id=bot, code_digest__in=codes).values_list('owner_id', flat=True)
        # Keep owner lock ordering consistent across multi-member batches.
        active = set(get_user_model().objects.select_for_update().filter(pk__in=owners, is_active=True)
                     .order_by('pk').values_list('pk', flat=True))
        for event in events:
            fingerprint = _fingerprint(event, bot)
            receipt = LineLinkReceipt.objects.filter(bot_user_id=bot, event_id=event.event_id).first()
            if receipt is not None:
                if re.fullmatch(r'[a-f0-9]{64}', receipt.fingerprint) is None or not hmac.compare_digest(receipt.fingerprint, fingerprint):
                    raise ServiceConflict('line_event_conflict', 'The LINE event conflicts with its saved receipt.')
                reused += 1
                continue
            intent = LineLinkIntent.objects.select_for_update(of=('self',)).select_related('identity').filter(
                bot_user_id=bot, code_digest=_digest(event.binding_code)).first()
            now = timezone.now()  # Recheck after any lock wait, not before it.
            if (intent is None or intent.owner_id not in active or intent.state != 'pending'
                    or intent.expires_at <= now or intent.kind != event.source_type
                    or (intent.kind == 'group' and not _group_matches(intent, event, bot))):
                ignored += 1
                continue
            target = LineLinkIntent.objects.filter(pk=intent.pk, state='pending', expires_at__gt=now, owner__is_active=True)
            if intent.kind == 'group':
                target = target.filter(identity__owner_id=intent.owner_id, identity__bot_user_id=bot,
                    identity__verified_at__isnull=False, identity__revoked_at__isnull=True, identity__line_user_id=event.actor_id)
            if not target.update(state='claimed', claimed_at=now, claimed_actor_id=event.actor_id, claimed_target_id=event.target_id):
                ignored += 1
                continue
            LineLinkReceipt.objects.create(bot_user_id=bot, event_id=event.event_id, fingerprint=fingerprint,
                intent=intent, event_timestamp_ms=event.timestamp_ms)
            claimed += 1
    return LineIntakeSummary(claimed, ignored, reused)
