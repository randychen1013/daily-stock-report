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


def test_history_guard_ignores_removed_zero_volume_source_bars_but_protects_traded_close_only_and_benchmarks(tmp_path):
    import sqlite3
    from daily_stock_report.daily_update import publish_website_bundle

    sessions = ['2026-11-24', '2026-11-25', '2026-11-27']
    traded_24 = ['2026-11-24', '100', '101', '99', '100', 500, True, '99', True]
    traded_25 = ['2026-11-25', '101', '102', '100', '101', 600, True, '100', True]
    traded_27 = ['2026-11-27', '102', '103', '101', '102', 700, True, '101', True]
    zero_src_24 = ['2026-11-24', '24.6053', '24.6053', '24.6053', '24.6053', 0, True, '246053/10000', True]
    ivea_25 = ['2026-11-25', '24.33', '24.6478', '24.25', '24.6478', 294, True, '97/4', True]
    ivea_27 = ['2026-11-27', '24.98', '25.0091', '24.9501', '24.9501', 209, True, '249501/10000', True]
    close_only_24 = ['2026-11-24', '50', '50', '50', '50', 0, False, None, False]
    close_only_25 = ['2026-11-25', '51', '51', '51', '51', 0, False, None, False]

    def write_bundle(path, identity, as_of_us, ivea_bars, close_only_bars, qqq_bars):
        with sqlite3.connect(path) as con:
            con.execute('CREATE TABLE meta(key TEXT,value TEXT)')
            con.executemany('INSERT INTO meta VALUES (?,?)', [
                ('snapshot_id', identity),
                ('as_of_TW', '2026-11-27'),
                ('as_of_US', as_of_us),
                ('sessions_TW', json.dumps(['2026-11-24', '2026-11-25', '2026-11-27'])),
                ('sessions_US', json.dumps(sessions if as_of_us == '2026-11-27' else sessions[:2])),
            ])
            con.execute('CREATE TABLE stocks(market TEXT,symbol TEXT,kind TEXT)')
            con.execute('CREATE TABLE candles(market TEXT,symbol TEXT,series_json TEXT)')
            con.execute('INSERT INTO stocks VALUES (?,?,?)', ('TW', '2330', 'common_stock'))
            con.execute('INSERT INTO candles VALUES (?,?,?)', ('TW', '2330', json.dumps([traded_24, traded_25, traded_27])))
            con.execute('INSERT INTO candles VALUES (?,?,?)', ('TW', 'IX0001', json.dumps([traded_24, traded_25, traded_27])))
            for sym, kind, bars in [
                ('IVEA', 'etf', ivea_bars),
                ('CLOSEONLY', 'etf', close_only_bars),
                ('QQQ', 'index', qqq_bars),
            ]:
                con.execute('INSERT INTO stocks VALUES (?,?,?)', ('US', sym, kind))
                con.execute('INSERT INTO candles VALUES (?,?,?)', ('US', sym, json.dumps(bars)))
        return path

    out = tmp_path / 'out'
    out.mkdir(mode=0o700)
    v1 = write_bundle(
        tmp_path / 'v1.db', 'v1', '2026-11-25',
        [zero_src_24, ivea_25],
        [close_only_24, close_only_25],
        [zero_src_24, traded_25],
    )
    assert publish_website_bundle(v1, out, snapshot_id='v1')['status'] == 'published_local'

    # Upstream removes IVEA's v=0 pre-launch bar on 2026-11-24 while keeping real traded 2026-11-25 -> allowed!
    v2_ok = write_bundle(
        tmp_path / 'v2.db', 'v2', '2026-11-27',
        [ivea_25, ivea_27],
        [close_only_24, close_only_25, traded_27],
        [zero_src_24, traded_25, traded_27],
    )
    assert publish_website_bundle(v2_ok, out, snapshot_id='v2')['status'] == 'published_local'
    zeroed = [*ivea_27[:5], 0, *ivea_27[6:]]
    v_zero = write_bundle(
        tmp_path / 'zeroed.db', 'v-zero', '2026-11-27',
        [ivea_25, zeroed],
        [close_only_24, close_only_25, traded_27],
        [zero_src_24, traded_25, traded_27],
    )
    result = publish_website_bundle(v_zero, out, snapshot_id='v-zero')
    assert result['status'] == 'held_history_regression'
    assert result['regression_summary']['markets']['US']['sample_symbols'] == ['IVEA']

    # Dropping IVEA's real traded 2026-11-25 bar (v=294) -> strictly blocked!
    v3_drop_traded = write_bundle(
        tmp_path / 'v3.db', 'v3', '2026-11-27',
        [ivea_27],
        [close_only_24, close_only_25, traded_27],
        [zero_src_24, traded_25, traded_27],
    )
    res_traded = publish_website_bundle(v3_drop_traded, out, snapshot_id='v3')
    assert res_traded['status'] == 'held_history_regression'
    assert res_traded['regression_summary']['markets']['US']['sample_symbols'] == ['IVEA']

    # Dropping close-only bar (source_volume=False) -> strictly blocked!
    v4_drop_closeonly = write_bundle(
        tmp_path / 'v4.db', 'v4', '2026-11-27',
        [ivea_25, ivea_27],
        [close_only_25, traded_27],
        [zero_src_24, traded_25, traded_27],
    )
    res_closeonly = publish_website_bundle(v4_drop_closeonly, out, snapshot_id='v4')
    assert res_closeonly['status'] == 'held_history_regression'
    assert res_closeonly['regression_summary']['markets']['US']['sample_symbols'] == ['CLOSEONLY']

    # Dropping benchmark QQQ bar even if its volume was 0 -> strictly blocked!
    v5_drop_bench = write_bundle(
        tmp_path / 'v5.db', 'v5', '2026-11-27',
        [ivea_25, ivea_27],
        [close_only_24, close_only_25, traded_27],
        [traded_25, traded_27],
    )
    res_bench = publish_website_bundle(v5_drop_bench, out, snapshot_id='v5')
    assert res_bench['status'] == 'held_history_regression'
    assert res_bench['regression_summary']['markets']['US']['sample_symbols'] == ['QQQ']


def test_history_guard_allows_bounded_verified_relisting_but_blocks_post_relist_gaps_and_mass_resets(tmp_path):
    import sqlite3
    from daily_stock_report.daily_update import HISTORY_GUARD_VERSION, publish_website_bundle

    assert HISTORY_GUARD_VERSION == 'history-guard-v4'
    sessions_old = ['2026-11-30', '2026-12-01', '2026-12-02']
    sessions_new = ['2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04']

    def bar(day, vol=1000):
        return [day, '30', '31', '29', '30', vol, True, '30', True]

    full_old = [bar(d) for d in sessions_old]
    full_new = [bar(d) for d in sessions_new]

    def write_bundle(path, identity, sessions, us_rows, *, qqq_listed='1999-03-10', qqq_bars=None):
        with sqlite3.connect(path) as con:
            con.execute('CREATE TABLE meta(key TEXT,value TEXT)')
            con.executemany('INSERT INTO meta VALUES (?,?)', [
                ('snapshot_id', identity),
                ('as_of_TW', sessions[-1]),
                ('as_of_US', sessions[-1]),
                ('sessions_TW', json.dumps(sessions)),
                ('sessions_US', json.dumps(sessions)),
            ])
            con.execute('CREATE TABLE stocks(market TEXT,symbol TEXT,kind TEXT,listed_on TEXT)')
            con.execute('CREATE TABLE candles(market TEXT,symbol TEXT,series_json TEXT)')
            con.execute('INSERT INTO stocks VALUES (?,?,?,?)', ('TW', '2330', 'common_stock', '1994-09-05'))
            con.execute('INSERT INTO candles VALUES (?,?,?)', ('TW', '2330', json.dumps([bar(d) for d in sessions])))
            con.execute('INSERT INTO stocks VALUES (?,?,?,?)', ('TW', 'IX0001', 'index', None))
            con.execute('INSERT INTO candles VALUES (?,?,?)', ('TW', 'IX0001', json.dumps([bar(d) for d in sessions])))
            con.execute('INSERT INTO stocks VALUES (?,?,?,?)', ('US', 'QQQ', 'index', qqq_listed))
            con.execute(
                'INSERT INTO candles VALUES (?,?,?)',
                ('US', 'QQQ', json.dumps(qqq_bars if qqq_bars is not None else [bar(d) for d in sessions])),
            )
            for sym, kind, listed_on, sym_bars in us_rows:
                con.execute('INSERT INTO stocks VALUES (?,?,?,?)', ('US', sym, kind, listed_on))
                con.execute('INSERT INTO candles VALUES (?,?,?)', ('US', sym, json.dumps(sym_bars)))
        return path

    out = tmp_path / 'out'
    out.mkdir(mode=0o700)

    # Seed published bundle: PBT (1980-10-24), UNVER (None), R01..R06 (1990-01-02).
    seed_us = [
        ('PBT', 'common_stock', '1980-10-24', full_old),
        ('UNVER', 'common_stock', None, full_old),
        *[(f'R{i:02d}', 'common_stock', '1990-01-02', full_old) for i in range(1, 7)],
    ]
    v1 = write_bundle(tmp_path / 'v1.db', 'v1', sessions_old, seed_us)
    assert publish_website_bundle(v1, out, snapshot_id='v1')['status'] == 'published_local'

    # 1. PBT reorganizes into C-Corp on 2026-12-02: pre-12/02 trust bars omitted, >=12/02 intact -> PUBLISHED!
    pbt_relisted_bars = [bar('2026-12-02'), bar('2026-12-03'), bar('2026-12-04')]
    v2_ok_rows = [
        ('PBT', 'common_stock', '2026-12-02', pbt_relisted_bars),
        ('UNVER', 'common_stock', None, full_new),
        *[(f'R{i:02d}', 'common_stock', '1990-01-02', full_new) for i in range(1, 7)],
    ]
    v2_ok = write_bundle(tmp_path / 'v2_ok.db', 'v2_ok', sessions_new, v2_ok_rows)
    assert publish_website_bundle(v2_ok, out, snapshot_id='v2_ok')['status'] == 'published_local'

    # Reset back to v1 state in a fresh output dir to test rejection cases cleanly against the prior entity history.
    out_guard = tmp_path / 'out_guard'
    out_guard.mkdir(mode=0o700)
    assert publish_website_bundle(v1, out_guard, snapshot_id='v1')['status'] == 'published_local'

    # 2. Post-relisting bar missing (2026-12-02 was observed in v1 and is >= new_listed_on, but omitted) -> BLOCKED!
    v_missing_post = write_bundle(
        tmp_path / 'v_missing_post.db',
        'v_missing_post',
        sessions_new,
        [
            ('PBT', 'common_stock', '2026-12-02', [bar('2026-12-03'), bar('2026-12-04')]),
            ('UNVER', 'common_stock', None, full_new),
            *[(f'R{i:02d}', 'common_stock', '1990-01-02', full_new) for i in range(1, 7)],
        ],
    )
    res_post = publish_website_bundle(v_missing_post, out_guard, snapshot_id='v_missing_post')
    assert res_post['status'] == 'held_history_regression'
    assert res_post['regression_summary']['markets']['US']['sample_symbols'] == ['PBT']

    # 3. Unverified prior listed_on (None -> 2026-12-02) dropping old bars -> BLOCKED!
    v_unver = write_bundle(
        tmp_path / 'v_unver.db',
        'v_unver',
        sessions_new,
        [
            ('PBT', 'common_stock', '1980-10-24', full_new),
            ('UNVER', 'common_stock', '2026-12-02', pbt_relisted_bars),
            *[(f'R{i:02d}', 'common_stock', '1990-01-02', full_new) for i in range(1, 7)],
        ],
    )
    res_unver = publish_website_bundle(v_unver, out_guard, snapshot_id='v_unver')
    assert res_unver['status'] == 'held_history_regression'
    assert res_unver['regression_summary']['markets']['US']['sample_symbols'] == ['UNVER']

    # 4. Non-session / future new_listed_on ('2026-12-05' weekend) or empty candidate bars -> BLOCKED!
    v_future = write_bundle(
        tmp_path / 'v_future.db',
        'v_future',
        sessions_new,
        [
            ('PBT', 'common_stock', '2026-12-05', []),
            ('UNVER', 'common_stock', None, full_new),
            *[(f'R{i:02d}', 'common_stock', '1990-01-02', full_new) for i in range(1, 7)],
        ],
    )
    res_future = publish_website_bundle(v_future, out_guard, snapshot_id='v_future')
    assert res_future['status'] == 'held_history_regression'
    assert res_future['regression_summary']['markets']['US']['sample_symbols'] == ['PBT']

    # 5. Benchmark QQQ advancing listed_on and dropping bars -> BLOCKED!
    v_bench = write_bundle(
        tmp_path / 'v_bench.db',
        'v_bench',
        sessions_new,
        [
            ('PBT', 'common_stock', '1980-10-24', full_new),
            ('UNVER', 'common_stock', None, full_new),
            *[(f'R{i:02d}', 'common_stock', '1990-01-02', full_new) for i in range(1, 7)],
        ],
        qqq_listed='2026-12-02',
        qqq_bars=pbt_relisted_bars,
    )
    res_bench_relist = publish_website_bundle(v_bench, out_guard, snapshot_id='v_bench')
    assert res_bench_relist['status'] == 'held_history_regression'
    assert res_bench_relist['regression_summary']['markets']['US']['sample_symbols'] == ['QQQ']

    # 6. Per-market cap: 6 relisted symbols (> 5) in one update -> BLOCKED; 5 relisted symbols (<= 5) -> ALLOWED!
    v_six = write_bundle(
        tmp_path / 'v_six.db',
        'v_six',
        sessions_new,
        [
            ('PBT', 'common_stock', '1980-10-24', full_new),
            ('UNVER', 'common_stock', None, full_new),
            *[(f'R{i:02d}', 'common_stock', '2026-12-02', pbt_relisted_bars) for i in range(1, 7)],
        ],
    )
    res_six = publish_website_bundle(v_six, out_guard, snapshot_id='v_six')
    assert res_six['status'] == 'held_history_regression'
    assert res_six['regression_summary']['markets']['US']['truncated_count'] == 6
    assert res_six['regression_summary']['markets']['US']['sample_symbols'] == ['R01', 'R02', 'R03', 'R04', 'R05', 'R06']

    v_five = write_bundle(
        tmp_path / 'v_five.db',
        'v_five',
        sessions_new,
        [
            ('PBT', 'common_stock', '1980-10-24', full_new),
            ('UNVER', 'common_stock', None, full_new),
            *[(f'R{i:02d}', 'common_stock', '2026-12-02', pbt_relisted_bars) for i in range(1, 6)],
            ('R06', 'common_stock', '1990-01-02', full_new),
        ],
    )
    assert publish_website_bundle(v_five, out_guard, snapshot_id='v_five')['status'] == 'published_local'


def test_audit_a_relisting_guard_stays_strict_for_legacy_schema_zero_volume_and_earlier_listing(tmp_path):
    import sqlite3
    from daily_stock_report.daily_update import publish_website_bundle

    sessions = ['2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03']

    def bar(day, vol=1000):
        return [day, '10', '11', '9', '10', vol, True, '10', True]

    def write(path, identity, rows, *, with_listed=True):
        with sqlite3.connect(path) as con:
            con.execute('CREATE TABLE meta(key TEXT,value TEXT)')
            con.executemany('INSERT INTO meta VALUES (?,?)', [
                ('snapshot_id', identity), ('as_of_TW', sessions[-1]), ('as_of_US', sessions[-1]),
                ('sessions_TW', json.dumps(sessions)), ('sessions_US', json.dumps(sessions)),
            ])
            cols = 'market TEXT,symbol TEXT,kind TEXT' + (',listed_on TEXT' if with_listed else '')
            con.execute(f'CREATE TABLE stocks({cols})')
            con.execute('CREATE TABLE candles(market TEXT,symbol TEXT,series_json TEXT)')
            base = [('TW', 'IX0001', 'index', None, [bar(d) for d in sessions]),
                    ('US', 'QQQ', 'index', None, [bar(d) for d in sessions])]
            for market, sym, kind, listed, bars in base + rows:
                if with_listed:
                    con.execute('INSERT INTO stocks VALUES (?,?,?,?)', (market, sym, kind, listed))
                else:
                    con.execute('INSERT INTO stocks VALUES (?,?,?)', (market, sym, kind))
                con.execute('INSERT INTO candles VALUES (?,?,?)', (market, sym, json.dumps(bars)))
        return path

    full = [bar(d) for d in sessions]
    relisted = [bar('2026-12-02'), bar('2026-12-03')]

    # 1. Legacy previous bundle without stocks.listed_on column -> cannot verify advance -> BLOCKED.
    out1 = tmp_path / 'out1'; out1.mkdir(mode=0o700)
    legacy = write(tmp_path / 'legacy.db', 'legacy', [('US', 'PBT', 'common_stock', None, full)], with_listed=False)
    assert publish_website_bundle(legacy, out1, snapshot_id='legacy')['status'] == 'published_local'
    cand = write(tmp_path / 'cand1.db', 'cand1', [('US', 'PBT', 'common_stock', '2026-12-02', relisted)])
    res = publish_website_bundle(cand, out1, snapshot_id='cand1')
    assert res['status'] == 'held_history_regression'
    assert res['regression_summary']['markets']['US']['sample_symbols'] == ['PBT']

    # 2. listed_on moving EARLIER (or unchanged) never exempts truncation.
    out2 = tmp_path / 'out2'; out2.mkdir(mode=0o700)
    seed = write(tmp_path / 'seed2.db', 'seed2', [('US', 'PBT', 'common_stock', '2026-12-01', full[1:])])
    assert publish_website_bundle(seed, out2, snapshot_id='seed2')['status'] == 'published_local'
    earlier = write(tmp_path / 'earlier.db', 'earlier', [('US', 'PBT', 'common_stock', '1990-01-02', relisted)])
    assert publish_website_bundle(earlier, out2, snapshot_id='earlier')['status'] == 'held_history_regression'

    # 3. Post-relisting date present only as a zero-volume placeholder -> not real evidence -> BLOCKED.
    out3 = tmp_path / 'out3'; out3.mkdir(mode=0o700)
    seed3 = write(tmp_path / 'seed3.db', 'seed3', [('US', 'PBT', 'common_stock', '1980-10-24', full)])
    assert publish_website_bundle(seed3, out3, snapshot_id='seed3')['status'] == 'published_local'
    zero_post = write(tmp_path / 'zero.db', 'zero', [('US', 'PBT', 'common_stock', '2026-12-02', [bar('2026-12-02', 0), bar('2026-12-03')])])
    assert publish_website_bundle(zero_post, out3, snapshot_id='zero')['status'] == 'held_history_regression'

    # 4. TW market obeys the same bounded relisting rule (allowed) while US truncation elsewhere still blocks.
    tw_seed = write(tmp_path / 'tw_seed.db', 'tw_seed', [('TW', '9999', 'common_stock', '2000-01-04', full)])
    out4 = tmp_path / 'out4'; out4.mkdir(mode=0o700)
    assert publish_website_bundle(tw_seed, out4, snapshot_id='tw_seed')['status'] == 'published_local'
    tw_relist = write(tmp_path / 'tw_relist.db', 'tw_relist', [('TW', '9999', 'common_stock', '2026-12-02', relisted)])
    assert publish_website_bundle(tw_relist, out4, snapshot_id='tw_relist')['status'] == 'published_local'


def test_history_guard_allows_reverse_split_fractional_volume_but_blocks_exact_zero_and_dropped_fractional_bar(tmp_path):
    from datetime import date
    from fractions import Fraction
    import sqlite3
    from daily_stock_report.daily_update import publish_website_bundle
    from daily_stock_report.web_bundle import _build_prices_candles_json

    d_early = date(2025, 9, 19)
    d_oct = date(2025, 10, 31)
    d_may = date(2026, 5, 1)
    d_prev = date(2026, 12, 16)
    d_curr = date(2026, 12, 17)
    sessions_16 = [d.isoformat() for d in (d_early, d_oct, d_may, d_prev)]
    sessions_17 = [d.isoformat() for d in (d_early, d_oct, d_may, d_prev, d_curr)]

    def make_series(allowed, entries):
        prices = {day: Fraction(str(close)) for day, close, _vol in entries}
        raw = {day.isoformat(): (close, close, close, close, vol) for day, close, vol in entries}
        return _build_prices_candles_json(prices, set(allowed), raw)

    def write_bundle(path, identity, as_of_us, sessions_us, rubi_json, ivea_json, qqq_json):
        with sqlite3.connect(path) as con:
            con.execute('CREATE TABLE meta(key TEXT,value TEXT)')
            con.executemany('INSERT INTO meta VALUES (?,?)', [
                ('snapshot_id', identity),
                ('as_of_TW', '2026-12-18'),
                ('as_of_US', as_of_us),
                ('sessions_TW', json.dumps(['2026-12-16', '2026-12-17', '2026-12-18'])),
                ('sessions_US', json.dumps(sessions_us)),
            ])
            con.execute('CREATE TABLE stocks(market TEXT,symbol TEXT,kind TEXT)')
            con.execute('CREATE TABLE candles(market TEXT,symbol TEXT,series_json TEXT)')
            tw_json = make_series(
                [date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18)],
                [(date(2026, 12, 16), 100.0, 1000.0), (date(2026, 12, 17), 101.0, 1100.0), (date(2026, 12, 18), 102.0, 1200.0)],
            )
            con.execute('INSERT INTO stocks VALUES (?,?,?)', ('TW', '2330', 'common_stock'))
            con.execute('INSERT INTO candles VALUES (?,?,?)', ('TW', '2330', tw_json))
            con.execute('INSERT INTO candles VALUES (?,?,?)', ('TW', 'IX0001', tw_json))
            for sym, kind, s_json in [
                ('RUBI', 'common_stock', rubi_json),
                ('IVEA', 'etf', ivea_json),
                ('QQQ', 'etf', qqq_json),
            ]:
                con.execute('INSERT INTO stocks VALUES (?,?,?)', ('US', sym, kind))
                con.execute('INSERT INTO candles VALUES (?,?,?)', ('US', sym, s_json))
        return path

    out = tmp_path / 'out'
    out.mkdir(mode=0o700)
    qqq_16 = make_series([d_early, d_oct, d_may, d_prev], [(d, 500.0, 1e6) for d in (d_early, d_oct, d_may, d_prev)])
    qqq_17 = make_series([d_early, d_oct, d_may, d_prev, d_curr], [(d, 500.0, 1e6) for d in (d_early, d_oct, d_may, d_prev, d_curr)])

    # Simulate legacy v3/v4 bundle where 2025-09-19 (0.024398) was previously rounded to 0, while 10-31/05-01 were >= 1.
    rubi_v1 = json.loads(make_series(
        [d_early, d_oct, d_may, d_prev],
        [(d_early, 2482839.45, 0.024398), (d_oct, 760792.5, 2.689105), (d_may, 1462.5, 30.854741), (d_prev, 0.0284, 43901254.978883)],
    ))
    rubi_v1[0][5] = 0
    ivea_v1 = make_series([d_early, d_oct, d_may, d_prev], [(d_prev, 24.6, 0.0)])
    v1 = write_bundle(tmp_path / 'v1.db', 'v1', '2026-12-16', sessions_16, json.dumps(rubi_v1), ivea_v1, qqq_16)
    assert publish_website_bundle(v1, out, snapshot_id='v1')['status'] == 'published_local'

    # 84.9x reverse split lowers RUBI's adjusted volume below 0.5 (previously rounded to 0 and blocked publication).
    rubi_v2 = make_series(
        [d_early, d_oct, d_may, d_prev, d_curr],
        [(d_early, 210792950.55, 0.000287), (d_oct, 64591312.5, 0.031674), (d_may, 124166.25, 0.363425), (d_prev, 0.0284, 43901254.978883), (d_curr, 0.023, 30654581.583017)],
    )
    ivea_v2 = make_series([d_early, d_oct, d_may, d_prev, d_curr], [(d_curr, 24.9, 250.0)])
    v2 = write_bundle(tmp_path / 'v2.db', 'v2', '2026-12-17', sessions_17, rubi_v2, ivea_v2, qqq_17)
    assert publish_website_bundle(v2, out, snapshot_id='v2')['status'] == 'published_local'

    # Exact 0.5 (Python banker's rounding round(0.5) == 0) must stay eligible too.
    rubi_half = make_series(
        [d_early, d_oct, d_may, d_prev, d_curr],
        [(d_early, 210792950.55, 0.000287), (d_oct, 64591312.5, 0.5), (d_may, 124166.25, 0.363425), (d_prev, 0.0284, 43901254.978883), (d_curr, 0.023, 30654581.583017)],
    )
    v_half = write_bundle(tmp_path / 'v_half.db', 'v-half', '2026-12-17', sessions_17, rubi_half, ivea_v2, qqq_17)
    assert publish_website_bundle(v_half, out, snapshot_id='v-half')['status'] == 'published_local'

    # Genuine zeroing of a previously positive fractional bar -> strictly blocked!
    rubi_zero = make_series(
        [d_early, d_oct, d_may, d_prev, d_curr],
        [(d_early, 210792950.55, 0.000287), (d_oct, 64591312.5, 0.0), (d_may, 124166.25, 0.363425), (d_prev, 0.0284, 43901254.978883), (d_curr, 0.023, 30654581.583017)],
    )
    v_zero = write_bundle(tmp_path / 'v_zero.db', 'v-zero', '2026-12-17', sessions_17, rubi_zero, ivea_v2, qqq_17)
    res_zero = publish_website_bundle(v_zero, out, snapshot_id='v-zero')
    assert res_zero['status'] == 'held_history_regression'
    assert res_zero['regression_summary']['markets']['US']['sample_symbols'] == ['RUBI']

    # Dropping a previously positive fractional bar -> strictly blocked!
    rubi_drop = make_series(
        [d_early, d_oct, d_may, d_prev, d_curr],
        [(d_early, 210792950.55, 0.000287), (d_may, 124166.25, 0.363425), (d_prev, 0.0284, 43901254.978883), (d_curr, 0.023, 30654581.583017)],
    )
    v_drop = write_bundle(tmp_path / 'v_drop.db', 'v-drop', '2026-12-17', sessions_17, rubi_drop, ivea_v2, qqq_17)
    res_drop = publish_website_bundle(v_drop, out, snapshot_id='v-drop')
    assert res_drop['status'] == 'held_history_regression'
    assert res_drop['regression_summary']['markets']['US']['sample_symbols'] == ['RUBI']
