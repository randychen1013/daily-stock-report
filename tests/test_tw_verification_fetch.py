import hashlib,json
from copy import deepcopy
from urllib.parse import parse_qs,urlsplit
import pytest
from daily_stock_report.market_data.tw_verification_fetch import requests_for,validate_payload,collect

def plan():
    p={'schema':'tw-source-candidate-plan-v1','as_of':'2026-11-13','calendar':['2025-07-01','2026-11-13'],
       'benchmark':'IX0001','universe':[{'symbol':'2330','listed_on':'1962-02-09','name':'fixture'}],
       'full_market_verified':False}
    p['plan_sha256']=hashlib.sha256(json.dumps(p,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
    return p

def test_price_chunks_are_bounded_and_keep_current_asof():
    req=requests_for(plan(),'prices')
    assert len(req)==2 and req[0]['from']=='2025-07-01' and req[-1]['to']=='2026-11-13'
    assert all(urlsplit(r['url']).netloc=='api.fugle.tw' for r in req)
    assert all(parse_qs(urlsplit(r['url']).query)['adjusted']==['false'] for r in req)

def test_dividend_full_history_uses_no_recorddate_end_cutoff():
    req=requests_for(plan(),'dividends')
    assert len(req)==1
    q=parse_qs(urlsplit(req[0]['url']).query)
    assert q['dataset']==['TaiwanStockDividend'] and q['start_date']==['2005-05-01']
    assert q['data_id']==['2330'] and 'end_date' not in q and 'token' not in q

@pytest.mark.parametrize('mode',['unknown',None])
def test_invalid_mode_is_rejected(mode):
    with pytest.raises(ValueError):requests_for(plan(),mode)

def test_plan_tamper_and_duplicate_symbols_are_rejected():
    p=plan();p['universe'].append(deepcopy(p['universe'][0]))
    with pytest.raises(ValueError):requests_for(p,'prices')
    p['plan_sha256']=hashlib.sha256(json.dumps({k:v for k,v in p.items() if k!='plan_sha256'},sort_keys=True,ensure_ascii=True).encode()).hexdigest()
    with pytest.raises(ValueError):requests_for(p,'prices')

def test_raw_rows_must_match_requested_symbol_and_window():
    r=requests_for(plan(),'prices')[0]
    p={'symbol':'2330','data':[{'date':'2025-07-01','close':100}]}
    assert validate_payload(p,r,'prices')==1
    for bad in ({'symbol':'other','data':p['data']},{'symbol':'2330','data':[{'date':'2026-11-13','close':100}]},
                {'symbol':'2330','data':[{'date':'2025-07-01','close':float('nan')}]},
                {'symbol':'2330','data':p['data']*2}):
        with pytest.raises(ValueError):validate_payload(bad,r,'prices')

def test_empty_dividend_history_is_not_fabricated_or_mislabelled():
    r=requests_for(plan(),'dividends')[0]
    assert validate_payload({'status':200,'data':[]},r,'dividends')==0
    with pytest.raises(ValueError):validate_payload({'status':402,'data':[]},r,'dividends')
    with pytest.raises(ValueError):validate_payload({'status':200,'data':[{'stock_id':'other','date':'2025-01-01'}]},r,'dividends')

def test_bounded_checkpoint_resumes_without_repeating_cached_price(tmp_path):
    calls=[]
    def transport(url,headers):
        calls.append(url);assert headers['X-API-KEY']=='fixture-key'
        q=parse_qs(urlsplit(url).query)
        return json.dumps({'symbol':'2330','data':[{'date':q['from'][0],'close':100}]}).encode()
    p=tmp_path/'raw'
    first=collect(p,plan(),'prices','fixture-key',max_new=1,transport=transport,sleep=lambda _:None,clock=lambda:1000)
    assert first['status']=='checkpoint_incomplete' and first['completed_requests']==1
    result=collect(p,plan(),'prices','fixture-key',transport=transport,sleep=lambda _:None,clock=lambda:1000)
    assert result['status']=='raw_acquisition_complete' and result['full_market_verified'] is False
    assert len(calls)==2

def test_anonymous_dividend_collection_never_gets_other_provider_key(tmp_path):
    def transport(url,headers):
        assert 'Authorization' not in headers and 'X-API-KEY' not in headers
        return b'{"status":200,"data":[]}'
    assert collect(tmp_path/'events',plan(),'dividends',None,transport=transport,sleep=lambda _:None,clock=lambda:1000)['completed_requests']==1

def test_fugle_404_is_saved_as_unverified_absence_and_reused(tmp_path):
    from urllib.error import HTTPError
    def transport(url,headers):raise HTTPError(url,404,'fixture diagnostic',None,None)
    p=tmp_path/'raw'
    result=collect(p,plan(),'prices','fixture-key',transport=transport,sleep=lambda _:None,clock=lambda:1000)
    assert result['absent_requests']==2 and result['full_market_verified'] is False
    collect(p,plan(),'prices','fixture-key',transport=lambda *_:pytest.fail('must reuse absence evidence'),sleep=lambda _:None,clock=lambda:1000)
