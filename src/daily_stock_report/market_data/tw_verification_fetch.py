"""Raw Taiwan research collection; no price adjustment or ranking certification."""
from datetime import date, datetime, timedelta, timezone
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import time
from urllib.parse import urlencode
from .acquisition_io import (RawClient, ProviderHTTPError, cache_response,
                             load_private, save_private_json, strict_json)


def requests_for(plan, mode):
    """Plan bounded prices or full dividends; v2 queries pre-admission evidence.

    V1 retains its original query bounds. V2 is a separate price-only supplement
    with explicit parent lineage and query start, never a rewritten IPO date.
    """
    try:
        if mode not in ('prices', 'dividends') or not isinstance(plan, dict):
            raise ValueError
        body = {k:v for k,v in plan.items() if k != 'plan_sha256'}
        digest = hashlib.sha256(json.dumps(body,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        schema = plan['schema']
        if (schema not in ('tw-source-candidate-plan-v1', 'tw-source-candidate-plan-v2')
                or digest != plan['plan_sha256']
                or plan['full_market_verified'] is not False):
            raise ValueError
        supplement = schema == 'tw-source-candidate-plan-v2'
        if supplement and (mode != 'prices'
                or not isinstance(plan.get('parent_plan_sha256'), str)
                or not re.fullmatch(r'[0-9a-f]{64}', plan['parent_plan_sha256'])):
            raise ValueError
        as_of = date.fromisoformat(plan['as_of'])
        calendar = [date.fromisoformat(s) for s in plan['calendar']]
        if not calendar or calendar != sorted(set(calendar)) or calendar[-1] != as_of:
            raise ValueError
        seen = set(); result = []
        if not isinstance(plan['universe'],list) or not plan['universe']:
            raise ValueError
        for stock in plan['universe']:
            symbol = stock['symbol']
            if not isinstance(symbol,str) or not re.fullmatch(r'[0-9]{4,6}',symbol) or symbol in seen:
                raise ValueError
            seen.add(symbol)
            listed = date.fromisoformat(stock['listed_on'])
            if listed > as_of:
                raise ValueError
            if supplement and (listed <= calendar[0]
                    or stock.get('history_query_from') != calendar[0].isoformat()):
                raise ValueError
            if mode == 'dividends':
                url = 'https://api.finmindtrade.com/api/v4/data?' + urlencode({
                    'dataset':'TaiwanStockDividend','data_id':symbol,'start_date':'2005-05-01'})
                result.append({'symbol':symbol,'url':url,'file':'dividends-'+symbol+'.json'})
                continue
            start = calendar[0] if supplement else max(calendar[0],listed)
            part = 0
            while start <= as_of:
                end = min(start+timedelta(days=299),as_of)
                url = 'https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/'+symbol+'?'+urlencode({
                    'from':start.isoformat(),'to':end.isoformat(),'timeframe':'D','adjusted':'false',
                    'sort':'asc','fields':'open,high,low,close,volume,change'})
                result.append({'symbol':symbol,'from':start.isoformat(),'to':end.isoformat(),
                               'url':url,'file':f'prices-{symbol}-{part:02d}.json'})
                start = end+timedelta(days=1);part += 1
        return result
    except (ValueError, KeyError, TypeError):
        raise ValueError('Invalid Taiwan raw collection plan') from None


def validate_payload(payload, request, mode):
    try:
        if not isinstance(payload,dict) or not isinstance(payload.get('data'),list):
            raise ValueError
        rows = payload['data']
        if mode == 'dividends':
            if type(payload.get('status')) is not int or payload['status'] != 200:
                raise ValueError
            for row in rows:
                if row['stock_id'] != request['symbol']:
                    raise ValueError
                date.fromisoformat(row['date'])
        elif mode == 'prices':
            if payload.get('symbol') != request['symbol'] or not rows:
                raise ValueError
            dates = []
            for row in rows:
                day = date.fromisoformat(row['date']); close = row['close']
                if (type(close) not in (int,float) or not math.isfinite(close) or close < 0
                        or not request['from'] <= day.isoformat() <= request['to']):
                    raise ValueError
                dates.append(day)
            if dates != sorted(set(dates)):
                raise ValueError
        else:
            raise ValueError
        return len(rows)
    except (ValueError, KeyError, TypeError, OverflowError):
        raise ValueError('Invalid Taiwan provider response') from None


def collect(destination, plan, mode, key, *, max_new=None, transport=None,
            sleep=time.sleep, clock=time.time, progress=None):
    """Collect original responses, retaining missing histories as unknown evidence."""
    requests = requests_for(plan,mode)
    if max_new is not None and (type(max_new) is not int or max_new < 0):
        raise ValueError('Invalid acquisition checkpoint budget')
    destination = Path(destination)
    identity = {'schema':'tw-raw-collection-v1','mode':mode,'plan_sha256':plan['plan_sha256']}
    if destination.is_symlink():
        raise ValueError('Collection directory must not be a symlink')
    if destination.exists():
        if strict_json(load_private(destination/'identity.json')) != identity:
            raise ValueError('Different collection identity')
    else:
        destination.mkdir(parents=True,mode=0o700)
        save_private_json(destination/'identity.json',identity)
    fd = os.open(destination/'.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise ValueError('Collection is already running') from None
        client = RawClient(destination,key,transport,sleep,clock,
                           provider='Fugle' if mode=='prices' else 'FinMind')
        status = {'status':'incomplete','mode':mode,'as_of':plan['as_of'],
                  'candidate_stocks':len(plan['universe']),'requested_requests':len(requests),
                  'completed_requests':0,'absent_requests':0,'full_market_verified':False}
        def checkpoint():
            save_private_json(destination/'manifest.json',status,replace=True)
            if progress:progress(dict(status))
        checkpoint(); new = 0
        try:
            for request in requests:
                path = destination/request['file']; absence = path.with_suffix('.absence.json')
                existing = path.exists() or path.is_symlink()
                absent = absence.exists() or absence.is_symlink()
                if existing and absent:raise ValueError('Conflicting collection evidence')
                if absent:
                    proof = strict_json(load_private(absence))
                    if proof.get('request_url') != request['url'] or proof.get('http_status') != 404:
                        raise ValueError('Invalid absence evidence')
                    status['absent_requests'] += 1
                else:
                    if not existing and max_new is not None and new >= max_new:
                        status['status']='checkpoint_incomplete';checkpoint();return status
                    try:
                        cache_response(client,request['file'],request['url'],
                                       lambda payload:validate_payload(payload,request,mode))
                    except ProviderHTTPError as error:
                        if mode != 'prices' or error.status_code != 404:raise
                        save_private_json(absence,{'request_url':request['url'],'http_status':404,
                            'observed_at':datetime.fromtimestamp(clock(),timezone.utc).isoformat(),
                            'price_verified':False})
                        status['absent_requests'] += 1
                    if not existing:new += 1
                status['completed_requests'] += 1
                checkpoint()
            status['status']='raw_acquisition_complete';checkpoint();return status
        except BaseException:
            status['status']='incomplete';status['error_code']='collection_incomplete';checkpoint();raise


def main():
    import argparse
    parser=argparse.ArgumentParser(description='Resumable raw Taiwan verification research')
    parser.add_argument('--plan',required=True,type=Path)
    parser.add_argument('--destination',required=True,type=Path)
    parser.add_argument('--mode',choices=('prices','dividends'),required=True)
    parser.add_argument('--key-file',type=Path)
    parser.add_argument('--max-new',type=int)
    args=parser.parse_args()
    def report(status):
        if status['completed_requests']%20==0 or status['status']!='incomplete':
            print(json.dumps(status),flush=True)
    try:
        plan=strict_json(load_private(args.plan))
        key=(strict_json(load_private(args.key_file))['FUGLE_API_KEY'] if args.mode=='prices' else None)
        collect(args.destination,plan,args.mode,key,max_new=args.max_new,progress=report)
    except Exception:
        print('{"status":"incomplete","error_code":"collection_not_completed"}',flush=True)
        return 1
    return 0

if __name__=='__main__':raise SystemExit(main())
