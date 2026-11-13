"""Plan additional raw quotes before recent Taiwan venue admission dates.

Admission to a current venue does not establish a stock's original IPO date.
This module selects candidates needing earlier quote evidence; it does not
change listing metadata, infer IPO dates or attest to source completeness.
"""

from copy import deepcopy
from datetime import date
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import time

from .acquisition_io import load_private, strict_json
from .tw_verification_fetch import collect, requests_for


def build_supplement_plan(original_plan):
    """Return an independent, checksummed v2 price plan, or None if unneeded.

    Input is a valid v1 candidate plan. Candidates admitted after the first
    declared session are selected without a count cap. Their metadata remains
    exact; ``history_query_from`` explicitly requests the full declared calendar.
    The v2 parent fingerprint binds this evidence to the untouched original
    plan. Collect it in a separate destination with the normal price collector.
    """
    if not isinstance(original_plan, dict) or original_plan.get('schema') != 'tw-source-candidate-plan-v1':
        raise ValueError('Supplement requires an original Taiwan v1 source plan')
    requests_for(original_plan, 'prices')
    start = date.fromisoformat(original_plan['calendar'][0])
    selected = [deepcopy(stock) for stock in original_plan['universe']
                if date.fromisoformat(stock['listed_on']) > start]
    if not selected:
        return None
    result = deepcopy(original_plan)
    result.pop('plan_sha256')
    result.update(schema='tw-source-candidate-plan-v2',
                  parent_plan_sha256=original_plan['plan_sha256'],
                  universe=sorted(selected, key=lambda stock: stock['symbol']))
    for stock in result['universe']:
        stock['history_query_from'] = start.isoformat()
    result['plan_sha256'] = hashlib.sha256(
        json.dumps(result, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()
    return result


def _separate_destination(destination, primary):
    try:
        if destination.is_symlink():
            raise ValueError
        target = destination.resolve()
        source = primary.resolve()
        if target.is_relative_to(source) or source.is_relative_to(target):
            raise ValueError
    except (OSError, RuntimeError, ValueError):
        raise ValueError('Supplement destination must be separate from its primary job') from None


def collect_after_primary(destination, supplement_plan, primary_plan, primary_directory, key,
                          *, collector=collect, sleep=time.sleep, wait=True):
    """Queue a price supplement behind its completed original price collector.

    The original job lock is held throughout validation, the 1.1-second provider
    interval and the supplement collector. A failed or incomplete primary stops
    the queue without a request. ``wait=False`` fails immediately if it is busy.
    Injectable collector and sleep functions support offline behavior tests.
    """
    requests_for(supplement_plan, 'prices')
    expected = build_supplement_plan(primary_plan)
    if expected is None or supplement_plan != expected:
        raise ValueError('Supplement does not match its primary plan')
    primary_requests = requests_for(primary_plan, 'prices')
    if type(wait) is not bool:
        raise ValueError('Invalid primary queue wait option')
    primary = Path(primary_directory)
    destination = Path(destination)
    _separate_destination(destination, primary)
    try:
        info = primary.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError('Primary collection directory must be private')
        fd = os.open(primary / '.lock', os.O_RDWR | os.O_NOFOLLOW)
    except OSError:
        raise ValueError('Primary collection lock is unavailable') from None
    with os.fdopen(fd, 'a') as lock:
        info = os.fstat(lock.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError('Primary collection lock must be private')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            raise ValueError('Primary collection is still running') from None
        except OSError:
            raise ValueError('Primary collection lock is unavailable') from None
        identity = strict_json(load_private(primary / 'identity.json'))
        if identity != {'schema': 'tw-raw-collection-v1', 'mode': 'prices',
                        'plan_sha256': primary_plan['plan_sha256']}:
            raise ValueError('Primary collection identity does not match')
        manifest = strict_json(load_private(primary / 'manifest.json'))
        if (not isinstance(manifest, dict) or manifest.get('status') != 'raw_acquisition_complete'
                or manifest.get('mode') != 'prices' or manifest.get('as_of') != primary_plan['as_of']
                or type(manifest.get('candidate_stocks')) is not int
                or manifest['candidate_stocks'] != len(primary_plan['universe'])
                or manifest.get('full_market_verified') is not False
                or any(type(manifest.get(field)) is not int or manifest[field] != len(primary_requests)
                       for field in ('requested_requests', 'completed_requests'))):
            raise ValueError('Primary collection is not complete')
        _separate_destination(destination, primary)
        sleep(1.1)
        return collector(destination, supplement_plan, 'prices', key)


def main():
    """Run a private sequential queue; diagnostics contain only safe metadata."""
    import argparse

    parser = argparse.ArgumentParser(description='Queue Taiwan pre-admission price evidence')
    parser.add_argument('--primary-plan', required=True, type=Path)
    parser.add_argument('--primary-directory', required=True, type=Path)
    parser.add_argument('--plan', required=True, type=Path)
    parser.add_argument('--destination', required=True, type=Path)
    parser.add_argument('--key-file', required=True, type=Path)
    parser.add_argument('--no-wait', action='store_true')
    args = parser.parse_args()
    try:
        print('{"status":"waiting_for_primary"}', flush=True)
        primary_plan = strict_json(load_private(args.primary_plan))
        supplement_plan = strict_json(load_private(args.plan))
        key = strict_json(load_private(args.key_file))['FUGLE_API_KEY']
        result = collect_after_primary(args.destination, supplement_plan, primary_plan,
                                       args.primary_directory, key, wait=not args.no_wait)
        print(json.dumps({field: result[field] for field in (
            'status', 'completed_requests', 'requested_requests', 'full_market_verified'
        )}), flush=True)
    except Exception:
        print('{"status":"incomplete","error_code":"supplement_not_completed"}', flush=True)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
