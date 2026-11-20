"""All US candidates survive materialization; short quotes are not an IPO date."""

import base64
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime
import hashlib
import json
from urllib.parse import urlencode

import pytest

from daily_stock_report.market_data.us_verification_snapshot import (
    MetadataAbsence, build_us_verification_payload, load_us_verification_snapshot, us_session_close,
)
from daily_stock_report.market_data.us_verification_adapter import CachedSource, build_us_source_plan
from daily_stock_report.market_data.us_metadata_fetch import requests_for
from daily_stock_report.market_data.us_verification_fetch import EXCHANGES, us_sessions
from daily_stock_report.rs import score_security


AS_OF = date(2026, 11, 12)
ROOT = 'https://api.massive.com'
SESSIONS = us_sessions(AS_OF)
RETRIEVED = '2026-11-13T11:00:00+00:00'


def source(payload, url, retrieved=RETRIEVED):
    return CachedSource(payload, {'request_url': url,
        'sha256': hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
        'retrieved_at': retrieved})


@pytest.fixture
def raw():
    identity = {'schema': 'us-raw-verification-v1', 'as_of': AS_OF.isoformat(),
        'sessions': [d.isoformat() for d in SESSIONS], 'exchanges': list(EXCHANGES),
        'adjusted': True, 'include_otc': False}
    types = source({'status': 'OK', 'results': [{'code': code, 'description': code,
        'asset_class': 'stocks', 'locale': 'us'} for code in ['CS', 'ADRC', 'ETF']]},
        ROOT + '/v3/reference/tickers/types?asset_class=stocks&locale=us')
    refs = {}
    for exchange, symbols in [('XNAS', [('OLD', 'CS'), ('QQQ', 'ETF'), ('ZERO', 'CS')]),
            ('XNYS', [('RECENT', 'ADRC')]), ('XASE', [('EMPTY', 'CS')])]:
        rows = [{'ticker': symbol, 'name': symbol + ' company', 'primary_exchange': exchange,
            'type': kind, 'active': True, 'market': 'stocks', 'locale': 'us',
            'share_class_figi': 'FIGI-' + symbol} for symbol, kind in symbols]
        url = ROOT + '/v3/reference/tickers?' + urlencode({'market': 'stocks', 'locale': 'us',
            'exchange': exchange, 'active': 'true', 'date': AS_OF.isoformat(), 'limit': 1000,
            'sort': 'ticker', 'order': 'asc'})
        refs[exchange] = [source({'status': 'OK', 'results': rows}, url)]
    days = []
    for i, day in enumerate(SESSIONS):
        prices = {'QQQ': 500 + i, 'OLD': 100 + i, 'ZERO': 50 if day != AS_OF else 0}
        if i >= 214: prices['RECENT'] = 20 + i
        rows = [{'T': symbol, 'c': close, 't': int(datetime.fromisoformat(day.isoformat()
            + 'T12:00:00+00:00').timestamp() * 1000)} for symbol, close in prices.items()]
        days.append(source({'status': 'OK', 'adjusted': True, 'results': rows}, ROOT
            + '/v2/aggs/grouped/locale/us/market/stocks/' + day.isoformat()
            + '?adjusted=true&include_otc=false'))
    return identity, types, refs, days


def build(raw, details=None):
    p = build_us_source_plan(*raw)
    return build_us_verification_payload(p, raw[-1], details or {})


def detail(raw, symbol, **fields):
    request = next(r for r in requests_for(build_us_source_plan(*raw)) if r['symbol'] == symbol)
    payload = {'status': 'OK', 'results': {'ticker': symbol,
        'type': 'ADRC' if symbol == 'RECENT' else 'CS', **fields}}
    return source(payload, request['url'], '2026-11-13T12:00:00+00:00')


def test_all_candidates_and_unknown_empty_stock_survive_and_benchmark_is_not_a_stock(raw):
    result = build(raw); market = result['snapshot'].markets[0]
    assert result['payload']['schema_version'] == '4'
    assert result['payload']['is_demo'] is False
    assert [i.symbol for i in market.universe] == ['EMPTY', 'OLD', 'QQQ', 'RECENT', 'ZERO']
    assert market.instrument('QQQ').kind == 'etf' and market.benchmark == 'QQQ'
    assert market.history('EMPTY') == 0 and market.prices('EMPTY') == {}
    assert market.instrument('EMPTY').listed_on is None
    assert market.instrument('OLD').listed_on is None
    assert market.instrument('OLD').history_start == SESSIONS[0]
    assert market.history('OLD') == 314
    assert result['quality']['full_market_verified'] is False
    assert result['quality']['candidate_count'] == 4
    assert set(result['metadata']['US']) == {'EMPTY', 'OLD', 'RECENT', 'ZERO'}
    assert result['metadata']['US']['OLD']['name'] == 'OLD company'
    assert isinstance(result['metadata']['US']['OLD']['notes'], list)
    assert all(isinstance(note, str) for note in result['metadata']['US']['OLD']['notes'])


def test_unverified_recent_quotes_are_blocked_instead_of_treated_as_an_ipo(raw):
    market = build(raw)['snapshot'].markets[0]
    instrument = market.instrument('RECENT')
    assert instrument.listed_on is None and instrument.history_start == SESSIONS[214]
    score = score_security(market, 'RECENT')
    assert score.history_sessions == 100 and score.score_status == 'source_incomplete'
    assert 'unverified_listing_history' in score.reason_codes


def test_verified_recent_security_uses_normal_partial_rs_and_omits_older_same_symbol(raw):
    details = {'OLD': detail(raw, 'OLD', list_date=SESSIONS[-100].isoformat(),
        share_class_figi='FIGI-OLD')}
    result = build(raw, details); market = result['snapshot'].markets[0]
    assert market.instrument('OLD').listed_on == SESSIONS[-100]
    assert len(market.prices('OLD')) == 100 and min(market.prices('OLD')) == SESSIONS[-100]
    score = score_security(market, 'OLD')
    assert score.score_status == 'computed' and score.periods == (63,)
    quality = result['quality']['rows']['OLD']
    assert quality['pre_listing_bars_omitted'] == 214
    assert '214' in '；'.join(result['metadata']['US']['OLD']['notes'])


def test_pre_calendar_known_listing_is_retained_without_invented_observation_date(raw):
    result = build(raw, {'OLD': detail(raw, 'OLD', list_date='1980-12-12')})
    stock = result['snapshot'].markets[0].instrument('OLD')
    assert stock.listed_on == date(1980, 12, 12) and stock.history_start == SESSIONS[0]


def test_source_backed_market_cap_rolls_to_as_of_while_retaining_shares_date(raw):
    record=detail(raw,'OLD',list_date='1980-12-12',market_cap=123456789)
    prior=CachedSource(record.payload,{**record.provenance,
        'request_url':record.provenance['request_url'].replace('2026-11-12','2026-11-11')})
    plan=build_us_source_plan(*raw)
    result=build_us_verification_payload(plan,raw[-1],{'OLD':prior},metadata_as_of=date(2026,11,11))
    metadata=result['metadata']['US']['OLD']
    # OLD closes: 2026-11-11 is SESSIONS[312] -> 100+312 = 412; 2026-11-12 is SESSIONS[313] -> 413
    assert metadata['market_cap']==pytest.approx(123456789 * 413 / 412)
    assert metadata['market_cap_as_of']=='2026-11-12'
    assert metadata['market_cap_shares_as_of']=='2026-11-11'
    assert metadata['market_cap_basis']=='prior-details-cap-scaled-by-adjusted-close-ratio'
    assert result['quality']['rows']['OLD']['metadata_as_of']=='2026-11-11'
    assert result['snapshot'].markets[0].as_of==AS_OF


def test_future_metadata_evidence_date_is_rejected(raw):
    with pytest.raises(ValueError):
        build_us_verification_payload(build_us_source_plan(*raw),raw[-1],{},metadata_as_of=date(2026,11,13))


def test_identity_conflict_does_not_supply_market_cap(raw):
    result=build(raw,{'OLD':detail(raw,'OLD',market_cap=123456,share_class_figi='OTHER')})
    assert 'market_cap' not in result['metadata']['US']['OLD']


@pytest.mark.parametrize('fields,reason', [
    ({'type': 'ETF'}, 'metadata_type_conflict'),
    ({'share_class_figi': 'DIFFERENT'}, 'metadata_identifier_conflict'),
    ({'active': False}, 'metadata_active_conflict'),
    ({'market': 'crypto'}, 'metadata_market_conflict'),
    ({'locale': 'gb'}, 'metadata_locale_conflict'),
    ({'primary_exchange': 'XNYS'}, 'metadata_venue_conflict'),
])
def test_contradictory_identity_preserves_row_but_does_not_use_untrusted_prices(raw, fields, reason):
    result = build(raw, {'OLD': detail(raw, 'OLD', **fields)})
    market = result['snapshot'].markets[0]
    assert market.instrument('OLD').kind == 'common_stock'
    assert market.history('OLD') == 0 and market.prices('OLD') == {}
    assert reason in result['quality']['rows']['OLD']['reason_codes']
    assert result['quality']['full_market_verified'] is False


def test_nontrading_listing_date_is_not_rounded_to_the_next_session(raw):
    result = build(raw, {'OLD': detail(raw, 'OLD', list_date='2026-11-08')})
    instrument = result['snapshot'].markets[0].instrument('OLD')
    assert instrument.listed_on is None
    assert 'listing_date_not_market_session' in result['quality']['rows']['OLD']['reason_codes']


def test_zero_quotes_are_not_filled_and_all_original_daily_availability_is_preserved(raw):
    result = build(raw); market = result['snapshot'].markets[0]
    assert AS_OF not in market.prices('ZERO') and len(market.prices('ZERO')) == 313
    assert AS_OF.isoformat() in result['quality']['rows']['ZERO']['nonpositive_bar_sessions']
    assert result['payload']['cutoff'] == RETRIEVED
    assert all(b.available_at == datetime.fromisoformat(RETRIEVED)
        for series in market.series for b in series.bars)


def test_cutoff_includes_metadata_and_reference_evidence_and_inputs_unchanged(raw):
    details = {'OLD': detail(raw, 'OLD', list_date='1980-01-01')}; original = deepcopy((raw, details))
    result = build(raw, details)
    assert result['payload']['cutoff'] == '2026-11-13T12:00:00+00:00'
    assert (raw, details) == original
    identity, types, refs, days = raw
    refs['XNAS'][0].provenance['retrieved_at'] = '2026-11-13T13:00:00+00:00'
    assert build(raw, details)['payload']['cutoff'] == '2026-11-13T13:00:00+00:00'


def test_404_stays_unknown_and_its_observation_time_is_not_lost(raw):
    request = next(r for r in requests_for(build_us_source_plan(*raw)) if r['symbol'] == 'RECENT')
    absence = MetadataAbsence({'schema': 'us-metadata-absence-v1', 'request_url': request['url'],
        'http_status': 404, 'metadata_verified': False, 'observed_at': '2026-11-13T14:00:00+00:00'})
    result = build(raw, {'RECENT': absence})
    assert result['payload']['cutoff'] == '2026-11-13T14:00:00+00:00'
    assert result['snapshot'].markets[0].instrument('RECENT').listed_on is None
    assert 'metadata_not_found' in result['quality']['rows']['RECENT']['reason_codes']


@pytest.mark.parametrize('day,expected', [
    ('2025-11-28', '2025-11-28T13:00:00-05:00'), ('2025-12-24', '2025-12-24T13:00:00-05:00'),
    ('2026-11-27', '2026-11-27T13:00:00-05:00'), ('2026-12-24', '2026-12-24T13:00:00-05:00'),
    ('2026-07-01', '2026-07-01T16:00:00-04:00'), ('2026-11-12', '2026-11-12T16:00:00-05:00'),
])
def test_session_close_preserves_dst_and_known_early_closes(day, expected):
    assert us_session_close(date.fromisoformat(day)).isoformat() == expected


def test_bad_plan_hash_or_partial_days_are_rejected(raw):
    p = build_us_source_plan(*raw); p['as_of'] = '2026-11-11'
    with pytest.raises(ValueError): build_us_verification_payload(p, raw[-1], {})
    p = build_us_source_plan(*raw)
    with pytest.raises(ValueError): build_us_verification_payload(p, raw[-1][1:], {})


def test_day_provenance_must_match_the_source_plan(raw):
    p = build_us_source_plan(*raw); days = list(raw[-1])
    provenance = {**days[0].provenance, 'sha256': '0' * 64}
    days[0] = replace(days[0], provenance=provenance)
    with pytest.raises(ValueError): build_us_verification_payload(p, days, {})


def test_metadata_wrong_url_symbol_or_naive_availability_is_rejected(raw):
    cached = detail(raw, 'OLD')
    for changed in [replace(cached, provenance={**cached.provenance, 'request_url': ROOT + '/wrong'}),
        replace(cached, payload={'status': 'OK', 'results': {'ticker': 'OTHER'}}),
        replace(cached, provenance={**cached.provenance, 'retrieved_at': '2026-11-13T12:00:00'})]:
        with pytest.raises(ValueError): build(raw, {'OLD': changed})


def test_quote_retrieved_before_market_close_is_rejected(raw):
    raw[-1][-1].provenance['retrieved_at'] = '2026-11-12T12:00:00+00:00'
    with pytest.raises(ValueError): build(raw)


def save_source(path, record):
    raw = json.dumps(record.payload, sort_keys=True).encode()
    path.write_text(json.dumps({**record.provenance, 'sha256': hashlib.sha256(raw).hexdigest(),
        'raw_base64': base64.b64encode(raw).decode()})); path.chmod(0o600)


def save_root(tmp_path, raw):
    tmp_path.chmod(0o700); identity, types, refs, days = raw
    (tmp_path / 'identity.json').write_text(json.dumps(identity)); (tmp_path / 'identity.json').chmod(0o600)
    save_source(tmp_path / 'ticker-types.json', types)
    for exchange, records in refs.items():
        for i, record in enumerate(records, 1): save_source(tmp_path / f'tickers-{exchange}-{i:04d}.json', record)
    for session, record in zip(SESSIONS, days): save_source(tmp_path / ('day-' + session.isoformat() + '.json'), record)


def test_readonly_loader_verifies_hashed_optional_details_and_leaves_root_untouched(tmp_path, raw):
    save_root(tmp_path, raw); p = build_us_source_plan(*raw)
    request = next(r for r in requests_for(p) if r['symbol'] == 'RECENT')
    record = detail(raw, 'RECENT', list_date=SESSIONS[214].isoformat())
    save_source(tmp_path / request['file'], record)
    before = {f.name: f.read_bytes() for f in tmp_path.iterdir()}
    result = load_us_verification_snapshot(tmp_path)
    assert result['snapshot'].markets[0].instrument('RECENT').listed_on == SESSIONS[214]
    assert {f.name: f.read_bytes() for f in tmp_path.iterdir()} == before
    assert not (tmp_path / '.lock').exists() and not (tmp_path / 'rate.json').exists()


def test_readonly_loader_rejects_present_corrupt_optional_metadata(tmp_path, raw):
    save_root(tmp_path, raw); request = requests_for(build_us_source_plan(*raw))[0]
    path = tmp_path / request['file']; save_source(path, detail(raw, request['symbol']))
    obj = json.loads(path.read_text()); obj['sha256'] = '0' * 64
    path.write_text(json.dumps(obj))
    with pytest.raises(ValueError): load_us_verification_snapshot(tmp_path)


def test_verified_ipo_does_not_flag_pre_listing_sessions_as_missing_prices(raw):
    ipo_day = SESSIONS[214].isoformat()
    clean = build(raw, {'RECENT': detail(raw, 'RECENT', list_date=ipo_day, share_class_figi='FIGI-RECENT')})
    q_recent = clean['quality']['rows']['RECENT']
    assert q_recent['listed_on'] == ipo_day
    assert q_recent['missing_bar_sessions'] == []
    assert 'missing_market_session_prices' not in q_recent['reason_codes']
    assert '缺少報價' not in '；'.join(clean['metadata']['US']['RECENT']['notes'])

    identity, types, refs, days = raw
    gap_day = SESSIONS[250].isoformat()
    modified_days = []
    for day_src in days:
        if gap_day in day_src.provenance['request_url']:
            filtered = [r for r in day_src.payload['results'] if r['T'] != 'RECENT']
            modified_days.append(source({**day_src.payload, 'results': filtered}, day_src.provenance['request_url']))
        else:
            modified_days.append(day_src)
    with_post_gap = build((identity, types, refs, modified_days),
        {'RECENT': detail(raw, 'RECENT', list_date=ipo_day, share_class_figi='FIGI-RECENT')})
    q_gap = with_post_gap['quality']['rows']['RECENT']
    assert q_gap['missing_bar_sessions'] == [gap_day]
    assert 'missing_market_session_prices' in q_gap['reason_codes']
    assert '1 個市場日期缺少報價' in with_post_gap['metadata']['US']['RECENT']['notes']


def test_readonly_loader_applies_per_symbol_metadata_overrides_and_keeps_same_day_conflicts_strict(tmp_path, raw):
    from daily_stock_report.market_data.acquisition_io import save_private_json

    prior_dir = tmp_path / 'prior'
    prior_dir.mkdir(mode=0o700)
    current_dir = tmp_path / 'current'
    current_dir.mkdir(mode=0o700)
    save_root(current_dir, raw)
    plan = build_us_source_plan(*raw)
    reqs = {r['symbol']: r for r in requests_for(plan)}

    prior_date = '2026-11-10'
    save_private_json(current_dir / 'metadata-source.json', {
        'schema': 'us-prior-metadata-source-v1',
        'directory': str(prior_dir.resolve()),
        'as_of': prior_date,
    })

    # Prior detail for OLD has stale venue (XNYS vs XNAS) -> would conflict without override.
    stale_old_url = reqs['OLD']['url'].split('?date=', 1)[0] + '?date=' + prior_date
    stale_old = source(
        {'status': 'OK', 'results': {'ticker': 'OLD', 'type': 'CS', 'primary_exchange': 'XNYS',
                                     'share_class_figi': 'FIGI-OLD', 'list_date': '2020-01-02',
                                     'market_cap': 1_000_000}},
        stale_old_url,
        '2026-11-11T12:00:00+00:00',
    )
    save_source(prior_dir / reqs['OLD']['file'], stale_old)

    # Prior detail for ZERO matches cleanly -> stays on prior_date without override.
    clean_zero_url = reqs['ZERO']['url'].split('?date=', 1)[0] + '?date=' + prior_date
    clean_zero = source(
        {'status': 'OK', 'results': {'ticker': 'ZERO', 'type': 'CS', 'primary_exchange': 'XNAS',
                                     'share_class_figi': 'FIGI-ZERO', 'list_date': '2020-01-02',
                                     'market_cap': 500_000}},
        clean_zero_url,
        '2026-11-11T12:00:00+00:00',
    )
    save_source(prior_dir / reqs['ZERO']['file'], clean_zero)

    # Without override, OLD loses all bars due to metadata_venue_conflict.
    blocked = load_us_verification_snapshot(current_dir)
    assert blocked['snapshot'].markets[0].history('OLD') == 0
    assert 'metadata_venue_conflict' in blocked['quality']['rows']['OLD']['reason_codes']

    # Add per-symbol override for OLD at AS_OF (2026-11-12) inside current_dir.
    fresh_old = detail(
        raw, 'OLD', primary_exchange='XNAS', share_class_figi='FIGI-OLD',
        list_date='2020-01-02', market_cap=2_500_000,
    )
    save_source(current_dir / reqs['OLD']['file'], fresh_old)
    save_private_json(current_dir / 'metadata-overrides.json', {
        'schema': 'us-metadata-overrides-v1',
        'as_of_by_symbol': {'OLD': AS_OF.isoformat()},
    })

    healed = load_us_verification_snapshot(current_dir)
    assert healed['snapshot'].markets[0].history('OLD') == 314
    assert healed['quality']['rows']['OLD']['reason_codes'] == []
    assert healed['metadata']['US']['OLD']['market_cap'] == 2_500_000
    assert healed['metadata']['US']['OLD']['market_cap_as_of'] == AS_OF.isoformat()
    assert healed['metadata']['US']['ZERO']['market_cap_as_of'] == prior_date

    # Same-day genuine conflict in override still zeroes out bars (never relaxed).
    bad_empty = detail(raw, 'EMPTY', primary_exchange='XNYS', share_class_figi='FIGI-EMPTY')
    save_source(current_dir / reqs['EMPTY']['file'], bad_empty)
    save_private_json(current_dir / 'metadata-overrides.json', {
        'schema': 'us-metadata-overrides-v1',
        'as_of_by_symbol': {'OLD': AS_OF.isoformat(), 'EMPTY': AS_OF.isoformat()},
    }, replace=True)
    with_same_day_conflict = load_us_verification_snapshot(current_dir)
    assert 'metadata_venue_conflict' in with_same_day_conflict['quality']['rows']['EMPTY']['reason_codes']

    # Missing override file fails closed.
    (current_dir / reqs['EMPTY']['file']).unlink()
    with pytest.raises(ValueError, match='override'):
        load_us_verification_snapshot(current_dir)

    # Future override date fails closed.
    save_private_json(current_dir / 'metadata-overrides.json', {
        'schema': 'us-metadata-overrides-v1',
        'as_of_by_symbol': {'OLD': '2026-11-13'},
    }, replace=True)
    with pytest.raises(ValueError):
        load_us_verification_snapshot(current_dir)


def test_dual_cik_with_matching_openfigi_is_allowed_while_unverified_or_figi_conflict_blocks():
    from daily_stock_report.market_data.us_verification_snapshot import _identity_reasons

    # Holding-company vs operating-subsidiary CIK (e.g. EP/CMS/PCG) with exact OpenFIGI match -> allowed.
    cand = {
        'provider_type': 'CS',
        'venue': 'XASE',
        'provider_identifiers': {
            'cik': '0000887396',
            'composite_figi': 'BBG000BBS3H7',
            'share_class_figi': 'BBG001S5QVS8',
        },
    }
    det_same_figi = {
        'type': 'CS', 'active': True, 'market': 'stocks', 'locale': 'us', 'primary_exchange': 'XASE',
        'cik': '0001506307', 'composite_figi': 'BBG000BBS3H7', 'share_class_figi': 'BBG001S5QVS8',
    }
    assert _identity_reasons(cand, det_same_figi) == []

    # Same CIK diff but composite_figi conflicts -> still blocked!
    det_figi_conflict = {**det_same_figi, 'composite_figi': 'BBG999DIFFERENT'}
    assert _identity_reasons(cand, det_figi_conflict) == ['metadata_identifier_conflict']

    # CIK diff with NO OpenFIGI present -> still blocked!
    cand_no_figi = {'provider_type': 'CS', 'venue': 'XASE', 'provider_identifiers': {'cik': '0000887396'}}
    det_no_figi = {'type': 'CS', 'active': True, 'market': 'stocks', 'locale': 'us', 'primary_exchange': 'XASE', 'cik': '0001506307'}
    assert _identity_reasons(cand_no_figi, det_no_figi) == ['metadata_identifier_conflict']
