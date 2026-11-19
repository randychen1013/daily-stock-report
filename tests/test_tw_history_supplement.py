"""Pre-admission quotes are queried as evidence without rewriting listing dates."""

from copy import deepcopy
from datetime import date
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from daily_stock_report.market_data.tw_history_supplement import build_supplement_plan
from daily_stock_report.market_data.tw_verification_fetch import collect, requests_for


def checksum(plan):
    body = {key: value for key, value in plan.items() if key != 'plan_sha256'}
    plan['plan_sha256'] = hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()
    return plan


def original_plan():
    return checksum({
        'schema': 'tw-source-candidate-plan-v1', 'as_of': '2026-11-13',
        'calendar': ['2025-07-01', '2025-07-02', '2026-11-12', '2026-11-13'],
        'benchmark': 'IX0001', 'full_market_verified': False,
        'universe': [
            {'symbol': '1101', 'listed_on': '1962-02-09', 'name': 'Old',
             'venue': 'TSE', 'source_master': 'twse', 'in_fugle_default_universe': True},
            {'symbol': '2330', 'listed_on': '2025-07-01', 'name': 'Boundary',
             'venue': 'TSE', 'source_master': 'twse', 'in_fugle_default_universe': True},
            {'symbol': '6488', 'listed_on': '2026-11-12', 'name': 'Transfer',
             'venue': 'OTC', 'source_master': 'tpex', 'in_fugle_default_universe': False},
            {'symbol': '1623', 'listed_on': '2025-08-01', 'name': 'Recent',
             'venue': 'TSE', 'source_master': 'twse', 'in_fugle_default_universe': True},
        ],
    })


def test_supplement_selects_only_post_start_admissions_and_preserves_exact_metadata():
    original = original_plan()
    before = deepcopy(original)
    result = build_supplement_plan(original)
    assert original == before
    assert result['schema'] == 'tw-source-candidate-plan-v2'
    assert result['parent_plan_sha256'] == original['plan_sha256']
    assert result['calendar'] == original['calendar']
    assert result['as_of'] == original['as_of']
    assert result['full_market_verified'] is False
    assert [row['symbol'] for row in result['universe']] == ['1623', '6488']
    for row in result['universe']:
        source = next(item for item in original['universe'] if item['symbol'] == row['symbol'])
        assert {key: value for key, value in row.items() if key != 'history_query_from'} == source
        assert row['history_query_from'] == '2025-07-01'
    assert result['plan_sha256'] == checksum(deepcopy(result))['plan_sha256']


def test_supplement_result_is_independent_and_repeatable():
    original = original_plan()
    result = build_supplement_plan(original)
    assert result == build_supplement_plan(deepcopy(original))
    result['universe'][0]['name'] = 'changed'
    result['calendar'].append('2030-01-01')
    assert original['universe'][-1]['name'] == 'Recent'
    assert original['calendar'][-1] == '2026-11-13'


def test_all_recent_candidates_are_included_without_a_limit():
    original = original_plan()
    template = deepcopy(original['universe'][-1])
    original['universe'] = [dict(template, symbol=str(1000 + i)) for i in range(106)]
    checksum(original)
    result = build_supplement_plan(original)
    assert len(result['universe']) == 106
    assert len(requests_for(result, 'prices')) == 212


def test_no_recent_admissions_returns_none_without_creating_an_empty_collection_plan():
    original = original_plan()
    original['universe'] = original['universe'][:2]
    checksum(original)
    assert build_supplement_plan(original) is None


@pytest.mark.parametrize('change', ['tamper', 'duplicate', 'wrong_schema'])
def test_builder_rejects_invalid_or_already_supplemented_source_plan(change):
    original = original_plan()
    if change == 'tamper':
        original['as_of'] = '2026-11-12'
    elif change == 'duplicate':
        original['universe'].append(deepcopy(original['universe'][0])); checksum(original)
    else:
        original = build_supplement_plan(original)
    with pytest.raises(ValueError):
        build_supplement_plan(original)


def test_supplement_queries_the_full_calendar_in_bounded_unadjusted_chunks():
    result = build_supplement_plan(original_plan())
    requests = requests_for(result, 'prices')
    for symbol in ['1623', '6488']:
        own = [request for request in requests if request['symbol'] == symbol]
        assert len(own) == 2
        assert own[0]['from'] == '2025-07-01'
        assert own[-1]['to'] == '2026-11-13'
        for request in own:
            assert (date.fromisoformat(request['to']) - date.fromisoformat(request['from'])).days < 300
            parts = urlsplit(request['url'])
            assert parts.netloc == 'api.fugle.tw'
            assert parse_qs(parts.query)['adjusted'] == ['false']


@pytest.mark.parametrize('mutation', ['parent_missing', 'parent_bad', 'parent_uppercase',
                                      'start_missing', 'start_late', 'old_admission', 'tampered'])
def test_supplement_collect_requests_require_explicit_valid_lineage_and_query_start(mutation):
    result = build_supplement_plan(original_plan())
    if mutation == 'parent_missing':
        del result['parent_plan_sha256']
    elif mutation == 'parent_bad':
        result['parent_plan_sha256'] = 'not-a-fingerprint'
    elif mutation == 'parent_uppercase':
        result['parent_plan_sha256'] = 'A' * 64
    elif mutation == 'start_missing':
        del result['universe'][0]['history_query_from']
    elif mutation == 'start_late':
        result['universe'][0]['history_query_from'] = '2025-07-02'
    elif mutation == 'old_admission':
        result['universe'][0]['listed_on'] = '2025-07-01'
    else:
        result['universe'][0]['name'] = 'tampered'
    if mutation != 'tampered':
        checksum(result)
    with pytest.raises(ValueError):
        requests_for(result, 'prices')


def test_supplement_cannot_be_used_to_duplicate_anonymous_dividend_downloads():
    result = build_supplement_plan(original_plan())
    with pytest.raises(ValueError):
        requests_for(result, 'dividends')


def test_original_version_one_requests_and_history_bounds_remain_unchanged():
    original = original_plan()
    prices = requests_for(original, 'prices')
    assert next(row for row in prices if row['symbol'] == '6488')['from'] == '2026-11-12'
    assert next(row for row in prices if row['symbol'] == '1623')['from'] == '2025-08-01'
    assert next(row for row in prices if row['symbol'] == '1101')['from'] == '2025-07-01'
    assert len(requests_for(original, 'dividends')) == len(original['universe'])


def test_supplement_collects_pre_admission_evidence_but_never_changes_listing_or_certifies(tmp_path):
    result = build_supplement_plan(original_plan())
    original_listed = [stock['listed_on'] for stock in result['universe']]
    calls = []
    def transport(url, headers):
        calls.append(url)
        symbol = urlsplit(url).path.rsplit('/', 1)[-1]
        start = parse_qs(urlsplit(url).query)['from'][0]
        return json.dumps({'symbol': symbol, 'data': [{'date': start, 'close': 100}]}).encode()
    status = collect(tmp_path / 'supplement', result, 'prices', 'fixture-key',
                     transport=transport, sleep=lambda _: None, clock=lambda: 1000)
    assert status['status'] == 'raw_acquisition_complete'
    assert status['full_market_verified'] is False
    assert len(calls) == 4
    assert [stock['listed_on'] for stock in result['universe']] == original_listed


def test_supplement_cannot_reuse_the_original_job_directory(tmp_path):
    original = original_plan()
    directory = tmp_path / 'original'
    collect(directory, original, 'prices', 'fixture-key', max_new=0,
            transport=lambda *_: pytest.fail('no network'), sleep=lambda _: None, clock=lambda: 1000)
    with pytest.raises(ValueError, match='Different collection identity'):
        collect(directory, build_supplement_plan(original), 'prices', 'fixture-key', max_new=0,
                transport=lambda *_: pytest.fail('no network'), sleep=lambda _: None, clock=lambda: 1000)
