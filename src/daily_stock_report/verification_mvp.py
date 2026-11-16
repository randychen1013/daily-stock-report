"""Explicitly partial, read-only MVP; never a full-market screening approval."""
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

from .rs import rank_scores
from .verification import build_verification_export, verification_to_dict
from .market_data.acquisition_io import load_private, strict_json, read_cached_response, save_private_json
from .market_data.us_verification_snapshot import load_us_verification_snapshot
from .market_data.tw_verification_fetch import requests_for, validate_payload


def sample_rankings(export, *, kinds=None):
    """Rank exact computed raw scores separately, optionally filtered to instrument kinds."""
    allowed = set(kinds) if kinds is not None else None
    return {
        market.market: {
            symbol: rank.rs
            for symbol, rank in rank_scores(
                {
                    row.symbol: row.score.raw
                    for row in market.rows
                    if row.score.score_status == "computed"
                    and row.score.raw is not None
                    and (allowed is None or getattr(row, "kind", "common_stock") in allowed)
                }
            ).items()
            if rank.rs is not None
        }
        for market in export.markets
    }


def close_only_row(symbol, close, as_of):
    """A current raw quote is usable; unverified historical signals are withheld."""
    return {'symbol':symbol,'close':float(close) if close is not None else None,
        'sma50':None,'sma150':None,'sma200':None,
        'sma50_gt150':None,'sma50_gt200':None,'sma150_gt200':None,'ma_reason_codes':[],
        'pr':None,'pr_status':'blocked_incomplete','score_status':'source_incomplete',
        'history_sessions':1 if close is not None else 0,'short_history':True,
        'pr_periods':[],'pr_weights':[],'pr_raw':None,'rs_line_new_high_3m':None,
        'rs_line_latest_confirmed_high_date':None,'rs_line_checked_sessions':0,
        'rs_line_requested_sessions':63,'rs_line_window_complete':False,'rs_line_reason_codes':[],
        'listed_on':None,'history_start':as_of if close is not None else None,
        'history_sessions_is_lower_bound':True,
        'score_reason_codes':[],'score_missing_dates':[]}


def build_mvp(us_directory, tw_plan_path, tw_price_directory):
    us=load_us_verification_snapshot(us_directory)
    original=build_verification_export(us['snapshot'])
    source=verification_to_dict(original); metadata=us['metadata'];sample=sample_rankings(original)
    plan=strict_json(load_private(tw_plan_path)); requests=requests_for(plan,'prices')
    prices=Path(tw_price_directory)
    if strict_json(load_private(prices/'identity.json')) != {
        'schema':'tw-raw-collection-v1','mode':'prices','plan_sha256':plan['plan_sha256']}:
        raise ValueError('Taiwan source identity mismatch')
    latest={r['symbol']:r for r in requests}; rows=[]; metadata['TW']={};evidence=[]
    for stock in sorted(plan['universe'],key=lambda s:s['symbol']):
        symbol=stock['symbol'];request=latest[symbol];path=prices/request['file'];close=None
        if path.exists() or path.is_symlink():
            data,proof=read_cached_response(path,request['url'],lambda p:validate_payload(p,request,'prices'))
            evidence.append({'symbol':symbol,**proof})
            current=[r for r in data['data'] if r['date']==plan['as_of']]
            if current and current[0]['close']>0:close=Fraction(str(current[0]['close']))
        rows.append(close_only_row(symbol,close,plan['as_of']))
        metadata['TW'][symbol]={'name':stock['name'],'venue':stock['venue'],'notes':[
            '本版僅提供當日原始收盤價；股本事件調整待核對，均線、RS與PR暫不提供',
            *([] if close is not None else ['未取得該行情日有效收盤價，不以舊價代替'])]}
    tw={'market':'TW','as_of':plan['as_of'],'benchmark':plan['benchmark'],
        'universe_id':'tw-official-candidate-plan','universe_version':plan['plan_sha256'],
        'ranking_status':'blocked_incomplete','stock_count':len(rows),'ranked_count':0,'rows':rows}
    source['markets'].insert(0,tw)
    source['mvp']={'version':'mvp-screening-v1','sample_pr':{**sample,'TW':{}},
        'sample_pool_counts':{'US':len(sample['US']),'TW':0},
        'eligible_counts':{'US':original.markets[0].stock_count,'TW':len(rows)}}
    summary={'created_at':datetime.now(timezone.utc).isoformat(),'version':'mvp-screening-v1',
        'full_market_verified':False,'us_as_of':original.markets[0].as_of.isoformat(),
        'tw_as_of':plan['as_of'],'us_rows':original.markets[0].stock_count,
        'us_sample_pr_pool':len(sample['US']),'tw_rows':len(rows),
        'tw_current_closes':sum(r['close'] is not None for r in rows),
        'us_ma200_available':sum(r['sma200']is not None for r in source['markets'][1]['rows']),
        'us_rs_high':sum(r['rs_line_new_high_3m']is True for r in source['markets'][1]['rows']),
        'original_full_market_pr_ready':False,'tw_source_evidence':evidence}
    return source,metadata,summary


def main():
    import argparse
    parser=argparse.ArgumentParser(description='Build explicitly partial screening MVP from local evidence')
    parser.add_argument('--us-directory',required=True,type=Path)
    parser.add_argument('--tw-plan',required=True,type=Path)
    parser.add_argument('--tw-price-directory',required=True,type=Path)
    parser.add_argument('--destination',required=True,type=Path)
    args=parser.parse_args()
    source,metadata,summary=build_mvp(args.us_directory,args.tw_plan,args.tw_price_directory)
    args.destination.mkdir(parents=True,exist_ok=True,mode=0o700)
    for name,value in [('input.json',source),('metadata.json',metadata),('summary.json',summary)]:
        save_private_json(args.destination/name,value,replace=True)
    print({k:v for k,v in summary.items() if k!='tw_source_evidence'})


if __name__=='__main__':main()
