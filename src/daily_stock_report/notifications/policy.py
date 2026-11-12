"""Pure necessary delivery checks and safe retry decisions, never a sender."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from math import ceil
from uuid import UUID

from .report import ReportError, validate_result_provenance


class PolicyError(ValueError):
    pass


@dataclass(frozen=True)
class Readiness:
    data_ready: bool
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class RetryPlan:
    action: str  # accepted, retry, verify, stop; accepted is not delivered.
    reason: str
    retry_at: datetime | None = None


def _aware(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise PolicyError("Provide an aware datetime")
    return value


def assess_delivery(result, *, expected_as_of, now, environment):
    """Inspect a previously integrity-verified result, not permission to send.

    The caller must supply independently established market session targets;
    this function never infers trading days from run_day or the wall clock.
    """
    now = _aware(now)
    if environment not in ('staging', 'production'):
        raise PolicyError("Unsupported delivery environment")
    if (not isinstance(expected_as_of, Mapping) or set(expected_as_of) != {'TW','US'}
            or any(type(day) is not date for day in expected_as_of.values())):
        raise PolicyError("Provide both expected market dates")
    if not isinstance(result, dict) or result.get('status') not in ('complete','incomplete','data_unavailable'):
        raise PolicyError("Provide an integrity-verified result")
    if result['status'] == 'data_unavailable':
        return Readiness(False, ('data_unavailable',))
    try:
        validate_result_provenance(result)
    except ReportError:
        raise PolicyError("Conflicting delivery source") from None
    reasons = []
    if result['status'] != 'complete':
        reasons.append('result_incomplete')
    try:
        cutoff = _aware(datetime.fromisoformat(result['cutoff']))
        if cutoff > now:
            reasons.append('future_cutoff')
        if type(result['is_demo']) is not bool:
            raise PolicyError("Invalid demo flag")
        if environment == 'production':
            if result['is_demo']:
                reasons.append('demo_source')
            if result.get('mode') != 'offline_validation':
                reasons.append('research_source')
            if result.get('price_basis') != 'split-adjusted-price-v1':
                reasons.append('unverified_price_basis')
        markets = result['markets']
        if (not isinstance(markets, list) or len(markets) != 2
                or {market['market'] for market in markets} != {'TW','US'}):
            raise PolicyError("Invalid markets")
        for market in sorted(markets, key=lambda m: m['market']):
            name = market['market']
            as_of = date.fromisoformat(market['as_of'])
            if as_of.isoformat() != market['as_of']:
                raise PolicyError("Noncanonical market date")
            if as_of != expected_as_of[name]:
                reasons.append(name + ':unexpected_as_of')
            if market['status'] not in ('complete','incomplete') or not isinstance(market['unresolved_symbols'], list):
                raise PolicyError("Invalid market result")
            if market['status'] != 'complete':
                reasons.append(name + ':incomplete')
            if market['unresolved_symbols']:
                reasons.append(name + ':unresolved_symbols')
    except (TypeError, ValueError, KeyError, AttributeError):
        raise PolicyError("Invalid delivery result") from None
    return Readiness(not reasons, tuple(reasons))


def _receipt(value):
    if value is not None and (not isinstance(value, str) or not value or len(value) > 200 or
                              not value.isascii() or any(ord(c) < 33 or ord(c) > 126 for c in value)):
        raise PolicyError("Invalid receipt identifier")
    return value


def _delay(value, now, attempt):
    delay = min(2 ** min(attempt, 9), 300)
    if value is None:
        return delay
    if not isinstance(value, str):
        raise PolicyError("Retry-After must be a header string")
    if len(value) > 200:
        return delay
    value = value.strip()
    if value.isascii() and value.isdigit():
        seconds = int(value)
    else:
        try:
            seconds = max(0, ceil((_aware(parsedate_to_datetime(value)) - now).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            return delay
    return max(delay, seconds)


def retry_plan(channel, *, phase, first_attempt_at, now, attempt, http_status=None,
               receipt_id=None, retry_key=None, retry_after=None, error_code=None):
    """Classify an observed attempt without mutating state or making requests.

    `not_sent` must be proven by the transport. An existing LINE key must be
    the one used on the original request. No new key is manufactured here.
    """
    now, first_attempt_at = _aware(now), _aware(first_attempt_at)
    if (channel not in ('gmail','line','notion') or phase not in ('response','not_sent','unknown')
            or type(attempt) is not int or attempt < 1 or first_attempt_at > now):
        raise PolicyError("Invalid transport observation")
    if retry_key is not None and not isinstance(retry_key, UUID):
        raise PolicyError("Provide the original UUID retry key")
    if error_code not in (None, 'public_api_request_blocked', 'rate_limited'):
        raise PolicyError("Unsupported normalized error code")
    _receipt(receipt_id)
    if phase == 'response':
        if type(http_status) is not int or not 100 <= http_status <= 599:
            raise PolicyError("Provide a final HTTP status")
    elif http_status is not None or receipt_id is not None:
        raise PolicyError("A nonresponse cannot carry HTTP status or receipt")
    if phase == 'response' and 200 <= http_status < 300 and receipt_id:
        return RetryPlan('accepted', 'provider_accepted')
    if channel == 'line' and http_status == 409 and receipt_id and retry_key:
        return RetryPlan('accepted', 'provider_accepted')
    if channel == 'line' and http_status == 409:
        return RetryPlan('verify', 'accepted_receipt_missing')
    if channel == 'notion' and http_status == 429 and error_code == 'public_api_request_blocked':
        return RetryPlan('stop', 'provider_blocked')
    rate_limited = http_status == 429 or (channel == 'notion' and http_status == 529)
    ambiguous = phase == 'unknown' or (phase == 'response' and not rate_limited and (
        200 <= http_status < 300 or http_status in (408, 409) or http_status >= 500))
    if ambiguous and channel != 'line':
        return RetryPlan('verify', 'write_outcome_unknown')
    if not (ambiguous or rate_limited or phase == 'not_sent'):
        return RetryPlan('stop', 'request_rejected')
    if channel == 'line' and retry_key is None:
        return RetryPlan('verify', 'original_retry_key_missing')
    if attempt >= 5:
        return RetryPlan('verify' if ambiguous else 'stop', 'attempt_limit')
    delay = _delay(retry_after, now, attempt)
    if delay >= 7 * 86400:
        return RetryPlan('verify' if ambiguous else 'stop', 'retry_delay_exceeds_limit')
    try:
        retry_at = now + timedelta(seconds=delay)
        key_expiry = first_attempt_at + timedelta(hours=24)
    except OverflowError:
        raise PolicyError("Invalid retry time range") from None
    if channel == 'line' and retry_at >= key_expiry:
        return RetryPlan('verify', 'retry_key_window_expired')
    reason = 'same_key_retry' if channel == 'line' else 'request_not_sent' if phase == 'not_sent' else 'retryable_rejection'
    return RetryPlan('retry', reason, retry_at)
