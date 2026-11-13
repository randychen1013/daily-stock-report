"""Taiwan raw evidence is audited before any price adjustment or ranking."""
import base64
import hashlib
import json
import pytest
from daily_stock_report.market_data.tw_verification_fetch import requests_for
from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.market_data.tw_source_audit import build_tw_source_audit, load_tw_source_audit


def plan():
    p = {'schema':'tw-source-candidate-plan-v1','as_of':'2026-11-13',
         'calendar':['2026-11-11','2026-11-12','2026-11-13'],
         'benchmark':'IX0001','full_market_verified':False,'universe':[
             {'symbol':'1101','name':'A','listed_on':'1962-02-09','venue':'TSE',
              'in_fugle_default_universe':True},
             {'symbol':'6488','name':'B','listed_on':'2026-11-12','venue':'OTC',
              'in_fugle_default_universe':False}]}
    p['plan_sha256'] = hashlib.sha256(json.dumps(p,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
    return p


def prices(symbol='1101', rows=None):
    return {'symbol':symbol,'data':rows or [
        {'date':'2026-11-11','close':100,'change':1},
        {'date':'2026-11-12','close':95,'change':-5},
        {'date':'2026-11-13','close':96,'change':2}]}


def dividend():
    # Record date AFTER ex-date must not hide a real cash event.
    return {'status':200,'data':[{'stock_id':'1101','date':'2026-11-20',
        'CashEarningsDistribution':1,'CashStatutorySurplus':0,
        'StockEarningsDistribution':0,'StockStatutorySurplus':0,
        'CashExDividendTradingDate':'2026-11-13','StockExDividendTradingDate':''}]}


def test_partial_audit_preserves_all_candidates_and_never_certifies():
    result = build_tw_source_audit(plan(), {'prices-1101-00.json':prices()},
                                   {'dividends-1101.json':dividend()})
    assert result['candidate_count'] == 2 and result['full_market_verified'] is False
    a,b = result['rows']
    assert a['symbol']=='1101' and a['listed_on']=='1962-02-09'
    assert a['missing_sessions']==[] and len(a['prices'])==3
    assert a['reference_changes']==[{'date':'2026-11-13','previous_close':'95',
        'implied_reference':'94','difference':'1'}]
    assert a['dividend_events']==[{'date':'2026-11-13','kind':'cash_dividend',
        'amount':'1','record_date':'2026-11-20'}]
    assert 'capital_actions_unverified' in a['reason_codes']
    assert b['missing_sessions']==['2026-11-12','2026-11-13']
    assert 'not_in_provider_default_universe' in b['reason_codes']
    assert 'dividend_history_pending' in b['reason_codes']


def test_gaps_and_zero_quotes_are_not_filled_or_treated_as_new_ipo():
    data = prices(rows=[{'date':'2026-11-11','close':100,'change':0},
                        {'date':'2026-11-13','close':0,'change':0}])
    a=build_tw_source_audit(plan(),{'prices-1101-00.json':data},{})['rows'][0]
    assert a['missing_sessions']==['2026-11-12','2026-11-13']
    assert a['nonpositive_close_dates']==['2026-11-13']
    assert a['reference_changes']==[]  # gap must not create a false adjacent-day action
    assert a['listed_on']=='1962-02-09'


def test_positive_stock_amount_without_effective_date_is_unresolved():
    d=dividend(); d['data'][0]['StockEarningsDistribution']=0.5
    a=build_tw_source_audit(plan(),{}, {'dividends-1101.json':d})['rows'][0]
    assert 'dividend_effective_date_missing' in a['reason_codes']
    assert not any(e['kind']=='stock_dividend' for e in a['dividend_events'])


def test_stock_amount_retains_units_without_assuming_par_ten():
    d=dividend();r=d['data'][0];r['StockEarningsDistribution']=0.5
    r['StockExDividendTradingDate']='2026-11-12'
    a=build_tw_source_audit(plan(),{}, {'dividends-1101.json':d})['rows'][0]
    assert a['dividend_events'][0]=={'date':'2026-11-12','kind':'stock_distribution_amount',
                                    'amount':'0.5','record_date':'2026-11-20'}


@pytest.mark.parametrize('bad', [float('nan'),float('inf'),-1,True,'1'])
def test_invalid_dividend_numbers_rejected(bad):
    d=dividend();d['data'][0]['CashEarningsDistribution']=bad
    with pytest.raises(ValueError):build_tw_source_audit(plan(),{}, {'dividends-1101.json':d})


def test_duplicate_price_or_foreign_request_does_not_overwrite():
    with pytest.raises(ValueError):build_tw_source_audit(plan(),{'unplanned.json':prices()},{})
    p=plan();data=prices();data['data'].append(data['data'][0])
    with pytest.raises(ValueError):build_tw_source_audit(p,{'prices-1101-00.json':data},{})


def test_valid_absence_keeps_row_unknown_and_conflicting_evidence_rejected():
    result=build_tw_source_audit(plan(),{}, {},absent_prices={'prices-1101-00.json'})
    assert 'provider_price_absent' in result['rows'][0]['reason_codes']
    with pytest.raises(ValueError):build_tw_source_audit(plan(),{'prices-1101-00.json':prices()},
        {},absent_prices={'prices-1101-00.json'})


def test_loader_is_offline_validates_fingerprint_and_expected_request(tmp_path):
    p=plan(); source=tmp_path/'plan.json'; save_private_json(source,p)
    rawdir=tmp_path/'prices';divdir=tmp_path/'dividends';rawdir.mkdir();divdir.mkdir()
    for mode,directory in [('prices',rawdir),('dividends',divdir)]:
        save_private_json(directory/'identity.json',{'schema':'tw-raw-collection-v1',
            'mode':mode,'plan_sha256':p['plan_sha256']})
    req=requests_for(p,'prices')[0];raw=json.dumps(prices()).encode()
    target=rawdir/req['file'];save_private_json(target,{'request_url':req['url'],
        'raw_base64':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest(),
        'retrieved_at':'2026-11-13T09:00:00+00:00'})
    a=load_tw_source_audit(source,rawdir,divdir)
    assert a['completed_price_requests']==1 and len(a['sources'])==1
    e=json.loads(target.read_text());e['sha256']='0'*64;save_private_json(target,e,replace=True)
    with pytest.raises(ValueError):load_tw_source_audit(source,rawdir,divdir)


def test_dividends_outside_window_not_applied_and_empty_history_not_verified():
    d=dividend();d['data'][0]['CashExDividendTradingDate']='2026-12-01'
    a=build_tw_source_audit(plan(),{}, {'dividends-1101.json':d})['rows'][0]
    assert a['dividend_events']==[]
    d['data']=[]
    a=build_tw_source_audit(plan(),{}, {'dividends-1101.json':d})['rows'][0]
    assert 'dividend_history_pending' not in a['reason_codes']
    assert 'capital_actions_unverified' in a['reason_codes']


def test_overlapping_dividend_records_remain_unresolved_instead_of_summing():
    d=dividend(); d['data'].append({**d['data'][0],'date':'2026-11-21'})
    a=build_tw_source_audit(plan(),{}, {'dividends-1101.json':d})['rows'][0]
    assert 'dividend_event_overlap' in a['reason_codes']
    assert len(a['dividend_events'])==2
    assert all(e['amount']=='1' for e in a['dividend_events'])


def test_loader_rejects_wrong_collection_identity(tmp_path):
    p=plan(); source=tmp_path/'plan.json'; save_private_json(source,p)
    directory=tmp_path/'prices';directory.mkdir()
    save_private_json(directory/'identity.json',{'schema':'tw-raw-collection-v1',
        'mode':'dividends','plan_sha256':p['plan_sha256']})
    with pytest.raises(ValueError, match='identity'):
        load_tw_source_audit(source,directory,directory)
