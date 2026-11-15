"""Notification adapters preserve all Notion rows and isolate channel failures."""

import json
from pathlib import Path
import sqlite3
from uuid import uuid4

import pytest

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.notifications.daily_channels import deliver_daily_channels, _request


def result(tmp_path, count=201):
    body = tmp_path/'body.txt'; body.write_text('雙市場每日報告\n' + '🙂'*3000)
    database = tmp_path/'bundle.sqlite3'
    with sqlite3.connect(database) as connection:
        connection.execute('CREATE TABLE meta (key TEXT, value TEXT)')
        connection.execute("INSERT INTO meta VALUES ('snapshot_id', 'v1')")
        connection.execute('CREATE TABLE stocks (market TEXT, symbol TEXT, name TEXT, close REAL, pr INTEGER, '
                           'sample_pr INTEGER, sma50 REAL, sma150 REAL, sma200 REAL, is_benchmark INTEGER)')
        connection.executemany('INSERT INTO stocks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [
            (market, str(i), 'fixture', 100, None, 90, 80, 70, 60, 0)
            for market in ('TW', 'US') for i in range(count)])
    return {'snapshot_id':'v1', 'body_path':str(body), 'web_bundle_path':str(database),
            'markets':{'TW':{'as_of':'2026-11-13'},'US':{'as_of':'2026-11-13'}}}


def test_notion_daily_page_includes_all_stock_rows_and_deduplicates(tmp_path):
    state = tmp_path/'state'; state.mkdir(mode=0o700)
    credentials = tmp_path/'notion.json'
    save_private_json(credentials, {'integration_token':'fixture-token','parent_page_id':str(uuid4())})
    calls = []; row_count = 0
    def transport(method, url, headers, raw):
        nonlocal row_count
        payload = json.loads(raw); calls.append((method,url,payload))
        assert headers['Notion-Version'] == '2022-06-28'
        assert headers['Authorization'] == 'Bearer fixture-token'
        if url.endswith('/pages'):
            return 200, json.dumps({'id':str(uuid4())}).encode()
        children = payload['children']
        if len(children) == 2 and children[1].get('type') == 'table':
            row_count += len(children[1]['table']['children']) - 1
            return 200, json.dumps({'results':[{'id':str(uuid4())},{'id':str(uuid4())}]}).encode()
        row_count += sum(child.get('type') == 'table_row' for child in children)
        return 200, b'{}'
    run = result(tmp_path)
    cfg = {'notion_credentials':str(credentials)}
    status = deliver_daily_channels(cfg, run, state, transport=transport)
    assert row_count == 402
    assert status['notion']['status'] == 'provider_accepted'
    before = len(calls)
    assert deliver_daily_channels(cfg, run, state, transport=transport)['notion']['status'] == 'already_accepted'
    assert len(calls) == before


def test_failed_line_does_not_prevent_notion_or_expose_token(tmp_path):
    state = tmp_path/'state'; state.mkdir(mode=0o700)
    line = tmp_path/'line.json'; notion = tmp_path/'notion.json'
    save_private_json(line, {'channel_access_token':'private-line-token','targets':['U'+'a'*32]})
    save_private_json(notion, {'integration_token':'private-notion-token','parent_page_id':str(uuid4())})
    calls=[]
    def transport(method,url,headers,raw):
        calls.append(url)
        if 'api.line.me' in url:
            raise TimeoutError('private-line-token')
        if url.endswith('/pages'):
            return 200, json.dumps({'id':str(uuid4())}).encode()
        return 200, json.dumps({'results':[{'id':str(uuid4())},{'id':str(uuid4())}]}).encode()
    cfg={'line_credentials':str(line),'notion_credentials':str(notion)}
    status=deliver_daily_channels(cfg,result(tmp_path,2),state,transport=transport)
    assert status['line']['status']=='delivery_unknown'
    assert status['notion']['status']=='provider_accepted'
    assert 'private-' not in json.dumps(status)
    assert any('api.notion.com' in url for url in calls)


def test_unconfigured_destinations_make_no_requests(tmp_path):
    assert deliver_daily_channels({}, {}, tmp_path,
                                  transport=lambda *_:pytest.fail('not configured')) == {
        'line':{'status':'not_configured'},'notion':{'status':'not_configured'}}


def test_credential_never_goes_to_untrusted_endpoint():
    with pytest.raises(ValueError):
        _request('POST','https://untrusted.invalid/v1/pages','secret',{},
                 transport=lambda *_:pytest.fail('must reject URL'))
