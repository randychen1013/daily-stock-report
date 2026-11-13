"""Offline evidence for resumable acquisition, origin safety and credential handling."""
import base64
from datetime import date, datetime, timezone
import json
from pathlib import Path
import stat
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import pytest

from daily_stock_report.market_data.us_verification_fetch import acquire

DAY = date(2026, 11, 12)
FIXTURE_KEY = "fixture-not-a-real-key"


def response(url, headers):
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    assert parsed.netloc == "api.massive.com"
    assert headers["Authorization"] == "Bearer " + FIXTURE_KEY
    assert FIXTURE_KEY not in url
    if parsed.path.endswith('/types'):
        payload = {"status":"OK","results":[{"code":"CS"},{"code":"ETF"},{"code":"ADRC"}]}
    elif parsed.path == '/v3/reference/tickers':
        cursor = query.get('cursor', [None])[0]
        exchange = query.get('exchange', ['XNAS'])[0]
        if exchange == 'XNAS' and cursor is None:
            payload = {"status":"OK","results":[{"ticker":"QQQ","type":"ETF","primary_exchange":"XNAS"}],
                       "next_url":"https://api.polygon.io/v3/reference/tickers?cursor=page2"}
        else:
            ticker = 'AAPL' if cursor else 'FIXTURE'+exchange
            payload = {"status":"OK","results":[{"ticker":ticker,"type":"CS","primary_exchange":exchange}]}
    else:
        session = date.fromisoformat(parsed.path.rsplit('/',1)[-1])
        timestamp = int(datetime(session.year, session.month, session.day, 5, tzinfo=timezone.utc).timestamp()*1000)
        payload = {"status":"OK","adjusted":True,"results":[{"T":"QQQ","t":timestamp,"c":500},
                                                                    {"T":"AAPL","t":timestamp,"c":200}]}
    return json.dumps(payload).encode()


def run(destination, **kw):
    return acquire(destination, DAY, FIXTURE_KEY, count=2, sleep=kw.pop('sleep',lambda _:None),
                   clock=lambda:1000.0, transport=kw.pop('transport',response), **kw)


def test_complete_raw_acquisition_follows_all_pages_and_stays_private(tmp_path):
    calls, pauses = [], []
    def transport(url, headers):
        calls.append(url)
        return response(url,headers)
    result = run(tmp_path/'raw',transport=transport,sleep=pauses.append)
    assert result['status']=='raw_acquisition_complete'
    assert result['session_count']==2 and result['reference_page_count']==4
    assert result['full_market_verified'] is False
    assert len(calls)==7 and len(set(calls))==7
    assert pauses==[12.5]*6
    assert stat.S_IMODE((tmp_path/'raw').stat().st_mode)==0o700
    for p in (tmp_path/'raw').iterdir():
        assert stat.S_IMODE(p.stat().st_mode)==0o600
        assert FIXTURE_KEY not in p.read_text()


def test_resume_revalidates_and_makes_no_redundant_requests(tmp_path):
    target=tmp_path/'raw'
    run(target)
    result=run(target,transport=lambda *_:pytest.fail('verified cache must be reused'))
    assert result['session_count']==2 and result['reference_page_count']==4
    assert result['status']=='raw_acquisition_complete'


def test_different_request_identity_never_reuses_or_overwrites(tmp_path):
    target=tmp_path/'raw'
    run(target)
    original=(target/'identity.json').read_bytes()
    with pytest.raises(ValueError):
        acquire(target,DAY,FIXTURE_KEY,count=3,transport=lambda *_:pytest.fail('no network'),sleep=lambda _:None)
    assert (target/'identity.json').read_bytes()==original


def test_existing_unrecognized_directory_is_preserved(tmp_path):
    target=tmp_path/'raw';target.mkdir();(target/'keep').write_text('user work')
    with pytest.raises(ValueError):run(target,transport=lambda *_:pytest.fail('no network'))
    assert (target/'keep').read_text()=='user work'
    assert not (target/'identity.json').exists()


def test_tampered_response_is_rejected_before_new_requests(tmp_path):
    target=tmp_path/'raw';run(target)
    p=next(target.glob('day-*.json')); obj=json.loads(p.read_text())
    obj['raw_base64']=base64.b64encode(b'{"status":"ERROR"}').decode()
    p.write_text(json.dumps(obj))
    with pytest.raises(ValueError):run(target,transport=lambda *_:pytest.fail('no network'))


def test_foreign_pagination_never_receives_credentials(tmp_path):
    calls=[]
    def transport(url,headers):
        calls.append(url); payload=json.loads(response(url,headers))
        if urlsplit(url).path=='/v3/reference/tickers':
            payload['next_url']='https://untrusted.invalid/v3/reference/tickers?cursor=next'
        return json.dumps(payload).encode()
    with pytest.raises(ValueError):run(tmp_path/'raw',transport=transport)
    assert len(calls)==2
    assert all(urlsplit(url).netloc=='api.massive.com' for url in calls)


def test_auth_failure_is_not_retried_or_logged_with_upstream_detail(tmp_path):
    calls=[]
    def transport(url,headers):
        calls.append(url)
        raise HTTPError(url,401,FIXTURE_KEY,None,None)
    with pytest.raises(ValueError) as error:run(tmp_path/'raw',transport=transport)
    assert len(calls)==1 and FIXTURE_KEY not in str(error.value)
    manifest=json.loads((tmp_path/'raw'/'manifest.json').read_text())
    assert manifest['status']=='incomplete' and FIXTURE_KEY not in json.dumps(manifest)


def test_transport_failure_preserves_completed_cache_and_resumes(tmp_path):
    target=tmp_path/'raw';calls=[]
    def transport(url,headers):
        calls.append(url)
        if '/aggs/grouped/' in url:raise URLError(FIXTURE_KEY)
        return response(url,headers)
    with pytest.raises(ValueError) as error:run(target,transport=transport)
    assert FIXTURE_KEY not in str(error.value)
    assert len(calls)==8  # five reference calls plus three bounded attempts
    resumed=[]
    def resume(url,headers):resumed.append(url);return response(url,headers)
    assert run(target,transport=resume)['session_count']==2
    assert len(resumed)==2 and all('/aggs/grouped/' in url for url in resumed)


def test_secret_reflection_is_never_saved(tmp_path):
    def transport(url,headers):
        payload=json.loads(response(url,headers));payload['echo']=FIXTURE_KEY
        return json.dumps(payload).encode()
    with pytest.raises(ValueError):run(tmp_path/'raw',transport=transport)
    for p in (tmp_path/'raw').iterdir():
        assert FIXTURE_KEY not in p.read_text()


def test_symlink_destination_and_cache_are_rejected(tmp_path):
    real=tmp_path/'real';real.mkdir(mode=0o700)
    link=tmp_path/'link';link.symlink_to(real,target_is_directory=True)
    with pytest.raises(ValueError):run(link)
    target=tmp_path/'raw';run(target)
    cached=next(target.glob('day-*.json'));copy=tmp_path/'copy';copy.write_bytes(cached.read_bytes())
    cached.unlink();cached.symlink_to(copy)
    with pytest.raises(ValueError):run(target,transport=lambda *_:pytest.fail('no network'))
