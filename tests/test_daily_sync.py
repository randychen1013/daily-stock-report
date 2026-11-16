"""Daily source selection respects market close and preserves original evidence."""

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

import pytest

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.market_data.daily_sync import (
    latest_closed_us_session, taiwan_candidate_date, refresh_us_source, refresh_tw_source,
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
        taiwan_candidate_date(datetime(2026, 11, 15))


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
