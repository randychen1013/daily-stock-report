"""Regression for a complete manifest that omits the ETF target universe."""
import json
from datetime import date

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.market_data.extras import fetch_tw_extras


def test_history_evidence_checks_current_targets_not_manifest(tmp_path):
    from daily_stock_report.market_data.extras import tw_extras_history_complete
    source = tmp_path / 'source'
    source.mkdir(mode=0o700)
    save_private_json(source / 'plan.json', {'as_of': '2026-11-13', 'calendar': ['2026-11-12', '2026-11-13']})
    save_private_json(source / 'stock-info.json', {'data': [{'stock_id': '0050', 'stock_name': 'ETF', 'industry_category': 'ETF', 'type': 'twse', 'date': '2026-11-13'}]})
    bad = tmp_path / 'bad'
    bad.mkdir(mode=0o700)
    save_private_json(bad / 'extras-manifest.json', {'status': 'complete', 'target_symbols': 0})
    assert not tw_extras_history_complete(source, bad)
    good = tmp_path / 'good'
    def transport(url, headers):
        return json.dumps({'symbol': '0050', 'data': [{'date': '2026-11-13', 'open': 10, 'high': 11, 'low': 9, 'close': 10, 'volume': 100}]}).encode()
    fetch_tw_extras(good, source, 'test-key', include_taiex=False, transport=transport, sleep=lambda _: None)
    assert tw_extras_history_complete(source, good)
    # A valid absence proof is allowed; simultaneous positive/absence is ambiguous.
    cached=json.loads((good/'prices-0050-00.json').read_text())
    save_private_json(good/'prices-0050-00.absence.json', {'request_url':cached['request_url'],'http_status':404})
    assert not tw_extras_history_complete(source, good)
    (good/'prices-0050-00.absence.json').unlink()
    # A partial source history is not official evidence that an old ETF just listed.
    from daily_stock_report.market_data.extras import load_tw_extras
    items = load_tw_extras(source, good, [date(2026,11,12), date(2026,11,13)], {'0050': {'2026-11-13': (10,11,9,10,100)}})
    assert items[0].listed_on is None


def test_provider_exhaustion_is_safe_and_distinguishable(tmp_path):
    import pytest
    from daily_stock_report.market_data.acquisition_io import RawClient, ProviderRequestError, ProviderHTTPError
    from daily_stock_report.daily_update import _safe_failure_reason
    calls = []
    def broken(url, headers):
        calls.append(1)
        raise TimeoutError('fixture-secret-must-not-escape')
    client = RawClient(tmp_path, 'test-key', broken, lambda _: None, lambda: 1000)
    with pytest.raises(ProviderRequestError) as failure:
        client.get('https://api.massive.com/resource')
    assert len(calls) == 3
    assert 'fixture-secret' not in str(failure.value)
    assert _safe_failure_reason(failure.value) == {'reason_code': 'provider_unavailable'}
    assert _safe_failure_reason(ProviderHTTPError(403)) == {'reason_code': 'provider_rejected'}
    assert _safe_failure_reason(ValueError('Invalid provider response envelope')) == {'reason_code': 'provider_invalid_payload'}
    assert _safe_failure_reason(ValueError('internal secret detail')) == {'reason_code': 'unexpected_failure'}


def test_sync_cloud_daily_config_heals_incomplete_extras_and_skips_incomplete_us(tmp_path):
    from pathlib import Path
    from daily_stock_report.cloud_runtime import ensure_cloud_layout, sync_cloud_daily_config, write_cloud_daily_config

    layout = ensure_cloud_layout(tmp_path / 'volume')
    lroot = Path(layout['local_root'])
    prices = lroot / 'tw-prices-20261113-v1'
    prices.mkdir(mode=0o700)
    base_src = lroot / 'tw-verification-source-20261113-v1'
    base_src.mkdir(mode=0o700)
    save_private_json(base_src / 'plan.json', {'as_of': '2026-11-13', 'calendar': ['2026-11-13']})
    save_private_json(base_src / 'stock-info.json', {'data': [{'stock_id': '0050', 'stock_name': 'ETF', 'industry_category': 'ETF', 'type': 'twse', 'date': '2026-11-13'}]})

    fast_src = lroot / 'daily-sources/TW-2026-11-16-fast/source'
    fast_daily = lroot / 'daily-sources/TW-2026-11-16-fast/daily'
    fast_src.mkdir(parents=True, mode=0o700)
    fast_daily.mkdir(parents=True, mode=0o700)
    save_private_json(fast_src / 'base-plan.json', {'as_of': '2026-11-13', 'calendar': ['2026-11-13']})
    save_private_json(fast_src / 'plan.json', {'as_of': '2026-11-16', 'calendar': ['2026-11-13', '2026-11-16']})
    save_private_json(fast_src / 'stock-info.json', {'data': [{'stock_id': '0050', 'stock_name': 'ETF', 'industry_category': 'ETF', 'type': 'twse', 'date': '2026-11-13'}]})

    good_extras = lroot / 'tw-extras-20261113-v1'
    fetch_tw_extras(
        good_extras,
        base_src,
        'test-key',
        include_taiex=False,
        transport=lambda *_: json.dumps({'symbol': '0050', 'data': []}).encode(),
        sleep=lambda _: None,
    )
    bad_extras = lroot / 'daily-sources/TW-EXTRAS-2026-11-16'
    bad_extras.mkdir(parents=True, mode=0o700)
    save_private_json(bad_extras / 'extras-manifest.json', {'status': 'complete', 'target_symbols': 0})

    us_good = lroot / 'daily-sources/US-2026-11-16'
    us_good.mkdir(parents=True, mode=0o700)
    save_private_json(us_good / 'manifest.json', {'status': 'raw_acquisition_complete', 'as_of': '2026-11-16'})
    us_bad = lroot / 'daily-sources/US-2026-11-17'
    us_bad.mkdir(parents=True, mode=0o700)
    save_private_json(us_bad / 'manifest.json', {'status': 'incomplete', 'as_of': '2026-11-17'})

    stale_sources = {
        'tw_source_dir': str(fast_src),
        'tw_daily_dir': str(fast_daily),
        'tw_prices_dir': str(prices),
        'tw_extras_dir': str(bad_extras),
        'us_dir': str(us_good),
    }
    cfg_path = write_cloud_daily_config(lroot, layout, existing_sources=stale_sources)
    pointer = Path(layout['state_dir']) / 'current-sources.json'
    save_private_json(pointer, {'schema': 'daily-current-sources-v1', 'sources': stale_sources})

    sync_cloud_daily_config(lroot, layout)
    assert json.loads(cfg_path.read_text())['sources']['tw_extras_dir'] == str(good_extras.resolve())
    assert json.loads(pointer.read_text())['sources']['tw_extras_dir'] == str(good_extras.resolve())

    cfg_path.unlink()
    sync_cloud_daily_config(lroot, layout)
    rebuilt = json.loads(cfg_path.read_text())['sources']
    assert rebuilt['us_dir'] == str(us_good.resolve())
    assert rebuilt['tw_extras_dir'] == str(good_extras.resolve())


def test_publication_preserves_old_history_and_allows_adjustment_changes(tmp_path):
    import sqlite3
    from daily_stock_report.daily_update import publish_website_bundle
    def make(path, identity, bars):
        with sqlite3.connect(path) as con:
            con.execute('CREATE TABLE meta(key TEXT,value TEXT)')
            con.executemany('INSERT INTO meta VALUES (?,?)', [('snapshot_id', identity), ('as_of_TW','2026-11-13'), ('as_of_US','2026-11-13'), ('sessions_TW',json.dumps(['2026-11-12','2026-11-13'])), ('sessions_US',json.dumps(['2026-11-12','2026-11-13']))])
            con.execute('CREATE TABLE stocks(market TEXT,symbol TEXT)')
            con.executemany('INSERT INTO stocks VALUES (?,?)',[('TW','0050'),('US','QQQ')])
            con.execute('CREATE TABLE candles(market TEXT,symbol TEXT,series_json TEXT)')
            con.executemany('INSERT INTO candles VALUES (?,?,?)',[(m,s,json.dumps(bars)) for m,s in [('TW','0050'),('US','QQQ')]])
        return path
    output=tmp_path/'out'
    output.mkdir()
    old=make(tmp_path/'old.db','old',[['2026-11-12',10],['2026-11-13',11]])
    assert publish_website_bundle(old,output,snapshot_id='old')['status']=='published_local'
    short=make(tmp_path/'short.db','short',[['2026-11-13',11]])
    short_result=publish_website_bundle(short,output,snapshot_id='short')
    assert short_result['status']=='held_history_regression'
    assert short_result['regression_summary']['markets']['TW']['truncated_count']==1
    assert short_result['regression_summary']['markets']['US']['truncated_count']==1
    assert short_result['regression_summary']['markets']['TW']['sample_symbols']==['0050']
    revised=make(tmp_path/'revised.db','revised',[['2026-11-12',5],['2026-11-13',5.5]])
    assert publish_website_bundle(revised,output,snapshot_id='revised')['status']=='published_local'


def test_history_guard_distinguishes_bounded_us_delisting_from_truncation_and_tw_drops(tmp_path):
    import sqlite3
    from daily_stock_report.daily_update import publish_website_bundle

    sessions = ['2026-11-12', '2026-11-13']
    full_bars = [['2026-11-12', 10], ['2026-11-13', 11]]

    def make_bundle(path, identity, tw_rows, us_rows, *, include_benchmarks=True):
        with sqlite3.connect(path) as con:
            con.execute('CREATE TABLE meta(key TEXT,value TEXT)')
            con.executemany('INSERT INTO meta VALUES (?,?)', [
                ('snapshot_id', identity), ('as_of_TW', '2026-11-13'), ('as_of_US', '2026-11-13'),
                ('sessions_TW', json.dumps(sessions)), ('sessions_US', json.dumps(sessions)),
            ])
            con.execute('CREATE TABLE stocks(market TEXT,symbol TEXT,kind TEXT)')
            con.execute('CREATE TABLE candles(market TEXT,symbol TEXT,series_json TEXT)')
            for sym, kind, bars in tw_rows:
                con.execute('INSERT INTO stocks VALUES (?,?,?)', ('TW', sym, kind))
                if bars is not None:
                    con.execute('INSERT INTO candles VALUES (?,?,?)', ('TW', sym, json.dumps(bars)))
            for sym, kind, bars in us_rows:
                con.execute('INSERT INTO stocks VALUES (?,?,?)', ('US', sym, kind))
                if bars is not None:
                    con.execute('INSERT INTO candles VALUES (?,?,?)', ('US', sym, json.dumps(bars)))
            if include_benchmarks:
                con.execute('INSERT INTO candles VALUES (?,?,?)', ('TW', 'IX0001', json.dumps(full_bars)))
                con.execute('INSERT INTO candles VALUES (?,?,?)', ('US', 'QQQ', json.dumps(full_bars)))
        return path

    tw_base = [('2330', 'common_stock', full_bars), ('0050', 'etf', full_bars)]
    us_base = [(f'S{i:03d}', 'common_stock', full_bars) for i in range(60)] + [
        (f'E{i:02d}', 'etf', full_bars) for i in range(25)
    ]

    out = tmp_path / 'out'
    out.mkdir(mode=0o700)
    assert publish_website_bundle(make_bundle(tmp_path / 'v1.db', 'v1', tw_base, us_base), out, snapshot_id='v1')['status'] == 'published_local'

    # 1. Active US stock zeroed out (GM/EP/ITGR bug) -> ALWAYS blocked with sample_symbols!
    us_zeroed = [(s, k, [] if s in ('S001', 'S002') else b) for s, k, b in us_base]
    res_zeroed = publish_website_bundle(make_bundle(tmp_path / 'zeroed.db', 'zeroed', tw_base, us_zeroed), out, snapshot_id='zeroed')
    assert res_zeroed['status'] == 'held_history_regression'
    assert res_zeroed['regression_summary']['markets']['US']['truncated_count'] == 2
    assert res_zeroed['regression_summary']['markets']['US']['sample_symbols'] == ['S001', 'S002']

    # 2. TW ETF dropped completely -> ALWAYS blocked (zero tolerance for TW).
    tw_dropped = [row for row in tw_base if row[0] != '0050']
    res_tw = publish_website_bundle(make_bundle(tmp_path / 'tw_drop.db', 'tw_drop', tw_dropped, us_base), out, snapshot_id='tw_drop')
    assert res_tw['status'] == 'held_history_regression'
    assert res_tw['regression_summary']['markets']['TW']['dropped_count'] == 1
    assert res_tw['regression_summary']['markets']['TW']['sample_symbols'] == ['0050']

    # 3. Missing benchmark -> ALWAYS blocked.
    res_bench = publish_website_bundle(make_bundle(tmp_path / 'no_bench.db', 'no_bench', tw_base, us_base, include_benchmarks=False), out, snapshot_id='no_bench')
    assert res_bench['status'] == 'held_history_regression'
    assert 'QQQ' in res_bench['regression_summary']['markets']['US']['missing_benchmarks']

    # 4. Mass US ETF drop (10 of 25 ETFs disappear) -> blocked by per-kind safety cap!
    us_etf_mass_drop = [row for row in us_base if not (row[1] == 'etf' and int(row[0][1:]) < 10)]
    res_mass = publish_website_bundle(make_bundle(tmp_path / 'mass.db', 'mass', tw_base, us_etf_mass_drop), out, snapshot_id='mass')
    assert res_mass['status'] == 'held_history_regression'
    assert res_mass['regression_summary']['markets']['US']['dropped_count'] == 10

    # 5. Clean bounded US delisting (2 of 60 common stocks leave both stocks & candles) -> ALLOWED!
    us_delisted = [row for row in us_base if row[0] not in ('S058', 'S059')]
    res_ok = publish_website_bundle(make_bundle(tmp_path / 'delist.db', 'delist', tw_base, us_delisted), out, snapshot_id='delist')
    assert res_ok['status'] == 'published_local'

    # 6. Full-market TW (>=50 stocks) allows bounded natural delisting while still blocking mass ETF drop!
    tw_full = [(f'T{i:04d}', 'common_stock', full_bars) for i in range(60)] + [
        (f'00{i:02d}', 'etf', full_bars) for i in range(30)
    ]
    out_tw = tmp_path / 'out_tw'
    out_tw.mkdir(mode=0o700)
    assert publish_website_bundle(make_bundle(tmp_path / 'tw_full.db', 'tw1', tw_full, us_base), out_tw, snapshot_id='tw1')['status'] == 'published_local'
    tw_one_delisted = [row for row in tw_full if row[0] != 'T0059']
    assert publish_website_bundle(make_bundle(tmp_path / 'tw_one.db', 'tw2', tw_one_delisted, us_base), out_tw, snapshot_id='tw2')['status'] == 'published_local'
    tw_mass_etf_drop = [row for row in tw_full if not (row[1] == 'etf' and int(row[0]) < 10)]
    res_tw_mass = publish_website_bundle(make_bundle(tmp_path / 'tw_mass.db', 'tw3', tw_mass_etf_drop, us_base), out_tw, snapshot_id='tw3')
    assert res_tw_mass['status'] == 'held_history_regression'
    assert res_tw_mass['regression_summary']['markets']['TW']['dropped_count'] == 10
