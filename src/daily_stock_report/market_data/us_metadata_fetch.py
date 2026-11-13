"""Private US ticker-detail evidence, sharing the original bulk job's rate/lock.

Details are raw evidence: a type conflict is retained, missing listing dates stay
unknown, and a 404 does not prove an IPO, delisting or absence of prior history.
This module does not resolve identities, adjust prices, rank stocks or send mail.
"""

from contextlib import contextmanager
from datetime import date, datetime, timezone
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import time
from urllib.parse import quote

from .acquisition_io import (
    ProviderHTTPError, RawClient, cache_response, load_private, save_private_json, strict_json,
)
from .us_verification_adapter import load_us_source_plan
from .us_verification_fetch import EXCHANGES, ORIGIN, us_sessions


def _date(value):
    if not isinstance(value, str):
        raise ValueError('Invalid metadata date')
    result = date.fromisoformat(value)
    if result.isoformat() != value:
        raise ValueError('Invalid metadata date')
    return result


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def requests_for(plan):
    """Return every candidate's safe details request, ordered by coverage risk.

    Accept only a fingerprinted, fully acquired declared US source plan. No
    symbol is removed: zero-positive-quote candidates come first, then gaps,
    then the remaining candidates, with symbol as the deterministic tie-breaker.
    ``max_new`` in ``collect`` can bound execution independently of this queue.
    """
    try:
        if not isinstance(plan, dict):
            raise ValueError
        body = {k: v for k, v in plan.items() if k != 'plan_sha256'}
        if (plan.get('schema') != 'us-source-candidate-plan-v1'
                or _digest(body) != plan['plan_sha256']
                or plan['raw_acquisition_complete'] is not True
                or plan['reference_complete'] is not True
                or plan['full_market_verified'] is not False
                or plan['exchanges'] != list(EXCHANGES)
                or plan['not_acquired_sessions'] != []
                or plan['pending_reference_exchanges'] != []):
            raise ValueError
        as_of = _date(plan['as_of'])
        sessions = plan['sessions']
        if (not isinstance(sessions, list) or not sessions
                or sessions != [d.isoformat() for d in us_sessions(as_of, len(sessions))]
                or plan['acquired_sessions'] != sessions
                or not isinstance(plan['universe'], list) or not plan['universe']
                or type(plan['counts']['candidates']) is not int
                or plan['counts']['candidates'] != len(plan['universe'])):
            raise ValueError
        seen, queued = set(), []
        for row in plan['universe']:
            symbol, code, kind, venue = (row[k] for k in ('symbol', 'provider_type', 'kind', 'venue'))
            if (not isinstance(symbol, str) or not symbol or len(symbol) > 128
                    or symbol in ('.', '..') or any(c.isspace() or not c.isprintable() for c in symbol)
                    or symbol in seen or (code, kind) not in (('CS', 'common_stock'), ('ADRC', 'adr'))
                    or venue not in EXCHANGES):
                raise ValueError
            seen.add(symbol)
            positive = row['positive_sessions']
            missing, nonpositive = row['missing_bar_sessions'], row['nonpositive_bar_sessions']
            if (type(positive) is not int or not 0 <= positive <= len(sessions)
                    or type(row['needs_gap_review']) is not bool
                    or not isinstance(missing, list) or not isinstance(nonpositive, list)
                    or any(not isinstance(s, str) for s in missing + nonpositive)
                    or missing != sorted(set(missing)) or nonpositive != sorted(set(nonpositive))
                    or not set(missing + nonpositive) <= set(sessions)
                    or set(missing) & set(nonpositive)
                    or positive + len(missing) + len(nonpositive) != len(sessions)
                    or row['needs_gap_review'] != bool(missing or nonpositive)):
                raise ValueError
            priority = 0 if positive == 0 else 1 if row['needs_gap_review'] else 2
            request = {'symbol': symbol, 'as_of': as_of.isoformat(), 'provider_type': code,
                'kind': kind, 'venue': venue,
                'url': ORIGIN + '/v3/reference/tickers/' + quote(symbol, safe='') + '?date=' + as_of.isoformat(),
                'file': 'details-' + hashlib.sha256(symbol.encode()).hexdigest() + '.json'}
            queued.append((priority, symbol, request))
        return [request for _, _, request in sorted(queued)]
    except (ValueError, KeyError, TypeError, OverflowError, UnicodeError):
        raise ValueError('Invalid complete US metadata source plan') from None


def _finite(value, depth=0):
    if depth > 64:
        raise ValueError
    if isinstance(value, dict):
        for item in value.values():
            _finite(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _finite(item, depth + 1)
    elif type(value) in (int, float) and not math.isfinite(value):
        raise ValueError


def _identifier(value, limit=256):
    return (isinstance(value, str) and 0 < len(value) <= limit
            and not any(c.isspace() or not c.isprintable() for c in value))


def validate_payload(payload, request):
    """Validate raw details, preserving well-formed conflicting classifications.

    Missing/null type, listing date and identifiers remain unknown. Actual type
    is not forced to the candidate plan's type: a discrepancy is evidence for
    downstream identity review. No returned field itself certifies continuity.
    """
    try:
        if not isinstance(payload, dict) or payload.get('status') != 'OK':
            raise ValueError
        result = payload.get('results')
        if not isinstance(result, dict) or result.get('ticker') != request['symbol']:
            raise ValueError
        _finite(payload)
        if result.get('type') is not None and not _identifier(result['type'], 64):
            raise ValueError
        listed = result.get('list_date')
        if listed is not None and _date(listed) > _date(request['as_of']):
            raise ValueError
        for field in ('cik', 'composite_figi', 'share_class_figi'):
            if result.get(field) is not None and not _identifier(result[field]):
                raise ValueError
        if 'active' in result and type(result['active']) is not bool:
            raise ValueError
        return 1
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise ValueError('Invalid US ticker details response') from None


def _root(destination):
    destination = Path(destination)
    if destination.is_symlink():
        raise ValueError('US bulk directory must not be a symlink')
    try:
        info = destination.stat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError
    except (OSError, ValueError):
        raise ValueError('US bulk directory must already exist and be private') from None
    return destination


@contextmanager
def _job_lock(destination, *, wait=False):
    fd = os.open(destination / '.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as lock:
        info = os.fstat(lock.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError('US bulk lock must be private')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except OSError:
            raise ValueError('US bulk acquisition or metadata collection is already running') from None
        yield


def _absence(path, request):
    proof = strict_json(load_private(path))
    try:
        if (not isinstance(proof, dict) or proof.get('schema') != 'us-metadata-absence-v1'
                or proof['request_url'] != request['url'] or type(proof['http_status']) is not int
                or proof['http_status'] != 404 or proof['metadata_verified'] is not False
                or not isinstance(proof['observed_at'], str)
                or datetime.fromisoformat(proof['observed_at']).utcoffset() is None):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise ValueError('Invalid US metadata absence evidence') from None


def _collect_locked(destination, plan, key, *, max_new, transport, sleep, clock, progress):
    requests = requests_for(plan)
    expected_parent = {'schema': 'us-raw-verification-v1', 'as_of': plan['as_of'],
        'sessions': plan['sessions'], 'exchanges': list(EXCHANGES), 'adjusted': True, 'include_otc': False}
    if strict_json(load_private(destination / 'identity.json')) != expected_parent:
        raise ValueError('US metadata source does not match this bulk job')
    identity = {'schema': 'us-details-raw-v1', 'parent_plan_sha256': plan['plan_sha256'],
        'as_of': plan['as_of'], 'request_queue_sha256': _digest(requests), 'requested_requests': len(requests)}
    identity_path = destination / 'metadata-identity.json'
    if identity_path.exists() or identity_path.is_symlink():
        if strict_json(load_private(identity_path)) != identity:
            raise ValueError('Existing US metadata collection has a different identity')
    else:
        save_private_json(identity_path, identity)
    client = RawClient(destination, key, transport, sleep, clock, provider='Massive')
    status = {'status': 'incomplete', 'as_of': plan['as_of'], 'candidate_stocks': len(requests),
        'requested_requests': len(requests), 'completed_requests': 0, 'absent_requests': 0,
        'full_market_verified': False}

    def checkpoint():
        save_private_json(destination / 'metadata-manifest.json', status, replace=True)
        if progress is not None:
            progress(dict(status))

    checkpoint()
    new = 0
    try:
        for request in requests:
            path = destination / request['file']
            absent_path = path.with_suffix('.absence.json')
            existing = path.exists() or path.is_symlink()
            absent = absent_path.exists() or absent_path.is_symlink()
            if existing and absent:
                raise ValueError('Conflicting US metadata evidence')
            if absent:
                _absence(absent_path, request)
                status['absent_requests'] += 1
            else:
                if not existing and max_new is not None and new >= max_new:
                    status['status'] = 'checkpoint_incomplete'; checkpoint(); return status
                try:
                    cache_response(client, request['file'], request['url'],
                                   lambda payload: validate_payload(payload, request))
                except ProviderHTTPError as error:
                    if error.status_code != 404:
                        raise
                    save_private_json(absent_path, {'schema': 'us-metadata-absence-v1',
                        'request_url': request['url'], 'http_status': 404,
                        'observed_at': datetime.fromtimestamp(clock(), timezone.utc).isoformat(),
                        'metadata_verified': False})
                    status['absent_requests'] += 1
                if not existing:
                    new += 1
            status['completed_requests'] += 1
            checkpoint()
        status['status'] = 'metadata_acquisition_complete'; checkpoint(); return status
    except BaseException:
        status['status'] = 'incomplete'; status['error_code'] = 'metadata_collection_incomplete'
        checkpoint()
        raise


def collect(destination, plan, key, *, max_new=None, transport=None, sleep=time.sleep,
            clock=time.time, progress=None):
    """Collect resumable raw details under the original bulk lock and rate clock.

    ``max_new`` bounds new cache requests, including 404s; each request retains
    the shared IO's bounded retry policy. Valid existing cache/absence evidence
    is reused without a request. Original bulk identity
    and manifest files are never written. Completion is metadata acquisition,
    always ``full_market_verified=False``.
    """
    requests_for(plan)
    if max_new is not None and (type(max_new) is not int or max_new < 0):
        raise ValueError('Invalid metadata checkpoint budget')
    destination = _root(destination)
    with _job_lock(destination):
        return _collect_locked(destination, plan, key, max_new=max_new, transport=transport,
                               sleep=sleep, clock=clock, progress=progress)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Private resumable US ticker details evidence')
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--key-file', type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--plan', type=Path)
    source.add_argument('--wait-for-raw', action='store_true')
    parser.add_argument('--max-new', type=int)
    args = parser.parse_args()

    def report(status):
        if status['completed_requests'] % 20 == 0 or status['status'] != 'incomplete':
            print(json.dumps(status), flush=True)

    try:
        if args.max_new is not None and args.max_new < 0:
            raise ValueError('Invalid metadata checkpoint budget')
        if args.wait_for_raw:
            destination = _root(args.destination)
            print('{"status":"metadata_waiting_for_raw_lock"}', flush=True)
            with _job_lock(destination, wait=True):
                plan = load_us_source_plan(destination)
                requests_for(plan)
                key = strict_json(load_private(args.key_file))['MASSIVE_API_KEY']
                _collect_locked(destination, plan, key, max_new=args.max_new, transport=None,
                                sleep=time.sleep, clock=time.time, progress=report)
        else:
            plan = strict_json(load_private(args.plan))
            key = strict_json(load_private(args.key_file))['MASSIVE_API_KEY']
            collect(args.destination, plan, key, max_new=args.max_new, progress=report)
    except Exception:
        print('{"status":"incomplete","error_code":"metadata_collection_not_completed"}', flush=True)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
