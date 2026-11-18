"""Daily source selection respects market close and preserves original evidence."""

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

import pytest

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.market_data.daily_sync import (
    latest_available_us_session, latest_closed_us_session, taiwan_candidate_date,
    refresh_us_source, refresh_tw_source, us_eod_release_time,
)
from daily_stock_report.market_data.us_verification_fetch import EXCHANGES, us_sessions


@pytest.mark.parametrize('stamp,expected', [
    ('2026-11-13T20:59:59+00:00', '2026-11-12'),
    ('2026-11-13T21:00:00+00:00', '2026-11-13'),
    ('2026-11-15T12:00:00+00:00', '2026-11-13'),
    ('2026-11-27T18:00:00+00:00', '2026-11-27'),
    ('2026-11-27T17:59:59+00:00', '2026-11-25'),
    ('2027-01-04T21:00:00+00:00', '2027-01-04'),
    ('2027-11-26T18:00:00+00:00', '2027-11-26'),
    ('2028-07-03T17:00:00+00:00', '2028-07-03'),
])
def test_us_completed_session_with_holiday_weekend_and_early_close(stamp, expected):
    assert latest_closed_us_session(datetime.fromisoformat(stamp)).isoformat() == expected


@pytest.mark.parametrize('stamp,expected', [
    ('2026-11-16T05:29:59+00:00', '2026-11-13'),
    ('2026-11-16T05:30:00+00:00', '2026-11-16'),
    ('2026-11-15T12:00:00+00:00', '2026-11-13'),
])
def test_taiwan_completed_weekday_candidate(stamp, expected):
    assert taiwan_candidate_date(datetime.fromisoformat(stamp)).isoformat() == expected


def test_naive_execution_time_is_rejected():
    with pytest.raises(ValueError):
        latest_closed_us_session(datetime(2026, 11, 15))
    with pytest.raises(ValueError):
        latest_available_us_session(datetime(2026, 11, 15))
    with pytest.raises(ValueError):
        taiwan_candidate_date(datetime(2026, 11, 15))


@pytest.mark.parametrize('stamp,expected_closed,expected_available', [
    ('2026-11-18T08:30:00+08:00', '2026-11-17', '2026-11-16'),
    ('2026-11-18T09:14:59+08:00', '2026-11-17', '2026-11-16'),
    ('2026-11-18T09:15:00+08:00', '2026-11-17', '2026-11-17'),
    ('2026-11-18T15:30:00+08:00', '2026-11-17', '2026-11-17'),
    ('2026-11-28T09:15:00+08:00', '2026-11-27', '2026-11-27'),
])
def test_us_available_session_respects_eod_release_window(stamp, expected_closed, expected_available):
    now = datetime.fromisoformat(stamp)
    assert latest_closed_us_session(now).isoformat() == expected_closed
    assert latest_available_us_session(now).isoformat() == expected_available
    assert us_eod_release_time(date(2026, 11, 17)).isoformat() == '2026-11-17T20:15:00-05:00'
    assert us_eod_release_time(date(2026, 11, 27)).isoformat() == '2026-11-27T20:15:00-05:00'


def us_identity(as_of):
    return {'schema': 'us-raw-verification-v1', 'as_of': as_of.isoformat(),
            'sessions': [day.isoformat() for day in us_sessions(as_of, 2)],
            'exchanges': list(EXCHANGES), 'adjusted': True, 'include_otc': False}


def test_us_refresh_reuses_unchanged_days_but_not_dated_reference_pages(tmp_path, monkeypatch):
    previous = tmp_path/'previous'; previous.mkdir(mode=0o700)
    save_private_json(previous/'identity.json', us_identity(date(2026, 11, 12)))
    save_private_json(previous/'day-2026-11-12.json', {'original': 'evidence'})
    save_private_json(previous/'tickers-XNAS-0001.json', {'old': 'dated-reference'})
    destination = tmp_path/'next'; calls = []
    def acquire(root, target, key, **kwargs):
        calls.append((root, target))
        assert (root/'day-2026-11-12.json').exists()
        assert not (root/'tickers-XNAS-0001.json').exists()
    monkeypatch.setattr('daily_stock_report.market_data.daily_sync.acquire_us', acquire)
    result = refresh_us_source(previous, destination, date(2026, 11, 13), 'fixture',
                               transport=lambda *_: b'{"status":"OK","results":[]}',
                               sleep=lambda _: None, clock=lambda: 2000000000)
    assert result == destination and len(calls) == 1
    prior = json.loads((destination/'metadata-source.json').read_text())
    assert prior['as_of'] == '2026-11-12' and prior['directory'] == str(previous.resolve())
    assert json.loads((previous/'day-2026-11-12.json').read_text()) == {'original': 'evidence'}


def test_split_event_forces_reacquisition_of_adjusted_history(tmp_path, monkeypatch):
    previous = tmp_path/'previous'; previous.mkdir(mode=0o700)
    save_private_json(previous/'identity.json', us_identity(date(2026, 11, 12)))
    save_private_json(previous/'day-2026-11-12.json', {'retrieved_at': '2026-11-12T22:00:00+00:00'})
    def acquire(root, *args, **kwargs):
        assert not (root/'day-2026-11-12.json').exists()
    monkeypatch.setattr('daily_stock_report.market_data.daily_sync.acquire_us', acquire)
    refresh_us_source(previous, tmp_path/'next', date(2026, 11, 13), 'fixture',
                      transport=lambda *_: b'{"status":"OK","results":[{"ticker":"ABC","execution_date":"2026-11-13"}]}',
                      sleep=lambda _:None, clock=lambda:2000000000)
    quality = json.loads((tmp_path/'next'/'daily-sync-quality.json').read_text())
    assert quality['adjusted_history_refreshed'] is True


def test_split_already_covered_by_prior_retrieval_date_reuses_days(tmp_path, monkeypatch):
    previous = tmp_path/'previous'; previous.mkdir(mode=0o700)
    save_private_json(previous/'identity.json', us_identity(date(2026, 11, 12)))
    save_private_json(previous/'day-2026-11-12.json', {'retrieved_at': '2026-11-13T11:00:35+00:00'})
    def acquire(root, *args, **kwargs):
        assert (root/'day-2026-11-12.json').exists()
    monkeypatch.setattr('daily_stock_report.market_data.daily_sync.acquire_us', acquire)
    refresh_us_source(previous, tmp_path/'next', date(2026, 11, 13), 'fixture',
                      transport=lambda *_: b'{"status":"OK","results":[{"ticker":"ABC","execution_date":"2026-11-13"}]}',
                      sleep=lambda _:None, clock=lambda:2000000000)
    quality = json.loads((tmp_path/'next'/'daily-sync-quality.json').read_text())
    assert quality['adjusted_history_refreshed'] is False


def test_same_completed_source_is_not_refetched(tmp_path):
    previous = tmp_path/'previous'; previous.mkdir(mode=0o700)
    save_private_json(previous/'identity.json', us_identity(date(2026, 11, 13)))
    assert refresh_us_source(previous, tmp_path/'next', date(2026, 11, 13), 'fixture',
                             transport=lambda *_: pytest.fail('same source requires no fetch')) == previous


def test_tw_unchanged_candidate_does_not_fetch_or_rewrite_source(tmp_path):
    source = tmp_path/'source'; source.mkdir(mode=0o700)
    save_private_json(source/'plan.json', {'as_of':'2026-11-13'})
    sources = {'tw_source_dir': str(source), 'tw_prices_dir': 'prices'}
    assert refresh_tw_source(sources, tmp_path/'next', date(2026,11,13), 'fixture',
                             transport=lambda *_: pytest.fail('same date needs no fetch')) == sources


def test_tw_refresh_preserves_old_source_and_builds_new_calendar_plan(tmp_path, monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    from daily_stock_report.market_data.tw_verification_fetch import requests_for
    old = {'schema':'tw-source-candidate-plan-v1','as_of':'2026-11-13',
           'calendar':['2025-07-01','2026-11-13'],'benchmark':'IX0001',
           'universe':[{'symbol':'2330','listed_on':'1962-02-09','name':'fixture'}],
           'full_market_verified':False}
    old['plan_sha256']=hashlib.sha256(json.dumps(old,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
    source=tmp_path/'source';prices=tmp_path/'prices';source.mkdir(mode=0o700);prices.mkdir(mode=0o700)
    save_private_json(source/'plan.json',old)
    for name in ('stock-info.json','twse-companies.json','tpex-companies.json','tib-list.json'):
        save_private_json(source/name,[])
    first=requests_for(old,'prices')[0]
    save_private_json(prices/first['file'],{'immutable':'first-part'})
    collected=[]
    def collect(directory,plan,mode,key,**kwargs):
        collected.append(plan)
        assert json.loads((directory/first['file']).read_text())=={'immutable':'first-part'}
    monkeypatch.setattr('daily_stock_report.market_data.daily_sync.collect_tw',collect)
    def transport(url,headers):
        query=parse_qs(urlsplit(url).query)
        rows=[{'date':day,'close':100} for day in ['2025-07-01','2026-11-13','2026-11-16']
              if query['from'][0]<=day<=query['to'][0]]
        return json.dumps({'symbol':'IX0001','data':rows}).encode()
    updated=refresh_tw_source({'tw_source_dir':str(source),'tw_prices_dir':str(prices)},tmp_path/'next',
                             date(2026,11,16),'fixture',transport=transport,sleep=lambda _:None,clock=lambda:2000000000)
    new=json.loads((Path(updated['tw_source_dir'])/'plan.json').read_text())
    assert new['as_of']=='2026-11-16' and new['calendar'][-1]=='2026-11-16'
    assert new['plan_sha256']!=old['plan_sha256'] and len(collected)==1
    assert (Path(updated['tw_source_dir'])/'tib-list.json').is_file()
    assert json.loads((source/'plan.json').read_text())==old


def test_refresh_daily_sources_reuses_completed_same_day_us_etf_dir(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from daily_stock_report.market_data.daily_sync import refresh_daily_sources

    root = tmp_path / "daily-sources"
    root.mkdir(mode=0o700)
    us_dir = tmp_path / "US-2026-11-13"
    us_dir.mkdir(mode=0o700)
    save_private_json(us_dir / "identity.json", us_identity(date(2026, 11, 13)))

    us_etf_dir = tmp_path / "us-etf-metadata"
    us_etf_dir.mkdir(mode=0o700)
    save_private_json(us_etf_dir / "tickers-etf-000.json", {"results": []})
    save_private_json(us_etf_dir / "tickers-ARCX-000.json", {"results": []})
    save_private_json(us_etf_dir / "tickers-BATS-000.json", {"results": []})
    save_private_json(
        us_etf_dir / "etf-manifest.json",
        {"schema": "us-etf-metadata-v1", "as_of": "2026-11-13", "pages": 1, "completed": True},
    )
    save_private_json(
        us_etf_dir / "subbrokerage-manifest.json",
        {
            "schema": "us-subbrokerage-metadata-v1",
            "as_of": "2026-11-13",
            "exchanges": ["ARCX", "BATS"],
            "pages": 2,
            "completed": True,
        },
    )

    tw_source = tmp_path / "tw-src"
    tw_source.mkdir(mode=0o700)
    save_private_json(tw_source / "plan.json", {"as_of": "2026-11-16"})
    tw_prices = tmp_path / "tw-prices"
    tw_prices.mkdir(mode=0o700)

    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    creds = tmp_path / "creds.json"
    save_private_json(creds, {"MASSIVE_API_KEY": "mkey", "FUGLE_API_KEY": "fkey"})

    monkeypatch.setattr(
        "daily_stock_report.market_data.daily_sync.fetch_us_subbrokerage_metadata",
        lambda *a, **kw: pytest.fail("complete same-day us_etf_dir must not re-fetch Massive metadata"),
    )

    # 2026-11-16 14:00 Taipei = 06:00 UTC -> us_date is 2026-11-13, tw_date is 2026-11-16
    now = datetime(2026, 11, 16, 6, 0, tzinfo=timezone.utc)
    updated = refresh_daily_sources(
        {
            "state_dir": str(state),
            "sync_root": str(root),
            "market_data_credentials": str(creds),
            "sources": {
                "us_dir": str(us_dir),
                "us_etf_dir": str(us_etf_dir),
                "tw_source_dir": str(tw_source),
                "tw_prices_dir": str(tw_prices),
            },
        },
        now=now,
        transport=lambda *_: pytest.fail("nothing should need fetching"),
        sleep=lambda _: None,
        clock=lambda: now.timestamp(),
    )
    assert updated["us_etf_dir"] == str(us_etf_dir)
    assert not (root / "US-ETF-2026-11-13").exists()


def test_refresh_daily_sources_fast_tw_skips_tw_extras_refetch(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from urllib.parse import parse_qs, urlsplit
    from daily_stock_report.market_data.daily_sync import refresh_daily_sources
    from daily_stock_report.market_data.tw_daily_batch import (
        TPEX_ESB_LATEST_URL,
        TPEX_MAINBOARD_QUOTES_URL,
        TWSE_STOCK_DAY_ALL_URL,
    )
    from tests.test_tw_daily_batch import _build_complete_tw_fixture

    root = tmp_path / "daily-sources"
    root.mkdir(mode=0o700)
    us_dir = tmp_path / "US-2026-11-13"
    us_dir.mkdir(mode=0o700)
    save_private_json(us_dir / "identity.json", us_identity(date(2026, 11, 13)))

    tw_sources = _build_complete_tw_fixture(
        tmp_path,
        sessions=["2026-11-12"],
        symbols=[{"symbol": "2330", "listed_on": "1994-09-05", "name": "TSMC", "venue": "twse"}],
        closes_by_sym={"2330": {"2026-11-12": 2200.0}},
    )
    tw_extras = tmp_path / "tw-extras"
    tw_extras.mkdir(mode=0o700)
    tw_sources["tw_extras_dir"] = str(tw_extras)

    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    creds = tmp_path / "creds.json"
    save_private_json(creds, {"MASSIVE_API_KEY": "mkey", "FUGLE_API_KEY": "fkey"})

    monkeypatch.setattr(
        "daily_stock_report.market_data.daily_sync.fetch_tw_extras",
        lambda *a, **kw: pytest.fail("fast TW daily batch must not refetch tw_extras"),
    )
    monkeypatch.setattr(
        "daily_stock_report.market_data.daily_sync.collect_tw",
        lambda *a, **kw: pytest.fail("fast TW daily batch must not invoke collect_tw"),
    )

    def transport(url: str, headers: dict) -> bytes:
        if "candles/IX0001" in url:
            rows = [{"date": "2026-11-12", "close": 22500.0}, {"date": "2026-11-13", "close": 22600.0}]
            return json.dumps({"symbol": "IX0001", "data": rows}).encode("utf-8")
        if url == TWSE_STOCK_DAY_ALL_URL:
            return (
                '"日期","證券代號","證券名稱","成交股數","成交金額","開盤價","最高價","最低價","收盤價","漲跌價差","成交筆數"\n'
                '"1151113","2330","台積電","1000","1000","2210","2220","2200","2215","15","1"\n'
            ).encode("utf-8")
        if url == TPEX_MAINBOARD_QUOTES_URL:
            return json.dumps([{"Date": "1151113", "SecuritiesCompanyCode": "1240", "Close": "50", "Open": "50", "High": "50", "Low": "50", "TradingShares": "10"}]).encode("utf-8")
        if url == TPEX_ESB_LATEST_URL:
            return json.dumps([{"Date": "1151113", "SecuritiesCompanyCode": "7924", "Highest": "91", "Lowest": "89", "Average": "90", "LatestPrice": "90", "TransactionVolume": "10"}]).encode("utf-8")
        raise AssertionError(f"Unexpected URL: {url}")

    # 2026-11-13 18:00 Taipei -> tw_candidate is 2026-11-13, us_date is 2026-11-12? Wait use 2026-11-14 02:00 UTC?
    # Better: US 2026-11-13 closes at 2026-11-14 01:00 UTC -> use 2026-11-14 06:00 UTC? Wait taiwan_candidate_date(Saturday 11-14) = 2026-11-13!
    now = datetime(2026, 11, 14, 6, 0, tzinfo=timezone.utc)
    updated = refresh_daily_sources(
        {
            "state_dir": str(state),
            "sync_root": str(root),
            "market_data_credentials": str(creds),
            "sources": {"us_dir": str(us_dir), **tw_sources},
        },
        now=now,
        transport=transport,
        sleep=lambda _: None,
        clock=lambda: now.timestamp(),
    )
    assert updated["tw_prices_dir"] == tw_sources["tw_prices_dir"]
    assert updated["tw_extras_dir"] == str(tw_extras)
    assert Path(updated["tw_daily_dir"], "day-2026-11-13.json").is_file()


@pytest.mark.parametrize("failure_mode", ["http_403", "empty_envelope"])
def test_refresh_daily_sources_defers_us_on_provider_rejection_and_still_updates_tw(
    tmp_path, monkeypatch, failure_mode,
):
    from urllib.error import HTTPError
    from daily_stock_report.market_data.daily_sync import refresh_daily_sources
    from daily_stock_report.market_data.tw_daily_batch import (
        TPEX_ESB_LATEST_URL,
        TPEX_MAINBOARD_QUOTES_URL,
        TWSE_STOCK_DAY_ALL_URL,
    )
    from tests.test_tw_daily_batch import _build_complete_tw_fixture

    root = tmp_path / "daily-sources"
    root.mkdir(mode=0o700)
    us_dir = tmp_path / "US-2026-11-12"
    us_dir.mkdir(mode=0o700)
    save_private_json(us_dir / "identity.json", us_identity(date(2026, 11, 12)))
    us_etf_dir = tmp_path / "us-etf-metadata"
    us_etf_dir.mkdir(mode=0o700)

    tw_sources = _build_complete_tw_fixture(
        tmp_path,
        sessions=["2026-11-12"],
        symbols=[{"symbol": "2330", "listed_on": "1994-09-05", "name": "TSMC", "venue": "twse"}],
        closes_by_sym={"2330": {"2026-11-12": 2200.0}},
    )

    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    creds = tmp_path / "creds.json"
    save_private_json(creds, {"MASSIVE_API_KEY": "mkey", "FUGLE_API_KEY": "fkey"})

    monkeypatch.setattr(
        "daily_stock_report.market_data.daily_sync.fetch_us_subbrokerage_metadata",
        lambda *a, **kw: pytest.fail("deferred US run should not fetch US ETF metadata"),
    )

    def transport(url: str, headers: dict) -> bytes:
        if "api.massive.com/stocks/v1/splits" in url:
            return json.dumps({"status": "OK", "results": []}).encode("utf-8")
        if "api.massive.com/v3/reference/tickers/types" in url:
            return json.dumps({"status": "OK", "results": [{"code": "CS"}]}).encode("utf-8")
        if "api.massive.com/v3/reference/tickers" in url:
            return json.dumps({"status": "OK", "results": [{"ticker": "AAPL"}]}).encode("utf-8")
        if "api.massive.com/v2/aggs/grouped/" in url:
            if failure_mode == "http_403":
                raise HTTPError(url, 403, "Forbidden", {}, None)
            return json.dumps({"status": "OK", "results": []}).encode("utf-8")
        if "candles/IX0001" in url:
            rows = [{"date": "2026-11-12", "close": 22500.0}, {"date": "2026-11-13", "close": 22600.0}]
            return json.dumps({"symbol": "IX0001", "data": rows}).encode("utf-8")
        if url == TWSE_STOCK_DAY_ALL_URL:
            return (
                '"日期","證券代號","證券名稱","成交股數","成交金額","開盤價","最高價","最低價","收盤價","漲跌價差","成交筆數"\n'
                '"1151113","2330","台積電","1000","1000","2210","2220","2200","2215","15","1"\n'
            ).encode("utf-8")
        if url == TPEX_MAINBOARD_QUOTES_URL:
            return json.dumps([{"Date": "1151113", "SecuritiesCompanyCode": "1240", "Close": "50", "Open": "50", "High": "50", "Low": "50", "TradingShares": "10"}]).encode("utf-8")
        if url == TPEX_ESB_LATEST_URL:
            return json.dumps([{"Date": "1151113", "SecuritiesCompanyCode": "7924", "Highest": "91", "Lowest": "89", "Average": "90", "LatestPrice": "90", "TransactionVolume": "10"}]).encode("utf-8")
        raise AssertionError(f"Unexpected URL: {url}")

    # 2026-11-14 06:00 UTC = 2026-11-14 01:00 EST -> us_date is 2026-11-13, tw_candidate is 2026-11-13.
    now = datetime(2026, 11, 14, 6, 0, tzinfo=timezone.utc)
    updated = refresh_daily_sources(
        {
            "state_dir": str(state),
            "sync_root": str(root),
            "market_data_credentials": str(creds),
            "sources": {"us_dir": str(us_dir), "us_etf_dir": str(us_etf_dir), **tw_sources},
        },
        now=now,
        transport=transport,
        sleep=lambda _: None,
        clock=lambda: now.timestamp(),
    )
    assert updated["us_dir"] == str(us_dir)
    assert updated["us_etf_dir"] == str(us_etf_dir)
    assert (us_dir / "rate.json").is_file()
    assert Path(updated["tw_daily_dir"], "day-2026-11-13.json").is_file()
    saved = json.loads((state / "current-sources.json").read_text(encoding="utf-8"))
    assert saved["sources"]["us_dir"] == str(us_dir)
    assert saved["sources"]["tw_daily_dir"] == updated["tw_daily_dir"]
