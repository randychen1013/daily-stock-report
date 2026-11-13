"""Unknown listing history must not be mistaken for a verified young stock."""

from copy import deepcopy
from dataclasses import FrozenInstanceError
from datetime import date
from fractions import Fraction
import json

import pytest

from daily_stock_report.models import SnapshotValidationError
from daily_stock_report.rs import score_security
from daily_stock_report.screen import report_to_dict, screen
from daily_stock_report.snapshot import load_snapshot, parse_snapshot
from daily_stock_report.verification import build_verification_export, verification_to_dict


QUALITY_KEYS = {'listed_on', 'history_start', 'history_sessions_is_lower_bound',
                'score_reason_codes', 'score_missing_dates'}


def unresolved_payload(payload_factory, history=200, listed=None):
    payload = payload_factory(histories=(history, 314), markets=('US',))
    payload['schema_version'] = '4'
    market = payload['markets'][0]
    for instrument in market['universe']:
        instrument['history_start'] = None
    instrument = market['universe'][0]
    instrument['listed_on'] = listed
    instrument['history_start'] = market['sessions'][-history]['date'] if history else None
    for series in market['series']:
        for bar in series['bars']:
            bar['close'] = '100'
    return payload


def export(payload):
    return verification_to_dict(build_verification_export(parse_snapshot(payload)))


def assert_rejected(payload, code, path):
    with pytest.raises(SnapshotValidationError) as caught:
        parse_snapshot(payload)
    assert any(issue.code == code and path in issue.path for issue in caught.value.issues)


@pytest.mark.parametrize('history', [0, 1, 49, 50, 149, 150, 199, 200, 252])
def test_unknown_short_history_retains_rows_and_independent_ma_but_blocks_market_pr(payload_factory, history):
    payload = unresolved_payload(payload_factory, history)
    before = deepcopy(payload)
    snapshot = parse_snapshot(payload)
    market = snapshot.markets[0]
    score = score_security(market, 'US_S0')
    assert payload == before
    assert market.instrument('US_S0').listed_on is None
    assert market.history('US_S0') == history
    assert market.history_is_lower_bound('US_S0') is True
    assert score.score_status == 'source_incomplete'
    assert score.reason_codes == ('unverified_listing_history',)
    assert score.periods == score.weights == ()
    assert score.raw is score.sorting_score is None
    result = verification_to_dict(build_verification_export(snapshot))
    table = result['markets'][0]
    assert table['stock_count'] == 2
    assert table['ranking_status'] == 'blocked_incomplete'
    assert table['ranked_count'] == 0
    assert all(row['pr'] is None for row in table['rows'])
    row = table['rows'][0]
    assert [row['sma50'], row['sma150'], row['sma200']] == [
        100.0 if history >= length else None for length in (50, 150, 200)
    ]
    assert row['listed_on'] is None
    assert row['history_start'] == payload['markets'][0]['universe'][0]['history_start']
    assert row['history_sessions_is_lower_bound'] is True
    assert row['score_reason_codes'] == ['unverified_listing_history']
    assert row['score_missing_dates'] == []
    # This means the available observation interval is short, never a verified IPO age.
    assert row['short_history'] is True


@pytest.mark.parametrize('history', [0, 50, 200, 252])
def test_verified_precalendar_listing_with_insufficient_observations_is_not_a_recent_ipo(payload_factory, history):
    payload = unresolved_payload(payload_factory, history, listed='1980-12-12')
    snapshot = parse_snapshot(payload)
    market = snapshot.markets[0]
    score = score_security(market, 'US_S0')
    assert market.instrument('US_S0').listed_on == date(1980, 12, 12)
    assert market.history('US_S0') == history
    assert score.score_status == 'source_incomplete'
    assert score.reason_codes == ('insufficient_observed_history',)
    assert score.periods == score.weights == ()
    row = verification_to_dict(build_verification_export(snapshot))['markets'][0]['rows'][0]
    assert row['listed_on'] == '1980-12-12'
    assert row['history_sessions_is_lower_bound'] is True


@pytest.mark.parametrize('history', [252, 253, 314])
def test_unknown_listing_full_return_window_boundary_is_253_prices(payload_factory, history):
    payload = unresolved_payload(payload_factory, history)
    snapshot = parse_snapshot(payload)
    score = score_security(snapshot.markets[0], 'US_S0')
    if history == 252:
        assert score.score_status == 'source_incomplete'
        assert score.periods == ()
    else:
        assert score.score_status == 'computed'
        assert score.periods == (63, 126, 189, 252)
        assert score.weights == (Fraction(2, 5), Fraction(1, 5), Fraction(1, 5), Fraction(1, 5))
        assert score.raw == 0
        assert export(payload)['markets'][0]['ranking_status'] == 'ranked'


@pytest.mark.parametrize('history,periods', [
    (1, ()), (63, ()), (64, (63,)), (127, (63, 126)),
    (190, (63, 126, 189)), (252, (63, 126, 189)),
])
def test_verified_recent_listing_keeps_existing_partial_rs_computation(payload_factory, history, periods):
    payload = unresolved_payload(payload_factory, history)
    instrument = payload['markets'][0]['universe'][0]
    instrument['listed_on'] = instrument['history_start']
    instrument['history_start'] = None
    snapshot = parse_snapshot(payload)
    market = snapshot.markets[0]
    score = score_security(market, 'US_S0')
    assert market.history_is_lower_bound('US_S0') is False
    assert score.periods == periods
    assert score.score_status == ('computed' if periods else 'insufficient_history')
    row = verification_to_dict(build_verification_export(snapshot))['markets'][0]['rows'][0]
    assert row['listed_on'] == instrument['listed_on']
    assert row['history_sessions_is_lower_bound'] is False


@pytest.mark.parametrize('series_present', [False, True])
def test_no_observed_prices_retains_a_zero_history_unknown_row(payload_factory, series_present):
    payload = unresolved_payload(payload_factory, 0)
    if not series_present:
        del payload['markets'][0]['series'][0]
    result = export(payload)
    row = result['markets'][0]['rows'][0]
    assert row['symbol'] == 'US_S0'
    assert row['history_sessions'] == 0
    assert row['listed_on'] is row['history_start'] is row['close'] is None
    assert row['rs_line_new_high_3m'] is None
    assert row['rs_line_checked_sessions'] == 0
    assert row['sma50_gt150'] is row['sma50_gt200'] is row['sma150_gt200'] is None


def test_unknown_observation_start_cannot_be_null_when_a_quote_is_supplied(payload_factory):
    payload = unresolved_payload(payload_factory, 200)
    payload['markets'][0]['universe'][0]['history_start'] = None
    assert_rejected(payload, 'invalid_reference', 'bars[0].date')


@pytest.mark.parametrize('start', ['2020-01-01', '2030-01-01'])
def test_short_observation_start_still_must_be_in_the_declared_calendar(payload_factory, start):
    payload = unresolved_payload(payload_factory, 200)
    payload['markets'][0]['universe'][0]['history_start'] = start
    assert_rejected(payload, 'invalid_reference', 'history_start')


def test_future_listing_is_not_accepted_as_unknown_history(payload_factory):
    payload = unresolved_payload(payload_factory, 0, listed='2030-01-01')
    assert_rejected(payload, 'invalid_reference', 'listed_on')


@pytest.mark.parametrize('missing', ['internal', 'current', 'series'])
def test_mature_observation_gaps_retain_required_missing_dates_without_pool_shrinking(payload_factory, missing):
    payload = unresolved_payload(payload_factory, 314)
    market = payload['markets'][0]
    if missing == 'series':
        del market['series'][0]
        expected_dates = []
        expected_reason = 'missing_series'
    else:
        bar = market['series'][0]['bars'].pop(-20 if missing == 'internal' else -1)
        expected_dates = [bar['date']]
        expected_reason = 'missing_required_bar'
    result = export(payload)
    assert result['markets'][0]['stock_count'] == 2
    assert result['markets'][0]['ranking_status'] == 'blocked_incomplete'
    row = result['markets'][0]['rows'][0]
    assert row['score_reason_codes'] == [expected_reason]
    assert row['score_missing_dates'] == expected_dates
    assert row['listed_on'] is None


def test_short_observation_gap_affects_ma_without_claiming_partial_return_periods(payload_factory):
    payload = unresolved_payload(payload_factory, 200)
    payload['markets'][0]['series'][0]['bars'].pop(-175)
    row = export(payload)['markets'][0]['rows'][0]
    assert row['sma50'] == row['sma150'] == 100
    assert row['sma200'] is None
    assert row['score_reason_codes'] == ['unverified_listing_history']
    assert row['pr_periods'] == row['pr_weights'] == []


@pytest.mark.parametrize('kind', ['etf', 'index'])
def test_unknown_short_benchmark_never_enters_or_blocks_pr_population(payload_factory, kind):
    payload = unresolved_payload(payload_factory, 314)
    market = payload['markets'][0]
    benchmark = market['universe'][-1]
    benchmark.update(listed_on=None, history_start=market['sessions'][-200]['date'], kind=kind)
    market['series'][-1]['bars'] = market['series'][-1]['bars'][-200:]
    snapshot = parse_snapshot(payload)
    score = score_security(snapshot.markets[0], 'US_INDEX')
    assert score.score_status == 'excluded_asset'
    result = verification_to_dict(build_verification_export(snapshot))
    assert result['markets'][0]['ranking_status'] == 'ranked'
    assert result['markets'][0]['stock_count'] == 2
    assert all(row['rs_line_new_high_3m'] is None for row in result['markets'][0]['rows'])


def test_rs_line_can_have_a_valid_year_high_witness_even_when_ipo_is_unresolved(payload_factory):
    payload = unresolved_payload(payload_factory, 252)
    for i, bar in enumerate(payload['markets'][0]['series'][0]['bars']):
        bar['close'] = str(100 + i)
    row = export(payload)['markets'][0]['rows'][0]
    assert row['pr'] is None
    assert row['score_reason_codes'] == ['unverified_listing_history']
    assert row['rs_line_new_high_3m'] is True
    assert row['rs_line_checked_sessions'] == 1
    assert row['rs_line_window_complete'] is False


def test_schema_four_json_loader_and_quality_serialization_are_repeatable(payload_factory, tmp_path):
    payload = unresolved_payload(payload_factory, 200)
    path = tmp_path / 'unresolved.json'
    path.write_text(json.dumps(payload))
    snapshot = load_snapshot(path)
    assert snapshot == parse_snapshot(payload)
    result = verification_to_dict(build_verification_export(snapshot))
    assert result == json.loads(json.dumps(result))
    assert result['schema_version'] == '4'
    assert result['scope'] == 'declared_snapshot_universe'
    assert 'full_market_verified' not in result


@pytest.mark.parametrize('schema', ['1', '2', '3'])
def test_legacy_verification_serialization_does_not_gain_quality_keys(payload_factory, schema):
    payload = payload_factory(histories=(314, 314), markets=('US',))
    payload['schema_version'] = schema
    if schema != '1':
        for instrument in payload['markets'][0]['universe']:
            instrument['history_start'] = None
    if schema == '2':
        payload['price_basis'] = 'provider-close-unverified-v1'
        for series in payload['markets'][0]['series']:
            series['price_basis'] = payload['price_basis']
    result = export(payload)
    assert result['markets'][0]['ranking_status'] == 'ranked'
    assert all(not QUALITY_KEYS.intersection(row) for row in result['markets'][0]['rows'])


@pytest.mark.parametrize('schema', ['2', '3'])
def test_old_observation_schemas_still_reject_unresolved_short_history(payload_factory, schema):
    payload = unresolved_payload(payload_factory, 200)
    payload['schema_version'] = schema
    if schema == '2':
        payload['price_basis'] = 'provider-close-unverified-v1'
        for series in payload['markets'][0]['series']:
            series['price_basis'] = payload['price_basis']
    assert_rejected(payload, 'unsupported_configuration', 'history_start')


@pytest.mark.parametrize('basis', ['provider-close-unverified-v1', 'total-return-v1'])
def test_unresolved_schema_does_not_relax_price_adjustment_requirements(payload_factory, basis):
    payload = unresolved_payload(payload_factory, 200)
    payload['price_basis'] = basis
    assert_rejected(payload, 'unsupported_version', 'price_basis')


def test_unknown_history_rows_are_not_removed_by_a_hundred_row_result_limit(payload_factory):
    payload = payload_factory(histories=(200,) * 120 + (314,), markets=('US',))
    payload['schema_version'] = '4'
    market = payload['markets'][0]
    for instrument in market['universe']:
        instrument['history_start'] = None
        if instrument['symbol'].startswith('US_S') and instrument['symbol'] != 'US_S120':
            instrument.update(listed_on=None, history_start=market['sessions'][-200]['date'])
    result = export(payload)
    assert result['markets'][0]['stock_count'] == len(result['markets'][0]['rows']) == 121
    assert result['markets'][0]['ranking_status'] == 'blocked_incomplete'
    assert all(row['pr'] is None for row in result['markets'][0]['rows'])


def test_quality_metadata_in_verification_dto_is_immutable(payload_factory):
    row = build_verification_export(parse_snapshot(unresolved_payload(payload_factory))).markets[0].rows[0]
    assert row.listed_on is None
    assert isinstance(row.history_start, date)
    assert row.history_sessions_is_lower_bound is True
    with pytest.raises(FrozenInstanceError):
        row.history_start = None


def test_history_start_remains_a_required_explicit_nullable_field(payload_factory):
    payload = unresolved_payload(payload_factory)
    del payload['markets'][0]['universe'][0]['history_start']
    assert_rejected(payload, 'invalid_value', 'history_start')


def test_screen_keeps_schema_four_quality_and_offline_mode(payload_factory):
    report = report_to_dict(screen(parse_snapshot(unresolved_payload(payload_factory, 0))))
    assert report['mode'] == 'offline_validation'
    assert report['markets'][0]['ranking_status'] == 'blocked_incomplete'
    row = next(row for row in report['markets'][0]['securities'] if row['symbol'] == 'US_S0')
    assert row['listed_on'] is row['history_start'] is None
    assert row['history_sessions_is_lower_bound'] is True
    assert row['reason_codes'] == ['market_incomplete', 'unverified_listing_history']
