"""Versioned daily raw-source refresh, preserving immutable prior evidence.

US grouped dates and TW bounded candles use the existing private clients and
validators. Refreshing prices does not certify the declared security universe,
listing identities or Taiwan corporate-action coverage.
"""

from datetime import date, datetime, time as dt_time, timedelta, timezone
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import time
from urllib.parse import quote, urlencode

from .acquisition_io import (
    ProviderHTTPError,
    ProviderRequestError,
    RawClient,
    cache_response,
    load_private,
    read_cached_response,
    save_private_json,
    strict_json,
)
from .extras import (
    copy_matching_tw_extras,
    discover_tw_extra_targets,
    fetch_tw_extras,
    fetch_us_subbrokerage_metadata,
    is_us_etf_dir_complete_for_date,
)
from .tw_daily_batch import _official_get, fetch_tw_daily_batch
from .tw_history_supplement import build_supplement_plan
from .tw_verification_fetch import collect as collect_tw, requests_for as tw_requests
from .us_metadata_fetch import requests_for as us_metadata_requests, validate_payload as validate_us_detail
from .us_verification_adapter import load_us_source_plan
from .us_verification_fetch import EXCHANGES, NEW_YORK, ORIGIN, acquire as acquire_us, us_sessions
from .us_verification_snapshot import (
    METADATA_OVERRIDES_SCHEMA,
    _identity_reasons,
    load_us_metadata_overrides,
    us_session_close,
)
from .tw_verification_snapshot import tw_session_close


US_EOD_RELEASE_TIME = dt_time(20, 15)
MAX_NEW_MISSING_METADATA = 20
TWSE_COMPANIES_URL = 'https://openapi.twse.com.tw/v1/opendata/t187ap03_L'
TPEX_COMPANIES_URL = 'https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O'
_US_DEFER_VALUE_ERRORS = frozenset({
    'Invalid provider response envelope',
    'Invalid adjustment, date or missing benchmark',
})


def us_eod_release_time(session):
    """Return Massive Stocks Basic grouped-daily release boundary in New York time."""
    close = us_session_close(session)
    return max(close, datetime.combine(session, US_EOD_RELEASE_TIME, close.tzinfo))


def latest_available_us_session(now):
    """Return the newest US session past the free-tier EOD release window."""
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError('Current time must have a UTC offset')
    cursor = now.astimezone(us_session_close(date(2026, 11, 13)).tzinfo).date()
    for _ in range(12):
        try:
            if now >= us_eod_release_time(cursor):
                return cursor
        except ValueError:
            pass
        cursor -= timedelta(days=1)
    raise ValueError('No supported available US session')


def taiwan_candidate_date(now):
    """Return a completed weekday candidate; provider index bars establish holidays."""
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError('Current time must have a UTC offset')
    cursor = now.astimezone(tw_session_close(date(2026, 11, 13)).tzinfo).date()
    if cursor.weekday() < 5 and now >= tw_session_close(cursor):
        return cursor
    cursor -= timedelta(days=1)
    while cursor.weekday() > 4:
        cursor -= timedelta(days=1)
    return cursor


def _private_directory(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Daily source directory must not be a symlink')
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise ValueError('Daily source directory must be private')
    return path


def _copy_private(source, target):
    raw = load_private(source)
    if target.exists():
        if load_private(target) != raw:
            raise ValueError('Different evidence already exists in daily source')
        return
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(raw)


@contextmanager
def _source_lock(directory):
    directory = Path(directory)
    fd = os.open(directory/'.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError('Existing market acquisition is already running') from None
        yield


def _prior_days_cover_splits(
    previous: Path,
    sessions,
    split_events: dict,
    *,
    universe_symbols: set[str] | None = None,
) -> tuple[bool, int, int]:
    """Return ``(covered, total_events, matching_events)`` for reusable prior US day files."""
    results = split_events.get('results') or []
    total_events = len(results)
    if split_events.get('next_url'):
        return False, total_events, total_events
    if universe_symbols is not None:
        matched = [event for event in results if event.get('ticker') in universe_symbols]
    else:
        matched = list(results)
    if not matched:
        return True, total_events, 0
    latest_split = max(date.fromisoformat(event['execution_date']) for event in matched)
    for session in sessions:
        path = previous / ('day-' + session.isoformat() + '.json')
        if not path.exists():
            continue
        try:
            record = strict_json(load_private(path))
            retrieved = datetime.fromisoformat(record['retrieved_at']).astimezone(NEW_YORK).date()
        except Exception:
            return False, total_events, len(matched)
        if retrieved < latest_split:
            return False, total_events, len(matched)
    return True, total_events, len(matched)


def _known_us_universe_symbols(previous: Path, *, extra_etf_dir: str | Path | None = None) -> set[str] | None:
    """Return tracked US universe + subbrokerage ETP symbols when manifest exists; None falls back to all splits."""
    if not (previous / 'manifest.json').is_file():
        return None
    try:
        plan = load_us_source_plan(previous)
        symbols = {str(row['symbol']) for row in plan.get('universe') or () if row.get('symbol')}
    except Exception:
        return None
    if not symbols:
        return None
    symbols.add('QQQ')
    from .extras import YUANTA_US_ASSET_KIND_MAP, YUANTA_US_EXCHANGES, _decode_cached_payload
    etf_dirs: list[Path] = []
    if extra_etf_dir:
        etf_dirs.append(Path(extra_etf_dir))
    for mdir in etf_dirs:
        if not mdir.is_dir() or mdir.is_symlink():
            continue
        for pattern in ('tickers-etf-*.json', 'tickers-*.json'):
            for path in sorted(mdir.glob(pattern)):
                try:
                    payload = _decode_cached_payload(path)
                except Exception:
                    continue
                for row in (payload.get('results') or ()) if isinstance(payload, dict) else ():
                    if not isinstance(row, dict) or row.get('active') is False:
                        continue
                    asset_type = str(row.get('type') or '').strip().upper()
                    ex_code = str(row.get('primary_exchange') or '').strip().upper()
                    sym = str(row.get('ticker') or '').strip()
                    if sym and asset_type in YUANTA_US_ASSET_KIND_MAP and ex_code in YUANTA_US_EXCHANGES:
                        symbols.add(sym)
    return symbols


def _save_metadata_overrides(target_dir: Path, as_of_by_symbol: dict[str, str]) -> None:
    if not as_of_by_symbol:
        return
    save_private_json(
        target_dir / 'metadata-overrides.json',
        {
            'schema': METADATA_OVERRIDES_SCHEMA,
            'as_of_by_symbol': {sym: as_of_by_symbol[sym] for sym in sorted(as_of_by_symbol)},
        },
        replace=True,
    )


def _refresh_us_metadata_overrides(
    target_dir: Path,
    key: str,
    *,
    prior_dir: Path | None = None,
    max_new_missing: int = MAX_NEW_MISSING_METADATA,
    transport=None,
    sleep=time.sleep,
    clock=time.time,
) -> dict[str, str]:
    """Refresh per-symbol US ticker details only for cross-day conflicts and bounded new stocks."""
    if not (target_dir / 'manifest.json').is_file() or not (target_dir / 'metadata-source.json').is_file():
        return {}
    plan = load_us_source_plan(target_dir)
    as_of_iso = plan['as_of']
    prior_meta = strict_json(load_private(target_dir / 'metadata-source.json'))
    base_dir = Path(prior_meta['directory'])
    base_as_of = prior_meta['as_of']
    local_overrides = {sym: dt.isoformat() for sym, dt in load_us_metadata_overrides(target_dir, as_of_iso).items()}
    prior_overrides = (
        {sym: dt.isoformat() for sym, dt in load_us_metadata_overrides(prior_dir, as_of_iso).items()}
        if prior_dir is not None and prior_dir.resolve() != target_dir.resolve()
        else {}
    )
    candidates = {row['symbol']: row for row in plan['universe']}
    requests = {r['symbol']: r for r in us_metadata_requests(plan)}

    next_overrides: dict[str, str] = {}
    conflict_queue: list[str] = []
    missing_queue: list[str] = []

    def _inspect_existing(directory: Path, req: dict, sym_as_of: str):
        path = directory / req['file']
        absent = path.with_suffix('.absence.json')
        if path.is_file():
            dated_req = {
                **req,
                'as_of': sym_as_of,
                'url': ORIGIN + '/v3/reference/tickers/' + quote(req['symbol'], safe='') + '?date=' + sym_as_of,
            }
            payload, _ = read_cached_response(path, dated_req['url'], lambda p, r=dated_req: validate_us_detail(p, r))
            return 'detail', path, payload
        if absent.is_file():
            return 'absence', absent, None
        return None, None, None

    for symbol in sorted(candidates):
        req = requests[symbol]
        source_kind = None
        source_path = None
        source_payload = None
        source_as_of = None
        origin_tier = None

        if symbol in local_overrides:
            source_as_of = local_overrides[symbol]
            source_kind, source_path, source_payload = _inspect_existing(target_dir, req, source_as_of)
            origin_tier = 'local'
        if source_kind is None and symbol in prior_overrides and prior_dir is not None:
            source_as_of = prior_overrides[symbol]
            source_kind, source_path, source_payload = _inspect_existing(prior_dir, req, source_as_of)
            origin_tier = 'prior'
        if source_kind is None:
            source_as_of = base_as_of
            source_kind, source_path, source_payload = _inspect_existing(base_dir, req, base_as_of)
            origin_tier = 'base'

        if source_kind == 'detail':
            reasons = _identity_reasons(candidates[symbol], source_payload['results'])
            if not reasons:
                if origin_tier == 'local':
                    next_overrides[symbol] = source_as_of
                elif origin_tier == 'prior' and source_path is not None:
                    _copy_private(source_path, target_dir / source_path.name)
                    next_overrides[symbol] = source_as_of
            elif source_as_of == as_of_iso:
                # Genuine same-day conflict already fetched; keep override without infinite refetch.
                if origin_tier == 'local':
                    next_overrides[symbol] = as_of_iso
                elif origin_tier == 'prior' and source_path is not None:
                    _copy_private(source_path, target_dir / source_path.name)
                    next_overrides[symbol] = as_of_iso
            else:
                conflict_queue.append(symbol)
        elif source_kind == 'absence':
            if origin_tier == 'local':
                next_overrides[symbol] = source_as_of
            elif origin_tier == 'prior' and source_path is not None:
                _copy_private(source_path, target_dir / source_path.name)
                next_overrides[symbol] = source_as_of
        else:
            missing_queue.append(symbol)

    _save_metadata_overrides(target_dir, next_overrides)
    fetch_queue = conflict_queue + missing_queue[:max(0, int(max_new_missing))]
    if not fetch_queue:
        return next_overrides

    client = RawClient(target_dir, key, transport, sleep, clock, provider='Massive')
    for symbol in fetch_queue:
        req = requests[symbol]
        detail_path = target_dir / req['file']
        absent_path = detail_path.with_suffix('.absence.json')
        try:
            cache_response(
                client,
                req['file'],
                req['url'],
                lambda payload, r=req: validate_us_detail(payload, r),
            )
        except ProviderHTTPError as error:
            if error.status_code != 404:
                raise
            if not absent_path.exists():
                save_private_json(absent_path, {
                    'schema': 'us-metadata-absence-v1',
                    'request_url': req['url'],
                    'http_status': 404,
                    'observed_at': datetime.fromtimestamp(clock(), timezone.utc).isoformat(),
                    'metadata_verified': False,
                })
        next_overrides[symbol] = as_of_iso
        _save_metadata_overrides(target_dir, next_overrides)
    return next_overrides


def refresh_us_source(previous, destination, as_of, key, *, transport=None,
                      sleep=time.sleep, clock=time.time, refresh_adjusted_history=False,
                      max_new_missing_metadata=MAX_NEW_MISSING_METADATA,
                      us_etf_dir=None):
    """Refresh dated references/new grouped days while retaining metadata provenance.

    Set refresh_adjusted_history after split/correction evidence, or for a complete
    periodic upstream reconciliation. Old downloaded bytes are never rewritten.
    """
    previous = Path(previous)
    old = strict_json(load_private(previous / 'identity.json'))
    if date.fromisoformat(old['as_of']) > as_of:
        raise ValueError('US daily source cannot move backwards')
    if old['as_of'] == as_of.isoformat() and not refresh_adjusted_history:
        if (previous / 'manifest.json').is_file() and (previous / 'metadata-source.json').is_file():
            _refresh_us_metadata_overrides(
                previous,
                key,
                prior_dir=None,
                max_new_missing=max_new_missing_metadata,
                transport=transport,
                sleep=sleep,
                clock=clock,
            )
        return previous
    sessions = us_sessions(as_of, len(old['sessions']))
    destination = _private_directory(destination)
    identity = {'schema': 'us-raw-verification-v1', 'as_of': as_of.isoformat(),
                'sessions': [day.isoformat() for day in sessions], 'exchanges': list(EXCHANGES),
                'adjusted': True, 'include_otc': False}
    if not (destination/'identity.json').exists():
        save_private_json(destination/'identity.json', identity)
    elif strict_json(load_private(destination/'identity.json')) != identity:
        raise ValueError('Daily US cache has a different identity')
    if (previous/'ticker-types.json').exists():
        _copy_private(previous/'ticker-types.json', destination/'ticker-types.json')
    if (previous/'rate.json').exists() and not (destination/'rate.json').exists():
        _copy_private(previous/'rate.json', destination/'rate.json')
    split_events_total = 0
    split_events_in_universe = 0
    if not refresh_adjusted_history and old['as_of'] != as_of.isoformat():
        # Corporate actions can invalidate every previously adjusted close. A
        # failed or denied split check stops publication rather than assuming none.
        url = 'https://api.massive.com/stocks/v1/splits?' + urlencode({
            'execution_date.gt': old['as_of'], 'execution_date.lte': as_of.isoformat(), 'limit': 5000})
        def validate_splits(payload):
            if (not isinstance(payload, dict) or payload.get('status') != 'OK'
                    or not isinstance(payload.get('results', []), list)):
                raise ValueError('Invalid daily split evidence')
            for event in payload.get('results', []):
                if (not isinstance(event, dict) or not isinstance(event.get('ticker'), str)
                        or not old['as_of'] < event.get('execution_date', '') <= as_of.isoformat()):
                    raise ValueError('Invalid split event date')
            return len(payload.get('results', []))
        split_client = RawClient(destination, key, transport, sleep, clock)
        split_events = cache_response(split_client, 'daily-split-check.json', url, validate_splits)
        universe_symbols = _known_us_universe_symbols(previous, extra_etf_dir=us_etf_dir)
        covered, split_events_total, split_events_in_universe = _prior_days_cover_splits(
            previous, sessions, split_events, universe_symbols=universe_symbols,
        )
        refresh_adjusted_history = not covered
    if not refresh_adjusted_history:
        for session in sessions:
            name = 'day-' + session.isoformat() + '.json'
            if (previous/name).exists():
                _copy_private(previous/name, destination/name)
    # A previous daily refresh may itself refer to the original dated details.
    prior_file = previous/'metadata-source.json'
    metadata_source = (strict_json(load_private(prior_file)) if prior_file.exists() else
                       {'schema': 'us-prior-metadata-source-v1',
                        'directory': str(previous.resolve()), 'as_of': old['as_of']})
    if not (destination/'metadata-source.json').exists():
        save_private_json(destination/'metadata-source.json', metadata_source)
    acquire_us(destination, as_of, key, count=len(sessions), transport=transport, sleep=sleep, clock=clock)
    overrides = _refresh_us_metadata_overrides(
        destination,
        key,
        prior_dir=previous,
        max_new_missing=max_new_missing_metadata,
        transport=transport,
        sleep=sleep,
        clock=clock,
    )
    save_private_json(destination/'daily-sync-quality.json', {
        'schema': 'daily-source-quality-v1', 'as_of': as_of.isoformat(),
        'universe_as_of': as_of.isoformat(), 'metadata_as_of': metadata_source['as_of'],
        'metadata_overrides_count': len(overrides),
        'split_events_total': split_events_total,
        'split_events_in_universe': split_events_in_universe,
        'adjusted_history_refreshed': bool(refresh_adjusted_history),
        'full_market_verified': False,
        'limitations': ['prior_dated_identity_metadata_explicitly_retained',
                       'historical_corrections_require_periodic_upstream_reconciliation']}, replace=True)
    return destination


def _index_validator(payload, start, end):
    if not isinstance(payload, dict) or payload.get('symbol') != 'IX0001' or not isinstance(payload.get('data'), list):
        raise ValueError('Invalid Taiwan daily calendar source')
    previous = None
    for row in payload['data']:
        day = date.fromisoformat(row['date'])
        if not start <= day <= end or previous is not None and day <= previous:
            raise ValueError('Invalid Taiwan index date sequence')
        if type(row.get('close')) not in (int, float) or row['close'] <= 0:
            raise ValueError('Invalid Taiwan index close')
        previous = day
    return len(payload['data'])


def _fingerprint_plan(plan):
    body = {key: value for key, value in plan.items() if key != 'plan_sha256'}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def _tw_base_prices_complete(old_prices: Path, base_plan: dict) -> bool:
    """Verify every chunk in ``base_plan`` is cached as a valid record or explicit absence file."""
    if old_prices.is_symlink() or not old_prices.is_dir():
        return False
    try:
        entries = set(os.listdir(old_prices))
        reqs = tw_requests(base_plan, 'prices')
    except (OSError, ValueError):
        return False
    if not reqs:
        return False
    sample_file = None
    for req in reqs:
        fname = req['file']
        abs_name = Path(fname).with_suffix('.absence.json').name
        has_pos = fname in entries
        has_abs = abs_name in entries
        if has_pos and has_abs:
            return False
        if not has_pos and not has_abs:
            return False
        if has_pos and sample_file is None:
            sample_file = old_prices / fname
    if sample_file is not None:
        try:
            rec = strict_json(load_private(sample_file))
        except ValueError:
            return False
        if not isinstance(rec, dict) or not isinstance(rec.get('raw_base64'), str) or 'sha256' not in rec:
            return False
    return True


def _write_tw_source_bundle(
    src: Path,
    old_source: Path,
    plan: dict,
    parts: list,
    *,
    base_plan: dict | None = None,
    part_retrieved_at: list[str] | None = None,
) -> None:
    """Write updated TW plan, preserved exchange company files, TAIEX parts, and manifest."""
    for name in (
        'stock-info.json',
        'twse-companies.json',
        'tpex-companies.json',
        'tib-list.json',
        'history-supplement-plan.json',
        'trading-dates.json',
    ):
        if (old_source / name).exists():
            _copy_private(old_source / name, src / name)
    if base_plan is not None:
        save_private_json(src / 'base-plan.json', base_plan, replace=True)
    save_private_json(src / 'plan.json', plan, replace=True)
    manifest = {'full_market_verified': False, 'records': []}
    for index, payload in enumerate(parts):
        label = ('taiex-first', 'taiex-second')[index] if index < 2 else f'taiex-part-{index:04d}'
        save_private_json(src / (label + '.json'), payload, replace=True)
        raw = load_private(src / (label + '.json'))
        record = {
            'request': label,
            'sha256': hashlib.sha256(raw).hexdigest(),
            'provider': 'Fugle',
            'rows': len(payload['data']),
        }
        if part_retrieved_at and index < len(part_retrieved_at) and part_retrieved_at[index]:
            record['retrieved_at'] = part_retrieved_at[index]
        manifest['records'].append(record)
    save_private_json(src / 'manifest.json', manifest, replace=True)


def _known_delisted_tw_symbols(daily_dir: Path, *, min_consecutive_404: int = 2) -> set[str]:
    """Identify symbols returning fugle_404 across at least ``min_consecutive_404`` recent daily batches."""
    if not daily_dir.is_dir() or daily_dir.is_symlink() or min_consecutive_404 < 1:
        return set()
    files = sorted(p for p in daily_dir.glob('day-*.json') if p.is_file() and not p.is_symlink())
    if len(files) < min_consecutive_404:
        return set()
    recent = files[-min_consecutive_404:]
    counts: dict[str, int] = {}
    for path in recent:
        try:
            doc = strict_json(load_private(path))
        except (OSError, ValueError):
            continue
        bars = doc.get('bars') if isinstance(doc, dict) else None
        if not isinstance(bars, dict):
            continue
        for sym, bar in bars.items():
            if isinstance(bar, dict) and bar.get('status') == 'fugle_404':
                counts[sym] = counts.get(sym, 0) + 1
    return {sym for sym, cnt in counts.items() if cnt >= min_consecutive_404}


def _write_tw_daily_quality(destination: Path, as_of: str, plan: dict, *, capital_watch=None) -> None:
    as_of_day = date.fromisoformat(as_of)
    universe_as_of = str(plan['universe_evidence_as_of'])
    cap_as_of = str(plan['capital_actions_evidence_as_of'])
    try:
        universe_lag = max(0, (as_of_day - date.fromisoformat(universe_as_of)).days)
    except ValueError:
        universe_lag = 0
    try:
        cap_lag = max(0, (as_of_day - date.fromisoformat(cap_as_of)).days)
    except ValueError:
        cap_lag = 0
    save_private_json(destination / 'daily-sync-quality.json', {
        'schema': 'daily-source-quality-v1',
        'as_of': as_of,
        'universe_as_of': universe_as_of,
        'universe_lag_days': universe_lag,
        'stale_universe': universe_lag > 30,
        'capital_actions_evidence_as_of': cap_as_of,
        'capital_actions_lag_days': cap_lag,
        'stale_capital_actions': cap_lag > 14,
        **({'capital_event_watch': capital_watch} if capital_watch is not None else {}),
        'full_market_verified': False,
        'limitations': [
            'declared_universe_retained_pending_current_exchange_reconciliation',
            'corporate_action_files_must_cover_new_sessions_before_full_market_certification',
        ],
    }, replace=True)


def _refresh_tw_company_profiles(src: Path, *, transport=None) -> dict[str, bool]:
    """Best-effort refresh of free TWSE/TPEx company share-count profiles without blocking prices."""
    updated = {'twse-companies.json': False, 'tpex-companies.json': False}
    for filename, url, req_key in (
        ('twse-companies.json', TWSE_COMPANIES_URL, '公司代號'),
        ('tpex-companies.json', TPEX_COMPANIES_URL, 'SecuritiesCompanyCode'),
    ):
        try:
            raw = _official_get(url, transport=transport)
            rows = strict_json(raw)
            if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
                continue
            if not any(r.get(req_key) for r in rows):
                continue
            save_private_json(src / filename, rows, replace=True)
            updated[filename] = True
        except (ValueError, OSError, ProviderHTTPError, ProviderRequestError):
            continue
    return updated


def _refresh_tw_event_watch(old_source, source_evidence, end, transport):
    from .tw_event_audit import check_capital_events

    prior = {}
    try:
        quality = strict_json(load_private(old_source.parent / 'daily-sync-quality.json'))
        prior = quality.get('capital_event_watch') or {}
    except (OSError, TypeError, ValueError, AttributeError):
        pass
    start = (date.fromisoformat(source_evidence) + timedelta(days=1)).isoformat()
    return check_capital_events(start, end, prior, transport=transport)


def refresh_tw_source(sources, destination, candidate, key, *, transport=None,
                      sleep=time.sleep, clock=time.time, refresh_company_profiles: bool = True,
                      refresh_event_watch: bool = False):
    """Extend the declared Taiwan list via 3-table daily batches over an immutable Fugle base."""
    old_source = Path(sources['tw_source_dir'])
    old_prices = Path(sources['tw_prices_dir'])
    old = strict_json(load_private(old_source / 'plan.json'))
    if date.fromisoformat(old['as_of']) >= candidate:
        if refresh_event_watch and candidate.isoformat() == old['as_of'] and (old_source.parent / 'daily-sync-quality.json').is_file():
            evidence = old.get('capital_actions_evidence_as_of', old['as_of'])
            watch = _refresh_tw_event_watch(old_source, evidence, old['as_of'], transport)
            _write_tw_daily_quality(old_source.parent, old['as_of'], {
                'universe_evidence_as_of': old.get('universe_evidence_as_of', old['as_of']),
                'capital_actions_evidence_as_of': evidence,
            }, capital_watch=watch)
        return dict(sources)
    destination = _private_directory(destination)
    # Pending/holiday responses remain immutable evidence; later retries must be
    # able to observe a newly published daily close.
    index_cache = _private_directory(destination / 'index' / str(int(clock())))
    client = RawClient(index_cache, key, transport, sleep, clock, provider='Fugle')
    start = date.fromisoformat(old['calendar'][0])
    parts = []
    part_retrieved_at = []
    rows = []
    while start <= candidate:
        end = min(start + timedelta(days=299), candidate)
        url = 'https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/IX0001?' + urlencode({
            'from': start.isoformat(), 'to': end.isoformat(), 'timeframe': 'D',
            'adjusted': 'false', 'sort': 'asc', 'fields': 'open,high,low,close,volume,change'})
        name = 'index-' + str(len(parts)) + '.json'
        payload = cache_response(client, name, url, lambda p, s=start, e=end: _index_validator(p, s, e))
        rec_meta = strict_json(load_private(index_cache / name))
        part_retrieved_at.append(
            rec_meta.get('retrieved_at')
            if isinstance(rec_meta, dict) and isinstance(rec_meta.get('retrieved_at'), str)
            else datetime.fromtimestamp(clock(), timezone.utc).isoformat()
        )
        parts.append(payload)
        rows.extend(payload['data'])
        start = end + timedelta(days=1)
    calendar = [row['date'] for row in rows]
    if not calendar or calendar != sorted(set(calendar)) or not set(old['calendar']) <= set(calendar):
        raise ValueError('Refreshed Taiwan index does not cover the prior calendar')
    as_of = calendar[-1]
    if as_of <= old['as_of']:
        return dict(sources)  # holiday or provider has not published a new close yet

    plan = {
        **old,
        'as_of': as_of,
        'calendar': calendar,
        'universe_evidence_as_of': old.get('universe_evidence_as_of', old['as_of']),
        'capital_actions_evidence_as_of': old.get('capital_actions_evidence_as_of', old['as_of']),
    }
    plan['plan_sha256'] = _fingerprint_plan(plan)

    def write_quality():
        watch = _refresh_tw_event_watch(old_source, plan['capital_actions_evidence_as_of'], as_of, transport) if refresh_event_watch else None
        _write_tw_daily_quality(destination, as_of, plan, capital_watch=watch)

    base_plan = (
        strict_json(load_private(old_source / 'base-plan.json'))
        if (old_source / 'base-plan.json').exists()
        else old
    )

    if _tw_base_prices_complete(old_prices, base_plan):
        src = _private_directory(destination / 'source')
        daily = _private_directory(destination / 'daily')
        old_daily = Path(sources['tw_daily_dir']) if sources.get('tw_daily_dir') else None
        base_as_of = str(base_plan['as_of'])
        if old_daily is not None and old_daily.is_dir() and not old_daily.is_symlink():
            for existing in sorted(old_daily.glob('day-*.json')):
                day_iso = existing.stem[4:]
                if base_as_of < day_iso <= old['as_of']:
                    _copy_private(existing, daily / existing.name)

        expected_symbols = {row['symbol'] for row in plan['universe']}
        if (old_source / 'twse-companies.json').exists() or (old_source / 'tpex-companies.json').exists():
            expected_symbols.update(
                discover_tw_extra_targets(old_source, events_dir=sources.get('tw_events_dir'))
            )

        known_delisted = _known_delisted_tw_symbols(daily)
        new_sessions = [d for d in calendar if old['as_of'] < d <= as_of]
        for mid_day in new_sessions[:-1]:
            if not (daily / f'day-{mid_day}.json').exists():
                fetch_tw_daily_batch(
                    date.fromisoformat(mid_day),
                    expected_symbols,
                    key,
                    daily,
                    transport=transport,
                    sleep=sleep,
                    clock=clock,
                    allow_fugle_only=True,
                    known_delisted=known_delisted,
                )
        fetch_tw_daily_batch(
            date.fromisoformat(as_of),
            expected_symbols,
            key,
            daily,
            transport=transport,
            sleep=sleep,
            clock=clock,
            known_delisted=known_delisted,
        )
        _write_tw_source_bundle(src, old_source, plan, parts, base_plan=base_plan, part_retrieved_at=part_retrieved_at)
        if refresh_company_profiles:
            _refresh_tw_company_profiles(src, transport=transport)
        write_quality()
        return {**sources, 'tw_source_dir': str(src), 'tw_daily_dir': str(daily)}

    src = _private_directory(destination / 'source')
    prices = _private_directory(destination / 'prices')
    _write_tw_source_bundle(src, old_source, plan, parts, part_retrieved_at=part_retrieved_at)
    if refresh_company_profiles:
        _refresh_tw_company_profiles(src, transport=transport)
    old_by_url = {request['url']: request for request in tw_requests(old, 'prices')}
    for request in tw_requests(plan, 'prices'):
        previous = old_by_url.get(request['url'])
        if previous is not None:
            for suffix in ('.json', '.absence.json'):
                old_path = (old_prices / previous['file']).with_suffix(suffix)
                if old_path.exists():
                    _copy_private(old_path, (prices / request['file']).with_suffix(suffix))
    if not (prices / 'identity.json').exists():
        save_private_json(prices / 'identity.json', {'schema': 'tw-raw-collection-v1', 'mode': 'prices',
                                                    'plan_sha256': plan['plan_sha256']})
    collect_tw(prices, plan, 'prices', key, transport=transport, sleep=sleep, clock=clock)
    updated = {**sources, 'tw_source_dir': str(src), 'tw_prices_dir': str(prices)}
    updated.pop('tw_daily_dir', None)
    supplement = build_supplement_plan(plan)
    if supplement is not None:
        save_private_json(src / 'history-supplement-plan.json', supplement, replace=True)
        supplemental = _private_directory(destination / 'supplement')
        old_supp_dir = Path(sources['tw_supplement_dir']) if sources.get('tw_supplement_dir') else None
        old_supp_plan = (strict_json(load_private(old_source / 'history-supplement-plan.json'))
                         if (old_source / 'history-supplement-plan.json').exists() else None)
        if old_supp_dir is not None and old_supp_dir.is_dir() and isinstance(old_supp_plan, dict):
            old_supp_by_url = {req['url']: req for req in tw_requests(old_supp_plan, 'prices')}
            for req in tw_requests(supplement, 'prices'):
                prev_req = old_supp_by_url.get(req['url'])
                if prev_req is not None:
                    for suffix in ('.json', '.absence.json'):
                        old_path = (old_supp_dir / prev_req['file']).with_suffix(suffix)
                        if old_path.exists():
                            _copy_private(old_path, (supplemental / req['file']).with_suffix(suffix))
        # Transfer histories use their explicit plan, never venue-admission-as-IPO.
        if not (supplemental / 'identity.json').exists():
            save_private_json(supplemental / 'identity.json', {'schema': 'tw-raw-collection-v1', 'mode': 'prices',
                                                              'plan_sha256': supplement['plan_sha256']})
        collect_tw(supplemental, supplement, 'prices', key, transport=transport, sleep=sleep, clock=clock)
        updated['tw_supplement_dir'] = str(supplemental)
    else:
        updated.pop('tw_supplement_dir', None)
    write_quality()
    return updated


def refresh_daily_sources(config, *, now=None, transport=None, sleep=time.sleep, clock=time.time):
    """Advance private raw sources, saving the new paths only after both steps finish."""
    now = now or datetime.now().astimezone()
    keys_path = config.get('market_data_credentials')
    if not keys_path:
        raise ValueError('Daily market-data credentials are not configured')
    keys = strict_json(load_private(keys_path))
    if not isinstance(keys, dict):
        raise ValueError('Invalid market-data configuration')
    state = _private_directory(config['state_dir'])
    root = _private_directory(config.get('sync_root', state / 'sources'))
    pointer = state / 'current-sources.json'
    sources = (strict_json(load_private(pointer))['sources'] if pointer.exists() else dict(config['sources']))
    us_date = latest_available_us_session(now)
    us_name = 'US-' + us_date.isoformat()
    reconcile = bool(config.get('refresh_adjusted_history', False))
    if reconcile:
        us_name += '-reconcile-' + now.strftime('%Y%m%dT%H%M%S%f')
    previous_us = Path(sources['us_dir'])
    prev_us_etf_dir = sources.get("us_etf_dir")
    prior_us_valid = False
    if not reconcile:
        try:
            prior_identity = strict_json(load_private(previous_us / 'identity.json'))
            prior_us_valid = (
                isinstance(prior_identity, dict)
                and prior_identity.get('schema') == 'us-raw-verification-v1'
                and date.fromisoformat(prior_identity['as_of']) <= us_date
            )
        except (OSError, ValueError, KeyError, TypeError):
            prior_us_valid = False
    try:
        with _source_lock(previous_us):
            try:
                us_path = refresh_us_source(previous_us, root / us_name, us_date,
                                            keys['MASSIVE_API_KEY'], transport=transport, sleep=sleep, clock=clock,
                                            refresh_adjusted_history=reconcile, us_etf_dir=prev_us_etf_dir)
            finally:
                rate = root / us_name / 'rate.json'
                if rate.exists():
                    save_private_json(previous_us / 'rate.json', strict_json(load_private(rate)), replace=True)
        next_us_etf_dir = prev_us_etf_dir
        if prev_us_etf_dir:
            us_iso = us_date.isoformat()
            candidate_etf_dir = root / f"US-ETF-{us_iso}"
            if is_us_etf_dir_complete_for_date(prev_us_etf_dir, us_iso):
                pass
            elif is_us_etf_dir_complete_for_date(candidate_etf_dir, us_iso):
                next_us_etf_dir = str(candidate_etf_dir)
            else:
                us_etf_dest = _private_directory(candidate_etf_dir)
                fetch_us_subbrokerage_metadata(
                    us_etf_dest,
                    keys["MASSIVE_API_KEY"],
                    as_of=us_iso,
                    transport=transport,
                    sleep=sleep,
                    clock=clock,
                )
                next_us_etf_dir = str(us_etf_dest)
        sources['us_dir'] = str(us_path)
        if prev_us_etf_dir:
            sources["us_etf_dir"] = next_us_etf_dir
    except Exception as exc:
        if prior_us_valid and (
            isinstance(exc, (ProviderHTTPError, ProviderRequestError))
            or (isinstance(exc, ValueError) and str(exc) in _US_DEFER_VALUE_ERRORS)
        ):
            sources['us_dir'] = str(previous_us)
            if prev_us_etf_dir:
                sources["us_etf_dir"] = prev_us_etf_dir
        else:
            raise
    prev_tw_source = sources['tw_source_dir']
    prev_tw_prices = sources['tw_prices_dir']
    with _source_lock(sources['tw_prices_dir']):
        sources = refresh_tw_source(sources, root / ('TW-' + taiwan_candidate_date(now).isoformat()),
                                    taiwan_candidate_date(now), keys['FUGLE_API_KEY'],
                                    transport=transport, sleep=sleep, clock=clock,
                                    refresh_event_watch=True)
    fast_tw_daily = (
        bool(sources.get('tw_daily_dir'))
        and sources['tw_prices_dir'] == prev_tw_prices
        and sources['tw_source_dir'] != prev_tw_source
    )
    if sources.get('tw_extras_dir') and sources['tw_source_dir'] != prev_tw_source and not fast_tw_daily:
        new_tw_plan = strict_json(load_private(Path(sources['tw_source_dir']) / 'plan.json'))
        old_extras = Path(sources['tw_extras_dir'])
        new_extras = _private_directory(root / ('TW-EXTRAS-' + new_tw_plan['as_of']))
        copy_matching_tw_extras(
            old_extras,
            new_extras,
            sources['tw_source_dir'],
            events_dir=sources.get('tw_events_dir'),
        )
        fetch_tw_extras(
            new_extras,
            sources['tw_source_dir'],
            keys['FUGLE_API_KEY'],
            events_dir=sources.get('tw_events_dir'),
            include_taiex=False,
            transport=transport,
            sleep=sleep,
            clock=clock,
        )
        sources['tw_extras_dir'] = str(new_extras)
    save_private_json(pointer, {'schema': 'daily-current-sources-v1', 'sources': sources,
                                'refreshed_at': now.isoformat()}, replace=True)
    return sources
