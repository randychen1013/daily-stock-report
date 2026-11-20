"""Materialize all declared US candidates without inventing listing history.

The pure builder consumes verified raw-cache records. The loader only reads
known private cache files; neither entry point requests data or changes state.
Snapshot calculation readiness is separate from full-market certification.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
from urllib.parse import urlencode

from ..snapshot import BASIS, RULE, UNRESOLVED_SCHEMA, parse_snapshot
from .acquisition_io import load_private, read_cached_response, strict_json
from .us_metadata_fetch import requests_for, validate_payload
from .us_verification_adapter import CachedSource, TYPE_URL, load_us_source_plan
from .us_verification_fetch import EXCHANGES, NEW_YORK, ORIGIN, next_ticker_url, us_sessions, validate_daily


EARLY_CLOSES = frozenset(date.fromisoformat(s) for s in (
    '2025-11-28', '2025-12-24', '2026-11-27', '2026-12-24',
    '2027-11-26', '2028-07-03', '2028-11-24'))


@dataclass(frozen=True)
class MetadataAbsence:
    """A private, URL-bound 404 observation, never an IPO or delisting proof."""
    proof: Mapping


def us_session_close(session):
    """NYSE close within the collector's verified calendar, including early days."""
    us_sessions(session, 1)
    return datetime.combine(session, time(13 if session in EARLY_CLOSES else 16), NEW_YORK)


def _daily_url(day):
    return (ORIGIN + '/v2/aggs/grouped/locale/us/market/stocks/' + day
            + '?adjusted=true&include_otc=false')


def _stamp(value):
    if not isinstance(value, str):
        raise ValueError('Invalid source retrieval timestamp')
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError('Source retrieval timestamp must have an offset')
    return result


def _provenance(value, url):
    if (not isinstance(value, Mapping) or not isinstance(url, str) or value.get('request_url') != url
            or not isinstance(value.get('sha256'), str)
            or not re.fullmatch('[0-9a-f]{64}', value['sha256'])):
        raise ValueError('Invalid source provenance')
    _stamp(value.get('retrieved_at'))
    return {key: value[key] for key in ('request_url', 'sha256', 'retrieved_at')}


def _source_evidence(plan):
    result = {}
    for evidence in plan['source_evidence']:
        name = evidence['name']
        if name in result:
            raise ValueError('Duplicate US source evidence')
        if name == 'ticker-types.json':
            url = TYPE_URL
        elif name in {'day-' + day + '.json' for day in plan['sessions']}:
            url = _daily_url(name[4:-5])
        else:
            match = re.fullmatch(r'tickers-(XNAS|XNYS|XASE)-([0-9]{4})\.json', name)
            if match is None or not 1 <= int(match[2]) <= 100:
                raise ValueError('Unknown US source evidence')
            if int(match[2]) == 1:
                url = ORIGIN + '/v3/reference/tickers?' + urlencode({'market': 'stocks', 'locale': 'us',
                    'exchange': match[1], 'active': 'true', 'date': plan['as_of'], 'limit': 1000,
                    'sort': 'ticker', 'order': 'asc'})
            else:
                url = next_ticker_url(evidence['request_url'])
        result[name] = _provenance(evidence, url)
    required = {'ticker-types.json'} | {'tickers-' + venue + '-0001.json' for venue in EXCHANGES}
    required |= {'day-' + day + '.json' for day in plan['sessions']}
    if not required <= set(result):
        raise ValueError('US source evidence is incomplete')
    return result


def _absence(record, request):
    proof = record.proof
    if (not isinstance(proof, Mapping) or proof.get('schema') != 'us-metadata-absence-v1'
            or proof.get('request_url') != request['url'] or type(proof.get('http_status')) is not int
            or proof['http_status'] != 404 or proof.get('metadata_verified') is not False):
        raise ValueError('Invalid US metadata absence evidence')
    _stamp(proof.get('observed_at'))
    return dict(proof)


def _identity_reasons(candidate, detail):
    reasons = []
    for field, expected, reason in (
        ('type', candidate['provider_type'], 'metadata_type_conflict'),
        ('active', True, 'metadata_active_conflict'), ('market', 'stocks', 'metadata_market_conflict'),
        ('locale', 'us', 'metadata_locale_conflict'),
        ('primary_exchange', candidate['venue'], 'metadata_venue_conflict')):
        if detail.get(field) is not None and detail[field] != expected:
            reasons.append(reason)
    identifiers = candidate.get('provider_identifiers', {})
    figi_fields = ('composite_figi', 'share_class_figi')
    figi_matched = any(
        identifiers.get(f) is not None and detail.get(f) == identifiers.get(f)
        for f in figi_fields
    )
    figi_conflicted = any(
        identifiers.get(f) is not None and detail.get(f) is not None and detail.get(f) != identifiers.get(f)
        for f in figi_fields
    )
    for field, expected in identifiers.items():
        observed = detail.get(field)
        if observed is not None and observed != expected:
            if field == 'cik':
                # CIK leading zeroes are formatting, not a different issuer.
                if observed.isdigit() and expected.isdigit() and int(observed) == int(expected):
                    continue
                # Holding companies / utilities (e.g. CMS, PCG, EP) can report parent vs
                # subsidiary CIKs across Massive endpoints while sharing the same OpenFIGI.
                if figi_matched and not figi_conflicted:
                    continue
            reasons.append('metadata_identifier_conflict')
    return sorted(set(reasons))


METADATA_OVERRIDES_SCHEMA = 'us-metadata-overrides-v1'


def load_us_metadata_overrides(destination, max_as_of):
    """Read optional per-symbol override dates from ``destination/metadata-overrides.json``."""
    path = Path(destination) / 'metadata-overrides.json'
    if not (path.exists() or path.is_symlink()):
        return {}
    raw = strict_json(load_private(path))
    if not isinstance(raw, dict) or raw.get('schema') != METADATA_OVERRIDES_SCHEMA:
        raise ValueError('Invalid US metadata overrides schema')
    mapping = raw.get('as_of_by_symbol')
    if not isinstance(mapping, dict):
        raise ValueError('Invalid US metadata overrides mapping')
    max_date = max_as_of if isinstance(max_as_of, date) else date.fromisoformat(str(max_as_of))
    result = {}
    for symbol, stamp in mapping.items():
        if (not isinstance(symbol, str) or not symbol or len(symbol) > 128
                or symbol in ('.', '..') or any(c.isspace() or not c.isprintable() for c in symbol)
                or not isinstance(stamp, str)):
            raise ValueError('Invalid US metadata override entry')
        parsed = date.fromisoformat(stamp)
        if parsed.isoformat() != stamp or parsed > max_date:
            raise ValueError('US metadata override date exceeds market date')
        result[symbol] = parsed
    return result


def build_us_verification_payload(
    plan,
    daily_sources,
    details_mapping,
    *,
    metadata_as_of=None,
    metadata_as_of_by_symbol=None,
):
    """Return ``payload``, parsed ``snapshot``, workbook ``metadata`` and ``quality``.

    Daily sources are an iterable of verified ``CachedSource`` records. Details
    map candidate symbols to optional CachedSource or MetadataAbsence records.
    Every candidate remains, including empty and unresolved short histories.
    Contradictory identities keep their row with no trusted bars; verified
    current-security listing dates remove pre-listing same-symbol observations.
    """
    requests = {r['symbol']: r for r in requests_for(plan)}
    if metadata_as_of is not None:
        if type(metadata_as_of) is not date or metadata_as_of.isoformat() > plan['as_of']:
            raise ValueError('Metadata evidence date exceeds the market date')
    overrides = {}
    if metadata_as_of_by_symbol is not None:
        if not isinstance(metadata_as_of_by_symbol, Mapping):
            raise ValueError('Invalid per-symbol metadata date mapping')
        for symbol, sym_date in metadata_as_of_by_symbol.items():
            if symbol not in requests:
                raise ValueError('Unknown symbol in US metadata overrides')
            if type(sym_date) is not date or sym_date.isoformat() > plan['as_of']:
                raise ValueError('Metadata override date exceeds the market date')
            overrides[symbol] = sym_date
    for symbol, request in requests.items():
        sym_date = overrides.get(symbol, metadata_as_of)
        if sym_date is not None:
            request['as_of'] = sym_date.isoformat()
            request['url'] = request['url'].split('?date=', 1)[0] + '?date=' + sym_date.isoformat()
    if (plan.get('price_basis_evidence') != 'provider_split_adjusted_cash_dividends_not_adjusted'
            or 'QQQ' in requests or not isinstance(details_mapping, Mapping)
            or set(details_mapping) - set(requests)):
        raise ValueError('Invalid US verification materialization input')
    evidence = _source_evidence(plan)
    timestamps = [_stamp(p['retrieved_at']) for p in evidence.values()]
    sessions = plan['sessions']; calendar = set(sessions)
    candidates = {row['symbol']: row for row in plan['universe']}
    symbols = set(candidates) | {'QQQ'}
    bars = {s: [] for s in symbols}; zeros = {s: [] for s in symbols}; seen = set()
    for record in daily_sources:
        if not isinstance(record, CachedSource) or not isinstance(record.provenance, Mapping):
            raise ValueError('Invalid US daily source')
        url = record.provenance.get('request_url')
        day = next((s for s in sessions if _daily_url(s) == url), None)
        if day is None or day in seen:
            raise ValueError('US daily source is duplicated or outside the declared window')
        provenance = _provenance(record.provenance, _daily_url(day))
        if provenance != evidence['day-' + day + '.json']:
            raise ValueError('US daily evidence differs from the candidate plan')
        validate_daily(record.payload, date.fromisoformat(day))
        if _stamp(provenance['retrieved_at']) < us_session_close(date.fromisoformat(day)):
            raise ValueError('US price was retrieved before its market close')
        seen.add(day)
        for row in record.payload['results']:
            symbol = row['T']
            if symbol not in symbols:
                continue
            if row['c'] == 0:
                zeros[symbol].append(day)
            else:
                bars[symbol].append({'date': day, 'close': str(Decimal(str(row['c']))),
                                     'available_at': provenance['retrieved_at']})
    if seen != calendar:
        raise ValueError('All declared US daily sources are required')
    for symbol in symbols:
        bars[symbol].sort(key=lambda b: b['date']); zeros[symbol].sort()
        expected = candidates.get(symbol, plan['benchmark'])
        positive_dates = {b['date'] for b in bars[symbol]}
        missing = sorted(calendar - positive_dates - set(zeros[symbol]))
        if (len(bars[symbol]) != expected['positive_sessions']
                or missing != expected['missing_bar_sessions']
                or zeros[symbol] != expected['nonpositive_bar_sessions']):
            raise ValueError('US quote coverage differs from the candidate plan')

    universe, series, quality_rows, workbook_metadata, metadata_evidence = [], [], {}, {}, []
    for symbol in sorted(symbols):
        benchmark = symbol == 'QQQ'
        candidate = candidates.get(symbol, {'kind': 'etf', 'name': 'Invesco QQQ Trust', 'venue': 'XNAS'})
        original = bars[symbol]; trusted = original; reasons = []; listed = None; omitted = 0
        status = 'not_downloaded'; detail = {}
        metadata = details_mapping.get(symbol)
        if isinstance(metadata, CachedSource):
            request = requests[symbol]
            provenance = _provenance(metadata.provenance, request['url'])
            validate_payload(metadata.payload, request)
            timestamps.append(_stamp(provenance['retrieved_at']))
            metadata_evidence.append({'symbol': symbol, **provenance})
            detail = metadata.payload['results']; status = 'available'
            reasons.extend(_identity_reasons(candidate, detail))
            if detail.get('list_date') is not None:
                value = detail['list_date']
                if value < sessions[0] or value in calendar:
                    listed = value
                else:
                    reasons.append('listing_date_not_market_session')
            if reasons:
                trusted = []; listed = None
            elif listed is not None:
                trusted = [bar for bar in original if bar['date'] >= listed]
                omitted = len(original) - len(trusted)
        elif isinstance(metadata, MetadataAbsence):
            proof = _absence(metadata, requests[symbol]); status = 'not_found'
            timestamps.append(_stamp(proof['observed_at']))
            metadata_evidence.append({'symbol': symbol, **proof})
            reasons.append('metadata_not_found')
        elif metadata is not None:
            raise ValueError('Invalid US optional metadata record')
        history_start = trusted[0]['date'] if trusted and (listed is None or listed < sessions[0]) else None
        if listed is None:
            reasons.append('listing_date_unverified')
        if not original:
            reasons.append('no_positive_prices')
        expected = candidates.get(symbol, plan['benchmark'])
        if listed is not None and listed >= sessions[0]:
            trusted_dates = {bar['date'] for bar in trusted}
            nonpositive_sessions = [d for d in zeros[symbol] if d >= listed]
            nonpositive_set = set(nonpositive_sessions)
            missing_sessions = [
                s for s in sessions
                if s >= listed and s not in trusted_dates and s not in nonpositive_set
            ]
        else:
            nonpositive_sessions = list(zeros[symbol])
            missing_sessions = list(expected['missing_bar_sessions'])
        if missing_sessions:
            reasons.append('missing_market_session_prices')
        if nonpositive_sessions:
            reasons.append('nonpositive_market_session_prices')
        universe.append({'symbol': symbol, 'kind': candidate['kind'], 'listed_on': listed,
                         'history_start': history_start})
        series.append({'symbol': symbol, 'price_basis': BASIS, 'bars': trusted})
        quality_rows[symbol] = {'metadata_status': status, 'reason_codes': sorted(set(reasons)),
            'listed_on': listed, 'history_start': history_start, 'raw_positive_sessions': len(original),
            'trusted_price_sessions': len(trusted), 'pre_listing_bars_omitted': omitted,
            'untrusted_bars_omitted': len(original) - len(trusted) - omitted,
            'missing_bar_sessions': missing_sessions,
            'nonpositive_bar_sessions': nonpositive_sessions}
        if not benchmark:
            notes = []
            if listed is None: notes.append('上市日尚未核對；首次報價不視為上市日')
            else: notes.append('目前證券上市日：' + listed)
            if status == 'not_found': notes.append('個股詳細資料未取得（404），仍保留股票')
            if any(r.startswith('metadata_') and r.endswith('_conflict') for r in reasons):
                notes.append('來源身分資料不一致，暫不採用行情計算')
            if 'listing_date_not_market_session' in reasons: notes.append('來源上市日不是本期交易日，待核對')
            if omitted: notes.append(f'{omitted} 筆上市前同代碼報價未採用')
            if not original: notes.append('未取得有效收盤價')
            if missing_sessions: notes.append(f'{len(missing_sessions)} 個市場日期缺少報價')
            if nonpositive_sessions: notes.append(f'{len(nonpositive_sessions)} 個日期報價為零，未視為有效價格')
            workbook_metadata[symbol] = {'name': candidate['name'], 'venue': candidate['venue'], 'notes': notes}
            cap = detail.get('market_cap')
            sym_meta_date = overrides.get(symbol, metadata_as_of)
            if (type(cap) in (int, float) and math.isfinite(float(cap)) and cap > 0
                    and not any(r.startswith('metadata_') and r.endswith('_conflict') for r in reasons)):
                meta_day_iso = sym_meta_date.isoformat() if sym_meta_date else plan['as_of']
                trusted_closes = {b['date']: Fraction(b['close']) for b in trusted}
                rolled_cap = None
                if (
                    meta_day_iso < plan['as_of']
                    and meta_day_iso in trusted_closes
                    and plan['as_of'] in trusted_closes
                    and trusted_closes[meta_day_iso] > 0
                    and trusted_closes[plan['as_of']] > 0
                ):
                    try:
                        scaled = float(Fraction(str(cap)) * trusted_closes[plan['as_of']] / trusted_closes[meta_day_iso])
                        if math.isfinite(scaled) and scaled > 0:
                            rolled_cap = scaled
                    except (ValueError, ZeroDivisionError, OverflowError):
                        rolled_cap = None
                if rolled_cap is not None:
                    workbook_metadata[symbol].update({
                        'market_cap': rolled_cap,
                        'market_cap_as_of': plan['as_of'],
                        'market_cap_shares_as_of': meta_day_iso,
                        'market_cap_basis': 'prior-details-cap-scaled-by-adjusted-close-ratio',
                        'market_cap_currency': 'USD',
                        'market_cap_source': 'Massive ticker details (rolled by split-adjusted close)',
                    })
                else:
                    workbook_metadata[symbol].update({
                        'market_cap': float(cap),
                        'market_cap_as_of': meta_day_iso,
                        'market_cap_shares_as_of': meta_day_iso,
                        'market_cap_basis': 'massive-ticker-details',
                        'market_cap_currency': 'USD',
                    })
            if sym_meta_date is not None and sym_meta_date.isoformat() < plan['as_of'] and metadata is not None:
                quality_rows[symbol]['metadata_as_of'] = sym_meta_date.isoformat()
                notes.append('個股身分／市值資料日期：' + sym_meta_date.isoformat())
            elif sym_meta_date is not None and symbol in overrides and metadata is not None:
                quality_rows[symbol]['metadata_as_of'] = sym_meta_date.isoformat()
    cutoff = max(timestamps).isoformat()
    lineage = {'plan_sha256': plan['plan_sha256'], 'metadata_evidence': sorted(metadata_evidence, key=lambda x: x['symbol'])}
    lineage_hash = hashlib.sha256(json.dumps(lineage, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    payload = {'schema_version': UNRESOLVED_SCHEMA, 'snapshot_id': 'us-verification-' + plan['as_of'] + '-' + lineage_hash[:16],
        'is_demo': False, 'price_basis': BASIS, 'rule_version': RULE, 'cutoff': cutoff,
        'markets': [{'market': 'US', 'as_of': plan['as_of'], 'calendar_id': 'nyse-bounded-2025-2028',
            'calendar_version': '2', 'universe_id': 'massive-common-stock-common-adr',
            'universe_version': plan['plan_sha256'],
            'sessions': [{'date': s, 'closed_at': us_session_close(date.fromisoformat(s)).isoformat()} for s in sessions],
            'universe': universe, 'series': series, 'benchmark': 'QQQ',
            'filters': {'rs_threshold': None, 'rs_operator': '>=', 'sma_enabled': False, 'rs_line_mode': None}}]}
    quality = {'full_market_verified': False, 'candidate_count': len(candidates),
        'parent_plan_sha256': plan['plan_sha256'], 'rows': quality_rows,
        'listing_unresolved_symbols': sorted(s for s in candidates if quality_rows[s]['listed_on'] is None),
        'identity_conflict_symbols': sorted(s for s in candidates if any(
            reason.endswith('_conflict') or reason == 'listing_date_not_market_session'
            for reason in quality_rows[s]['reason_codes'])),
        'source_evidence': [{'name': name, **value} for name, value in sorted(evidence.items())],
        'metadata_evidence': sorted(metadata_evidence, key=lambda x: x['symbol']),
        'limitations': ['provider_universe_and_identity_continuity_not_fully_certified',
            'no_alias_stitching_or_missing_price_fill', 'observed_history_start_is_not_an_ipo_date']}
    return {'payload': payload, 'snapshot': parse_snapshot(payload), 'metadata': {'US': workbook_metadata}, 'quality': quality}


def load_us_verification_snapshot(destination):
    """Read all completed raw days plus available private metadata, without writes."""
    destination = Path(destination)
    plan = load_us_source_plan(destination)
    requests = requests_for(plan)
    metadata_destination = destination
    metadata_as_of = None
    prior_path = destination / 'metadata-source.json'
    if prior_path.exists() or prior_path.is_symlink():
        prior = strict_json(load_private(prior_path))
        if not isinstance(prior, dict) or prior.get('schema') != 'us-prior-metadata-source-v1':
            raise ValueError('Invalid prior metadata source')
        metadata_destination = Path(prior['directory'])
        if metadata_destination.is_symlink() or not metadata_destination.is_dir():
            raise ValueError('Prior metadata directory unavailable')
        metadata_as_of = date.fromisoformat(prior['as_of'])
        if metadata_as_of.isoformat() > plan['as_of']:
            raise ValueError('Prior metadata date exceeds source date')
    overrides = load_us_metadata_overrides(destination, plan['as_of'])
    candidate_symbols = {request['symbol'] for request in requests}
    active_overrides = {sym: sym_date for sym, sym_date in overrides.items() if sym in candidate_symbols}
    details = {}
    for request in requests:
        symbol = request['symbol']
        if symbol in active_overrides:
            sym_date = active_overrides[symbol]
            request['as_of'] = sym_date.isoformat()
            request['url'] = request['url'].split('?date=', 1)[0] + '?date=' + sym_date.isoformat()
            source_dir = destination
            require_override = True
        else:
            if metadata_as_of is not None:
                request['as_of'] = metadata_as_of.isoformat()
                request['url'] = request['url'].split('?date=', 1)[0] + '?date=' + metadata_as_of.isoformat()
            source_dir = metadata_destination
            require_override = False
        path = source_dir / request['file']
        absent = path.with_suffix('.absence.json')
        positive_exists = path.exists() or path.is_symlink()
        absent_exists = absent.exists() or absent.is_symlink()
        if positive_exists and absent_exists:
            raise ValueError('Conflicting US metadata evidence')
        if positive_exists:
            payload, provenance = read_cached_response(path, request['url'], lambda p, r=request: validate_payload(p, r))
            details[symbol] = CachedSource(payload, provenance)
        elif absent_exists:
            details[symbol] = MetadataAbsence(strict_json(load_private(absent)))
        elif require_override:
            raise ValueError('Missing US metadata override evidence')

    def daily():
        for day in plan['sessions']:
            payload, provenance = read_cached_response(destination / ('day-' + day + '.json'), _daily_url(day),
                lambda p, d=day: validate_daily(p, date.fromisoformat(d)))
            yield CachedSource(payload, provenance)
    return build_us_verification_payload(
        plan,
        daily(),
        details,
        metadata_as_of=metadata_as_of,
        metadata_as_of_by_symbol=active_overrides or None,
    )
