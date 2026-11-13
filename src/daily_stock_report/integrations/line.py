"""Verify original LINE webhook bytes before extracting typed evidence.

No HTTP endpoint, persistence, account activation, or outbound request lives
here. A verified provider event is not a verified application member.
"""

from base64 import b64encode
from dataclasses import dataclass, field, replace
import hmac
import json
import math
import re


_CODE = re.compile(r'[A-Za-z0-9_-]{32}')
_OPAQUE = re.compile(r'[A-Za-z0-9_-]{1,128}')
_DESTINATION = re.compile(r'U[0-9a-f]{32}')
_PREFIX = '綁定選股 '
_COMMAND = re.compile(re.escape(_PREFIX) + r'([A-Za-z0-9_-]{32})')
_MAX_BODY = 262144
_MAX_EVENTS = 100


class LineWebhookError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _identifier(value):
    if not isinstance(value, str) or _OPAQUE.fullmatch(value) is None:
        raise LineWebhookError('invalid_event')
    return value


def binding_message(code):
    if not isinstance(code, str) or _CODE.fullmatch(code) is None:
        raise LineWebhookError('invalid_command')
    return _PREFIX + code


@dataclass(frozen=True)
class LineBindingEvent:
    event_id: str = field(repr=False)
    source_type: str
    target_id: str = field(repr=False)
    actor_id: str = field(repr=False)
    binding_code: str = field(repr=False)
    timestamp_ms: int
    is_redelivery: bool

    def __post_init__(self):
        _identifier(self.event_id); _identifier(self.target_id); _identifier(self.actor_id)
        if (self.source_type not in ('user', 'group') or not isinstance(self.binding_code, str)
                or _CODE.fullmatch(self.binding_code) is None or type(self.timestamp_ms) is not int
                or not 0 <= self.timestamp_ms <= 2**63 - 1 or type(self.is_redelivery) is not bool
                or (self.source_type == 'user' and self.target_id != self.actor_id)):
            raise LineWebhookError('invalid_event')


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise LineWebhookError('invalid_payload')
        result[key] = value
    return result


def _constant(value):
    raise LineWebhookError('invalid_payload')


def _payload(body):
    try:
        payload = json.loads(body.decode('utf-8'), object_pairs_hook=_pairs, parse_constant=_constant)
        pending = [payload]
        while pending:
            value = pending.pop()
            if isinstance(value, str):
                value.encode('utf-8')
            elif isinstance(value, float) and not math.isfinite(value):
                raise ValueError
            elif isinstance(value, dict):
                pending.extend(value.keys()); pending.extend(value.values())
            elif isinstance(value, list):
                pending.extend(value)
        if not isinstance(payload, dict) or not isinstance(payload.get('destination'), str) or not isinstance(payload.get('events'), list):
            raise ValueError
        return payload
    except (ValueError, UnicodeError, RecursionError):
        raise LineWebhookError('invalid_payload') from None


def _binding(event):
    if not isinstance(event, dict):
        raise LineWebhookError('invalid_payload')
    if event.get('mode') == 'standby':
        return None
    if event.get('type') != 'message':
        return None
    message = event.get('message')
    if not isinstance(message, dict):
        raise LineWebhookError('invalid_event')
    if message.get('type') != 'text':
        return None
    text = message.get('text')
    if not isinstance(text, str):
        raise LineWebhookError('invalid_event')
    command = _COMMAND.fullmatch(text.strip())
    if command is None:
        return None
    try:
        source = event['source']
        if not isinstance(source, dict):
            raise LineWebhookError('invalid_event')
        kind = source['type']
        if kind == 'room':
            return None
        if kind not in ('user', 'group') or event.get('mode') != 'active':
            raise LineWebhookError('invalid_event')
        if kind == 'group' and source.get('userId') in (None, ''):
            raise LineWebhookError('missing_actor')
        actor = _identifier(source['userId'])
        target = actor if kind == 'user' else _identifier(source['groupId'])
        return LineBindingEvent(event['webhookEventId'], kind, target, actor, command.group(1),
                                event['timestamp'], event['deliveryContext']['isRedelivery'])
    except (KeyError, TypeError):
        raise LineWebhookError('invalid_event') from None


def validate_line_configuration(*, channel_secret, destination):
    if (not isinstance(channel_secret, str) or not 16 <= len(channel_secret) <= 512
            or any(ord(c) < 33 or ord(c) > 126 for c in channel_secret)
            or not isinstance(destination, str) or _DESTINATION.fullmatch(destination) is None):
        raise LineWebhookError('not_configured')


def _verified_events(body, signature, *, channel_secret, destination):
    validate_line_configuration(channel_secret=channel_secret, destination=destination)
    if type(body) is not bytes:
        raise LineWebhookError('invalid_payload')
    if len(body) > _MAX_BODY:
        raise LineWebhookError('body_too_large')
    if not isinstance(signature, str) or not signature.isascii() or len(signature) != 44:
        raise LineWebhookError('invalid_signature')
    expected = b64encode(hmac.digest(channel_secret.encode('ascii'), body, 'sha256')).decode('ascii')
    if not hmac.compare_digest(signature, expected):
        raise LineWebhookError('invalid_signature')
    # Do not decode, reserialize or inspect JSON before the comparison above.
    payload = _payload(body)
    if payload['destination'] != destination:
        raise LineWebhookError('wrong_destination')
    if len(payload['events']) > _MAX_EVENTS:
        raise LineWebhookError('events_too_large')
    return payload['events']


def _deduplicate(events):
    seen = {}
    for event in events:
        if event is None:
            continue
        previous = seen.get(event.event_id)
        if previous is not None:
            if replace(previous, is_redelivery=False) != replace(event, is_redelivery=False):
                raise LineWebhookError('conflicting_event')
            event = replace(previous, is_redelivery=previous.is_redelivery or event.is_redelivery)
        seen[event.event_id] = event
    return tuple(seen.values())


def verify_binding_events(body, signature, *, channel_secret, destination):
    events = _verified_events(body, signature, channel_secret=channel_secret, destination=destination)
    return _deduplicate(_binding(event) for event in events)


@dataclass(frozen=True)
class LineLifecycleEvent:
    event_id: str = field(repr=False)
    event_type: str
    source_type: str
    target_id: str = field(repr=False)
    timestamp_ms: int
    mode: str
    is_redelivery: bool

    def __post_init__(self):
        _identifier(self.event_id); _identifier(self.target_id)
        if ((self.event_type, self.source_type) not in (('unfollow', 'user'), ('leave', 'group'))
                or type(self.timestamp_ms) is not int or not 0 <= self.timestamp_ms <= 2**63 - 1
                or self.mode not in ('active', 'standby') or type(self.is_redelivery) is not bool):
            raise LineWebhookError('invalid_event')


def _lifecycle(event):
    if not isinstance(event, dict):
        raise LineWebhookError('invalid_payload')
    kind = event.get('type')
    if kind not in ('unfollow', 'leave'):
        return None
    try:
        source = event['source']
        if not isinstance(source, dict):
            raise LineWebhookError('invalid_event')
        if kind == 'leave' and source.get('type') == 'room':
            return None
        target = source['userId'] if kind == 'unfollow' else source['groupId']
        return LineLifecycleEvent(event['webhookEventId'], kind, source['type'], target,
                                  event['timestamp'], event['mode'], event['deliveryContext']['isRedelivery'])
    except (KeyError, TypeError):
        raise LineWebhookError('invalid_event') from None


def verify_lifecycle_events(body, signature, *, channel_secret, destination):
    events = _verified_events(body, signature, channel_secret=channel_secret, destination=destination)
    return _deduplicate(_lifecycle(event) for event in events)


def verify_line_events(body, signature, *, channel_secret, destination):
    events = _verified_events(body, signature, channel_secret=channel_secret, destination=destination)
    return _deduplicate(
        _lifecycle(event) if isinstance(event, dict) and event.get('type') in ('unfollow', 'leave') else _binding(event)
        for event in events
    )
