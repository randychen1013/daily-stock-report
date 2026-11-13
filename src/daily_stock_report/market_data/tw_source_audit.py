"""Offline Taiwan raw-source audit, deliberately separate from price certification.

Public builders preserve every candidate and unknown. Dividend distributions
retain reported monetary units; these are NOT share ratios. Reference changes
are evidence for reconciliation, never capital adjustment factors.
"""
from datetime import date, datetime
from fractions import Fraction
import math
from pathlib import Path

from .acquisition_io import load_private, read_cached_response, strict_json
from .tw_verification_fetch import requests_for, validate_payload


def _number(value):
    try: valid=type(value) in (int,float) and math.isfinite(value) and value>=0
    except OverflowError: valid=False
    if not valid:
        raise ValueError('Invalid Taiwan audit amount')
    return Fraction(str(value))


def _decimal(value):
    """Exact decimal representation for finite-decimal provider numbers."""
    numerator, denominator = value.numerator, value.denominator
    sign = '-' if numerator < 0 else ''; numerator = abs(numerator)
    whole, remainder = divmod(numerator, denominator)
    digits = []
    while remainder:
        remainder *= 10; digit, remainder = divmod(remainder, denominator)
        digits.append(str(digit))
        if len(digits) > 1000:
            raise ValueError('Nondecimal Taiwan audit amount')
    return sign + str(whole) + ('.' + ''.join(digits) if digits else '')


def _dividend_events(payload, start, as_of):
    events = []; reasons = set(); seen = set()
    for row in payload['data']:
        for kind, keys, effective_key in (
            ('cash_dividend', ('CashEarningsDistribution','CashStatutorySurplus'),
             'CashExDividendTradingDate'),
            ('stock_distribution_amount', ('StockEarningsDistribution','StockStatutorySurplus'),
             'StockExDividendTradingDate'),
        ):
            try: amount = sum((_number(row[key]) for key in keys), Fraction(0))
            except KeyError: raise ValueError('Missing Taiwan dividend amount') from None
            effective = row.get(effective_key)
            if not effective:
                if amount: reasons.add('dividend_effective_date_missing')
                continue
            try: day = date.fromisoformat(effective)
            except (ValueError,TypeError): raise ValueError('Invalid dividend effective date') from None
            if not amount or not start <= day <= as_of:
                continue
            identity = (day,kind)
            if identity in seen:
                # Revised/overlapping provider records require reconciliation;
                # summing or picking the last one would invent a distribution.
                reasons.add('dividend_event_overlap')
            seen.add(identity)
            events.append({'date':day.isoformat(),'kind':kind,'amount':_decimal(amount),
                           'record_date':row['date']})
    return sorted(events,key=lambda e:(e['date'],e['kind'],e['record_date'])), reasons


def build_tw_source_audit(plan, price_payloads, dividend_payloads, *, absent_prices=()):
    """Audit mappings of planned cache filename -> decoded provider response.

    Uncollected requests, known 404s, nonpositive quotes and post-listing price
    gaps stay distinct. This never fills prices, infers IPO dates, computes share
    ratios, ranks a reduced pool, or sets full_market_verified to true.
    """
    price_requests = requests_for(plan,'prices'); dividend_requests = requests_for(plan,'dividends')
    price_index = {r['file']:r for r in price_requests}
    dividend_index = {r['file']:r for r in dividend_requests}
    absent = set(absent_prices)
    if (not isinstance(price_payloads,dict) or not isinstance(dividend_payloads,dict)
            or set(price_payloads)-price_index.keys() or set(dividend_payloads)-dividend_index.keys()
            or absent-price_index.keys() or absent.intersection(price_payloads)):
        raise ValueError('Conflicting or unplanned Taiwan audit evidence')
    calendar = [date.fromisoformat(d) for d in plan['calendar']]
    as_of = date.fromisoformat(plan['as_of']); days = set(calendar)
    collected = {s['symbol']:{} for s in plan['universe']}
    for filename,payload in price_payloads.items():
        request=price_index[filename];validate_payload(payload,request,'prices')
        for row in payload['data']:
            day=date.fromisoformat(row['date']); target=collected[request['symbol']]
            if day not in days or day in target:
                raise ValueError('Duplicate or non-session Taiwan price')
            target[day]=row
    for filename,payload in dividend_payloads.items():
        validate_payload(payload,dividend_index[filename],'dividends')
    output=[]
    for stock in sorted(plan['universe'],key=lambda s:s['symbol']):
        symbol=stock['symbol'];listed=date.fromisoformat(stock['listed_on'])
        own=[r['file'] for r in price_requests if r['symbol']==symbol]
        missing_requests=[f for f in own if f not in price_payloads and f not in absent]
        absences=sorted(absent.intersection(own));raw=collected[symbol];positive={};zero=[]
        reasons={'capital_actions_unverified'}
        if missing_requests:reasons.add('price_requests_pending')
        if absences:reasons.add('provider_price_absent')
        if stock.get('in_fugle_default_universe') is False:reasons.add('not_in_provider_default_universe')
        for day,row in raw.items():
            close=_number(row['close'])
            if day < listed:raise ValueError('Taiwan quote predates declared listing')
            if close:positive[day]=close
            else:zero.append(day.isoformat())
        missing=[d.isoformat() for d in calendar if d>=listed and d not in positive]
        if missing:reasons.add('source_price_gap')
        if zero:reasons.add('nonpositive_source_price')
        reference_changes=[]
        for previous,current in zip(calendar,calendar[1:]):
            if previous not in positive or current not in positive:continue
            change=raw[current].get('change')
            if type(change) not in (int,float) or not math.isfinite(change):
                reasons.add('reference_change_missing');continue
            implied=positive[current]-Fraction(str(change))
            if implied<=0:
                reasons.add('reference_price_invalid');continue
            difference=positive[previous]-implied
            if difference:
                reference_changes.append({'date':current.isoformat(),
                    'previous_close':_decimal(positive[previous]),
                    'implied_reference':_decimal(implied),'difference':_decimal(difference)})
        dividend=dividend_payloads.get('dividends-'+symbol+'.json')
        if dividend is None:
            reasons.add('dividend_history_pending');events=[]
        else:
            events,extra=_dividend_events(dividend,calendar[0],as_of);reasons.update(extra)
        output.append({'symbol':symbol,'name':stock['name'],'venue':stock['venue'],
            'listed_on':stock['listed_on'],'missing_price_requests':missing_requests,
            'listing_date_semantics':'source_venue_admission_not_verified_ipo',
            'absent_price_requests':absences,'missing_sessions':missing,
            'nonpositive_close_dates':sorted(zero),
            'prices':[{'date':d.isoformat(),'close':_decimal(positive[d])} for d in sorted(positive)],
            'reference_changes':reference_changes,'dividend_events':events,
            'reason_codes':sorted(reasons)})
    return {'schema':'tw-source-audit-v1','as_of':plan['as_of'],'plan_sha256':plan['plan_sha256'],
        'candidate_count':len(output),'requested_price_requests':len(price_requests),
        'completed_price_requests':len(price_payloads)+len(absent),
        'requested_dividend_requests':len(dividend_requests),
        'completed_dividend_requests':len(dividend_payloads),'full_market_verified':False,'rows':output}


def load_tw_source_audit(plan_path, prices_directory, dividends_directory):
    """Read a live partial or complete cache without credentials or network.

    Atomic cache files can be read while collectors run. A missing file remains
    pending in this audit; a later invocation can include newly published files.
    Each positive response is checked against its independently planned URL.
    """
    plan=strict_json(load_private(plan_path));payloads={};sources=[];absent=set()
    for mode,directory in (('prices',prices_directory),('dividends',dividends_directory)):
        directory=Path(directory)
        if directory.is_symlink():raise ValueError('Audit directory must not be a symlink')
        identity=strict_json(load_private(directory/'identity.json'))
        if identity!={'schema':'tw-raw-collection-v1','mode':mode,'plan_sha256':plan['plan_sha256']}:
            raise ValueError('Taiwan audit collection identity mismatch')
        values={};payloads[mode]=values
        for request in requests_for(plan,mode):
            path=directory/request['file'];absence=path.with_suffix('.absence.json')
            exists=path.exists() or path.is_symlink()
            if absence.exists() or absence.is_symlink():
                if exists or mode!='prices':raise ValueError('Conflicting Taiwan absence evidence')
                proof=strict_json(load_private(absence))
                try:
                    if (proof['request_url']!=request['url'] or type(proof['http_status'])is not int
                            or proof['http_status']!=404 or proof['price_verified']is not False
                            or datetime.fromisoformat(proof['observed_at']).utcoffset()is None):
                        raise ValueError
                except (ValueError,TypeError,KeyError):raise ValueError('Invalid Taiwan absence evidence') from None
                absent.add(request['file']);sources.append({'file':absence.name,**{
                    key:proof[key] for key in ('request_url','http_status','observed_at','price_verified')}})
            elif exists:
                value,proof=read_cached_response(path,request['url'],
                    lambda p:validate_payload(p,request,mode))
                values[request['file']]=value;sources.append({'file':request['file'],**proof})
    result=build_tw_source_audit(plan,payloads['prices'],payloads['dividends'],absent_prices=absent)
    result['sources']=sorted(sources,key=lambda s:s['file'])
    return result
