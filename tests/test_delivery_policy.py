"""No delivery can be inferred from readiness or an ambiguous write."""

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from uuid import UUID

import pytest

from daily_stock_report.notifications.policy import PolicyError, assess_delivery, retry_plan
from daily_stock_report.strategy_config import default_settings
from daily_stock_report.webapp.evaluation import evaluate_settings


@pytest.fixture
def source():
    result = evaluate_settings(default_settings())
    expected = {market['market']: date.fromisoformat(market['as_of']) for market in result['markets']}
    now = datetime.fromisoformat(result['cutoff']) + timedelta(hours=1)
    return result, expected, now


def test_staging_readiness_requires_explicit_per_market_dates(source):
    result, expected, now = source
    before = deepcopy(result)
    decision = assess_delivery(result, expected_as_of=expected, now=now, environment='staging')
    assert decision.data_ready is True and decision.reason_codes == () and result == before
    us = next(market for market in result['markets'] if market['market'] == 'US')
    us['as_of'] = (expected['US'] - timedelta(days=1)).isoformat()
    next(m for m in result['base_report']['markets'] if m['market'] == 'US')['as_of'] = us['as_of']
    expected['US'] -= timedelta(days=1)
    assert assess_delivery(result, expected_as_of=expected, now=now, environment='staging').data_ready


@pytest.mark.parametrize('change,reason', [
    ('old', 'TW:unexpected_as_of'), ('future', 'TW:unexpected_as_of'),
    ('cutoff', 'future_cutoff'), ('unknown', 'TW:unresolved_symbols'), ('incomplete','result_incomplete'),
])
def test_not_ready_data_is_blocked(source, change, reason):
    result, expected, now = source
    market = next(m for m in result['markets'] if m['market'] == 'TW')
    if change in ('old', 'future'):
        market['as_of'] = (expected['TW'] + timedelta(days=-1 if change == 'old' else 1)).isoformat()
        next(m for m in result['base_report']['markets'] if m['market'] == 'TW')['as_of'] = market['as_of']
    elif change == 'cutoff':
        result['cutoff'] = result['base_report']['cutoff'] = (now + timedelta(seconds=1)).isoformat()
    elif change == 'unknown': market['unresolved_symbols'] = ['UNKNOWN']
    else: result['status'] = market['status'] = 'incomplete'
    decision = assess_delivery(result, expected_as_of=expected, now=now, environment='staging')
    assert not decision.data_ready and reason in decision.reason_codes


def test_unavailable_has_explicit_reason(source):
    _, expected, now = source
    decision = assess_delivery({'status':'data_unavailable'}, expected_as_of=expected, now=now, environment='production')
    assert decision.reason_codes == ('data_unavailable',) and not decision.data_ready


@pytest.mark.parametrize('field,value,reason', [
    ('is_demo',True,'demo_source'), ('mode','local_research','research_source'),
    ('price_basis','provider-close-unverified-v1','unverified_price_basis'),
])
def test_production_blocks_demo_research_or_unverified_prices(source, field, value, reason):
    result, expected, now = source
    result.update(is_demo=False, mode='offline_validation', price_basis='split-adjusted-price-v1')
    result[field] = value
    result['base_report'].update({key: result[key] for key in ('is_demo','mode','price_basis')})
    decision = assess_delivery(result, expected_as_of=expected, now=now, environment='production')
    assert not decision.data_ready and reason in decision.reason_codes


@pytest.mark.parametrize('change', ['naive', 'missing_market', 'wrong_date', 'bad_env'])
def test_invalid_policy_inputs_are_not_silently_ready(source, change):
    result, expected, now = source; env='staging'
    if change == 'naive': now = now.replace(tzinfo=None)
    elif change == 'missing_market': expected.pop('TW')
    elif change == 'wrong_date': expected['TW'] = '2026-11-12'
    else: env = 'local'
    with pytest.raises(PolicyError):
        assess_delivery(result, expected_as_of=expected, now=now, environment=env)


NOW = datetime(2026,11,12,12,tzinfo=timezone.utc)
KEY = UUID('c3cef213-35ce-42ce-8e06-56472f53ec98')


def plan(channel='gmail', **changes):
    args = dict(phase='response', http_status=200, receipt_id='provider-123',
                first_attempt_at=NOW, now=NOW, attempt=1)
    args.update(changes)
    return retry_plan(channel, **args)


@pytest.mark.parametrize('channel',['gmail','line','notion'])
def test_valid_provider_receipt_means_accepted_not_delivered(channel):
    result=plan(channel)
    assert result.action == 'accepted' and result.reason == 'provider_accepted' and result.retry_at is None


@pytest.mark.parametrize('channel',['gmail','notion'])
@pytest.mark.parametrize('status',[None,200,500,503,504])
def test_ambiguous_writes_need_verification_not_automatic_resend(channel,status):
    decision=plan(channel, phase='unknown' if status is None else 'response', http_status=status, receipt_id=None)
    assert decision.action == 'verify' and decision.retry_at is None


def test_line_can_retry_ambiguous_write_only_with_original_unexpired_key():
    options=dict(phase='unknown', http_status=None, receipt_id=None)
    assert plan('line', **options).action == 'verify'
    retry=plan('line', retry_key=KEY, **options)
    assert retry.action == 'retry' and retry.retry_at == NOW+timedelta(seconds=2)
    expired=plan('line', retry_key=KEY, first_attempt_at=NOW-timedelta(hours=24), **options)
    assert expired.action == 'verify'
    near_expiry=plan('line', retry_key=KEY, first_attempt_at=NOW-timedelta(hours=24)+timedelta(seconds=1), **options)
    assert near_expiry.action == 'verify'


def test_line_409_requires_original_key_and_accepted_receipt():
    assert plan('line', http_status=409, retry_key=KEY).action == 'accepted'
    assert plan('line', http_status=409).action == 'verify'
    assert plan('line', http_status=409, retry_key=KEY, receipt_id=None).action == 'verify'


@pytest.mark.parametrize('header', ['120', format_datetime(NOW+timedelta(seconds=120),usegmt=True)])
def test_retry_after_seconds_and_http_date_are_respected(header):
    decision=plan(http_status=429, receipt_id=None, retry_after=header)
    assert decision.action == 'retry' and decision.retry_at >= NOW+timedelta(seconds=120)


def test_notion_529_and_not_sent_have_bounded_retry_without_receipt():
    assert plan('notion',http_status=529,receipt_id=None).action == 'retry'
    retry=plan('notion',phase='not_sent',http_status=None,receipt_id=None,attempt=3)
    assert retry.action == 'retry' and retry.retry_at == NOW+timedelta(seconds=8)
    assert plan(http_status=429, receipt_id=None, attempt=5).action == 'stop'
    assert plan(http_status=429, receipt_id=None, retry_after=str(8*86400)).action == 'stop'
    assert plan(http_status=429, receipt_id=None, retry_after=str(7*86400)).action == 'stop'
    assert plan('notion', http_status=429, receipt_id=None, error_code='public_api_request_blocked').action == 'stop'


@pytest.mark.parametrize('header',['nonsense', '-4', 'Wed, 01 Jan 2020 00:00:00 GMT'])
def test_invalid_or_expired_retry_after_never_skips_bounded_backoff(header):
    decision=plan(http_status=429,receipt_id=None,retry_after=header)
    assert decision.retry_at == NOW+timedelta(seconds=2)


def test_data_readiness_does_not_invent_source_or_receipt_approval(source):
    result, expected, now = source
    result.update(is_demo=False, mode='offline_validation', price_basis='split-adjusted-price-v1')
    result['base_report'].update(is_demo=False, mode='offline_validation', price_basis='split-adjusted-price-v1')
    assert assess_delivery(result, expected_as_of=expected, now=now, environment='production').data_ready
    assert plan(http_status=200,receipt_id=None).action == 'verify'


def test_conflicting_nested_source_cannot_pass_formal_data_gate(source):
    result, expected, now = source
    result.update(is_demo=False, mode='offline_validation')
    result['base_report'].update(is_demo=True, mode='local_research')
    with pytest.raises(PolicyError):
        assess_delivery(result, expected_as_of=expected, now=now, environment='production')


@pytest.mark.parametrize('status',[400,401,403,404])
def test_clear_rejections_stop_for_correction(status):
    assert plan(http_status=status,receipt_id=None).action == 'stop'


@pytest.mark.parametrize('changes',[
    {'attempt':True}, {'attempt':0}, {'phase':'other'}, {'now':NOW.replace(tzinfo=None)},
    {'first_attempt_at':NOW+timedelta(seconds=1)}, {'http_status':True}, {'receipt_id':'bad\nheader'},
    {'retry_key':'not-a-UUID'}, {'phase':'unknown','http_status':200},
])
def test_invalid_transport_observations_fail_closed(changes):
    with pytest.raises(PolicyError):
        plan(**changes)
