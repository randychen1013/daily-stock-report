"""Daily acquisition, atomic local website publication and independent notification receipts.

The private configuration contains paths and destination credentials, never frontend data.
An ambiguous delivery is recorded before another run can send the same result again.
"""

from argparse import ArgumentParser
from collections.abc import Mapping
from datetime import date, datetime, timezone
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

from .candles import is_zero_volume_source_bar
from .market_data.acquisition_io import load_private, save_private_json, strict_json, ProviderHTTPError, ProviderRequestError
from .daily_inputs import (
    DailyInputError, inspect_daily_inputs, prepare_cloud_daily_inputs,
    validate_cloud_input_layout,
)
from .notifications.gmail_delivery import load_delivery_credentials, send_gmail_report
from .notifications.gmail_oauth import validate_email_addr
from .notifications.telegram_delivery import deliver_telegram_report
from .verification_runner import run_daily_verification


class DailyUpdateAlreadyRunning(ValueError):
    """Another updater holds the shared daily lock; no new run was started."""


def _acquire_daily_lock(lock):
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EAGAIN):
            raise DailyUpdateAlreadyRunning('Daily update is already running') from None
        raise


_SAFE_PROVIDER_PAYLOAD_ERRORS = frozenset({
    'Invalid provider response envelope',
    'Invalid provider result rows',
    'Invalid provider pagination',
    'Invalid or duplicate provider ticker',
    'Invalid adjustment, date or missing benchmark',
    'Invalid provider price or timestamp',
    'Invalid provider timestamp',
    'Provider date does not match request',
})


def _safe_failure_reason(exc):
    if isinstance(exc, ProviderRequestError):
        return {'reason_code': 'provider_unavailable'}
    if isinstance(exc, ProviderHTTPError):
        return {'reason_code': 'provider_rejected'}
    if isinstance(exc, ValueError) and str(exc) in _SAFE_PROVIDER_PAYLOAD_ERRORS:
        return {'reason_code': 'provider_invalid_payload'}
    if isinstance(exc, DailyInputError):
        return {'reason_code': exc.code, 'role': exc.role}
    return {'reason_code': 'unexpected_failure'}


def _require_ready_inputs(report):
    if report['ready']:
        return
    issue = report['issue_codes'][0]
    raise DailyInputError(issue['code'], issue['role'])


def _prepare_inputs(config, *, refresh):
    preparation = prepare_cloud_daily_inputs(config, refresh=refresh)
    report = inspect_daily_inputs(config, refresh=refresh)
    _require_ready_inputs(report)
    return preparation, report


def _prepare_inputs_command(config, *, refresh):
    validate_cloud_input_layout(config)
    state = _directory(config['state_dir'])
    fd = os.open(state / '.daily.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as lock:
        _acquire_daily_lock(lock)
        preparation, report = _prepare_inputs(config, refresh=refresh)
    return {'schema': 'daily-update-preparation-v1', 'status': 'ready',
            'refresh_enabled': refresh, 'repairs': preparation['repairs'],
            **{key: report[key] for key in (
                'issue_codes', 'source_directories_present', 'source_inputs_ready',
                'market_data_credentials_present', 'market_data_credentials_valid')}}


def _directory(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Daily state directory must not be a symlink')
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not path.is_dir() or path.stat().st_uid != os.getuid():
        raise ValueError('Daily state directory is unavailable')
    return path


def _bundle_metadata(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Website bundle is unavailable')
    try:
        with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as connection:
            if connection.execute('PRAGMA quick_check').fetchone() != ('ok',):
                raise ValueError('Website bundle failed integrity check')
            metadata = dict(connection.execute('SELECT key, value FROM meta'))
            for market in ('TW', 'US'):
                date.fromisoformat(metadata['as_of_' + market])
                if connection.execute('SELECT COUNT(*) FROM stocks WHERE market = ?', (market,)).fetchone()[0] < 1:
                    raise ValueError('Website bundle has an empty market')
            if not isinstance(metadata.get('snapshot_id'), str) or not metadata['snapshot_id']:
                raise ValueError('Website bundle lacks an identity')
            return metadata
    except (sqlite3.Error, KeyError, TypeError):
        raise ValueError('Website bundle metadata is invalid') from None


_SAFE_TICKER_RE = re.compile(r'^[A-Z0-9._-]{1,16}$')
_BENCHMARK_KEYS = frozenset({('TW', 'IX0001'), ('US', 'QQQ')})
_MAX_RELISTED_PER_MARKET = 5
HISTORY_GUARD_VERSION = 'history-guard-v4'


def _valid_iso_date(val: object) -> str | None:
    if not isinstance(val, str) or len(val) != 10:
        return None
    try:
        return val if date.fromisoformat(val).isoformat() == val else None
    except ValueError:
        return None


def _stock_kinds(connection):
    columns = {row[1] for row in connection.execute('PRAGMA table_info(stocks)')}
    if 'kind' in columns:
        return {(m, s): k for m, s, k in connection.execute('SELECT market, symbol, kind FROM stocks')}
    return {(m, s): None for m, s in connection.execute('SELECT market, symbol FROM stocks')}


def _stock_listed_dates(connection) -> dict[tuple[str, str], str | None]:
    columns = {row[1] for row in connection.execute('PRAGMA table_info(stocks)')}
    if 'listed_on' not in columns:
        return {}
    return {
        (m, s): _valid_iso_date(listed)
        for m, s, listed in connection.execute('SELECT market, symbol, listed_on FROM stocks')
    }


def _history_regression_report(previous, candidate, metadata):
    """Compare observed dates; return None when healthy or a bounded safe regression summary."""
    with sqlite3.connect(Path(previous).resolve().as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(Path(candidate).resolve().as_uri() + '?mode=ro', uri=True) as new:
        old_has = old.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='candles'").fetchone()
        if not old_has:  # Older metadata-only bundle format has no history to protect.
            return None
        if not new.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='candles'").fetchone():
            return {'markets': {'TW': {'truncated_count': 0, 'dropped_count': 0, 'missing_benchmarks': ['IX0001'], 'sample_symbols': ['IX0001']}}}
        old_stocks = _stock_kinds(old)
        new_stocks = set(_stock_kinds(new))
        old_listed = _stock_listed_dates(old)
        new_listed = _stock_listed_dates(new)
        calendars = {}
        truncated = {'TW': [], 'US': []}
        relisted = {'TW': [], 'US': []}
        dropped = {'TW': [], 'US': []}
        missing_benchmarks = {'TW': [], 'US': []}
        for market, symbol, raw in old.execute('SELECT market,symbol,series_json FROM candles'):
            calendar = calendars.get(market)
            if calendar is None:
                calendar = calendars[market] = set(json.loads(metadata['sessions_' + market]))
            old_bars = json.loads(raw)
            if not any(bar[0] in calendar for bar in old_bars):
                continue
            is_benchmark = (market, symbol) in _BENCHMARK_KEYS
            required = {
                bar[0]
                for bar in old_bars
                if bar[0] in calendar and (is_benchmark or not is_zero_volume_source_bar(bar))
            }
            row = new.execute('SELECT series_json FROM candles WHERE market=? AND symbol=?', (market, symbol)).fetchone()
            if row is not None:
                new_bars = json.loads(row[0])
                new_dates = {
                    bar[0] for bar in new_bars if is_benchmark or not is_zero_volume_source_bar(bar)
                }
                if required and not required.issubset(new_dates):
                    old_lo = old_listed.get((market, symbol))
                    new_lo = new_listed.get((market, symbol))
                    new_positive_dates = new_dates & calendar
                    if (
                        not is_benchmark
                        and old_lo is not None
                        and new_lo is not None
                        and new_lo > old_lo
                        and new_lo in calendar
                        and any(d >= new_lo for d in new_positive_dates)
                        and {d for d in required if d >= new_lo}.issubset(new_positive_dates)
                    ):
                        relisted.setdefault(market, []).append(symbol)
                    else:
                        truncated.setdefault(market, []).append(symbol)
            elif (market, symbol) in new_stocks:
                if required:
                    truncated.setdefault(market, []).append(symbol)
            elif is_benchmark or (market, symbol) not in old_stocks:
                missing_benchmarks.setdefault(market, []).append(symbol)
            else:
                dropped.setdefault(market, []).append((symbol, old_stocks[(market, symbol)]))

        regressed_markets = {}
        for market in ('TW', 'US'):
            relist_syms = sorted(set(relisted.get(market, [])))
            trunc = sorted(
                set(truncated.get(market, []))
                | (set(relist_syms) if len(relist_syms) > _MAX_RELISTED_PER_MARKET else set())
            )
            miss_bm = sorted(set(missing_benchmarks.get(market, [])))
            drop_items = sorted(set(dropped.get(market, [])))
            drop_exceeded = False
            if drop_items:
                old_total = sum(1 for m, _ in old_stocks if m == market)
                if market == 'US':
                    max_drop = min(50, max(10, int(old_total * 0.005)))
                    kind_floor = 5
                else:
                    max_drop = min(20, max(5, int(old_total * 0.005)))
                    kind_floor = 3
                if old_total < 50 or len(drop_items) > max_drop:
                    drop_exceeded = True
                else:
                    by_kind = {}
                    for _, kind in drop_items:
                        if kind:
                            by_kind[kind] = by_kind.get(kind, 0) + 1
                    for kind, cnt in by_kind.items():
                        old_kind_total = sum(1 for (m, _), k in old_stocks.items() if m == market and k == kind)
                        if old_kind_total < 20:
                            drop_exceeded = True
                            break
                        if cnt > max(kind_floor, int(old_kind_total * 0.01)):
                            drop_exceeded = True
                            break
            if trunc or miss_bm or drop_exceeded:
                drop_syms = [s for s, _ in drop_items] if drop_exceeded else []
                samples = [
                    sym for sym in sorted(set(miss_bm + trunc + drop_syms))
                    if isinstance(sym, str) and _SAFE_TICKER_RE.fullmatch(sym)
                ][:10]
                regressed_markets[market] = {
                    'truncated_count': len(trunc),
                    'dropped_count': len(drop_syms),
                    'missing_benchmarks': [s for s in miss_bm if _SAFE_TICKER_RE.fullmatch(s)][:5],
                    'sample_symbols': samples,
                }
        return {'markets': regressed_markets} if regressed_markets else None


def publish_website_bundle(source, output_root, *, snapshot_id):
    """Publish one checked SQLite version without regressing dates or complete coverage.

    ``published_local`` means the configured local web source was replaced and read
    back. The running HTTP service still needs its own deployment/smoke verification.
    """
    root = _directory(output_root)
    source = Path(source)
    metadata = _bundle_metadata(source)
    if metadata['snapshot_id'] != snapshot_id:
        raise ValueError('Website bundle identity conflicts with report')
    target = root / 'daily-web-bundle.sqlite3'
    if target.exists() or target.is_symlink():
        previous = _bundle_metadata(target)
        if any(metadata['as_of_' + market] < previous['as_of_' + market] for market in ('TW', 'US')):
            return {'status': 'held_older_data', 'snapshot_id': previous['snapshot_id']}
        if previous.get('is_full_market_complete') == '1' and metadata.get('is_full_market_complete') != '1':
            return {'status': 'held_incomplete', 'snapshot_id': previous['snapshot_id']}
        regression = _history_regression_report(target, source, metadata)
        if regression is not None:
            return {
                'status': 'held_history_regression',
                'snapshot_id': previous['snapshot_id'],
                'regression_summary': regression,
            }
    if shutil.disk_usage(root).free < source.stat().st_size:
        return {"status": "held_insufficient_storage", "snapshot_id": previous["snapshot_id"] if target.exists() else None}
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix='.website-', dir=root, delete=False) as handle:
            temporary = Path(handle.name)
            with source.open('rb') as original:
                while chunk := original.read(1024 * 1024):
                    handle.write(chunk)
            handle.flush(); os.fsync(handle.fileno())
        if _bundle_metadata(temporary)['snapshot_id'] != snapshot_id:
            raise ValueError('Website publication readback failed')
        os.replace(temporary, target)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    published = _bundle_metadata(target)
    return {'status': 'published_local', 'snapshot_id': published['snapshot_id'],
            'markets': {market: published['as_of_' + market] for market in ('TW', 'US')},
            'is_full_market_complete': published.get('is_full_market_complete') == '1'}


def _credential_fingerprint(path):
    """Changes of destination receive a separate key; OAuth refreshes do not resend."""
    value = strict_json(load_private(path))
    if not isinstance(value, dict):
        raise ValueError('Invalid Gmail configuration')
    target = {key: value.get(key) for key in ('sender_email', 'recipient_email')}
    return hashlib.sha256(json.dumps(target, sort_keys=True).encode()).hexdigest()


def _gmail_delivery(config, result, state, sender):
    credentials = config.get('gmail_credentials')
    if not credentials:
        return {'status': 'not_configured'}
    if not Path(credentials).is_file():
        return {'status': 'missing_credentials'}
    try:
        parsed_credentials = load_delivery_credentials(credentials)
        validate_email_addr(parsed_credentials.recipient_email, 'recipient_email')
        fingerprint = _credential_fingerprint(credentials)
    except Exception:
        return {'status': 'invalid_credentials'}
    identity = hashlib.sha256((result['snapshot_id'] + ':gmail:' + fingerprint).encode()).hexdigest()
    receipt_path = state / ('gmail-' + identity + '.json')
    if receipt_path.exists():
        previous = strict_json(load_private(receipt_path))
        return {'status': 'already_accepted' if previous.get('status') == 'provider_accepted'
                else 'delivery_unknown', 'snapshot_id': result['snapshot_id']}
    save_private_json(receipt_path, {'status': 'sending', 'snapshot_id': result['snapshot_id']})
    try:
        markets = result['markets']
        label = '完整驗證' if result['is_full_market_complete'] else '局部樣本驗證'
        subject = f"台美股每日篩選 ({markets['TW']['as_of']} / {markets['US']['as_of']}) · {label}"
        receipt = sender(credentials_path=credentials, subject=subject,
                         body_text=Path(result['body_path']).read_text(encoding='utf-8'),
                         attachment_path=result['xlsx_path'], receipt_path=receipt_path,
                         is_full_market_complete=result['is_full_market_complete'],
                         policy_status='complete' if result['is_full_market_complete'] else 'research_partial_sample')
        if receipt.get('status') != 'provider_accepted':
            raise ValueError('Unconfirmed provider acceptance')
        save_private_json(receipt_path, {**receipt, 'snapshot_id': result['snapshot_id']}, replace=True)
        return {'status': 'provider_accepted', 'snapshot_id': result['snapshot_id']}
    except Exception:
        save_private_json(receipt_path, {'status': 'delivery_unknown', 'snapshot_id': result['snapshot_id'],
                                        'error_code': 'gmail_delivery_unconfirmed'}, replace=True)
        return {'status': 'delivery_unknown', 'snapshot_id': result['snapshot_id']}


VALID_DELIVERY_MODES = ("notifications", "web_only")


def _delivery_mode(config):
    mode = config.get("delivery_mode", "notifications")
    if mode not in VALID_DELIVERY_MODES:
        raise ValueError("Invalid daily delivery mode")
    return mode


_DAILY_SOURCE_BUCKETS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('us', re.compile(r'^US-\d{4}-\d{2}-\d{2}(?:-reconcile-[A-Za-z0-9]+)?\Z')),
    ('us_etf', re.compile(r'^US-ETF-\d{4}-\d{2}-\d{2}\Z')),
    ('tw', re.compile(r'^TW-\d{4}-\d{2}-\d{2}(?:-fast)?\Z')),
    ('tw_extras', re.compile(r'^TW-EXTRAS-\d{4}-\d{2}-\d{2}\Z')),
)


def _clean_orphan_run_temps(runs_dir: Path) -> None:
    """Remove leftover temporary files inside run directories after interrupted builds."""
    if not runs_dir.is_dir() or runs_dir.is_symlink():
        return
    for run_dir in runs_dir.iterdir():
        if not run_dir.is_dir() or run_dir.is_symlink() or run_dir.stat().st_uid != os.getuid():
            continue
        for tmp_file in run_dir.glob('*.tmp'):
            if tmp_file.is_file() and not tmp_file.is_symlink():
                tmp_file.unlink(missing_ok=True)


def _prune_old_run_bundles(
    runs_dir: Path,
    *,
    keep: int = 1,
    keep_run_dirs: int = 7,
    prune_dirs: bool = True,
) -> None:
    """Remove superseded run SQLite bundles and optionally prune run directories beyond ``keep_run_dirs``."""
    if keep < 0:
        raise ValueError('keep must be non-negative')
    if keep_run_dirs < max(1, keep):
        keep_run_dirs = max(1, keep)
    if not runs_dir.is_dir() or runs_dir.is_symlink():
        return
    _clean_orphan_run_temps(runs_dir)
    run_dirs = sorted(p for p in runs_dir.iterdir() if p.is_dir() and not p.is_symlink())
    to_prune = run_dirs if keep == 0 else run_dirs[:-keep]
    for old_run in to_prune:
        bundle_file = old_run / 'daily-web-bundle.sqlite3'
        if bundle_file.is_file() and not bundle_file.is_symlink():
            bundle_file.unlink()
    if prune_dirs and len(run_dirs) > keep_run_dirs:
        for stale_run in run_dirs[:-keep_run_dirs]:
            if stale_run.is_dir() and not stale_run.is_symlink() and stale_run.stat().st_uid == os.getuid():
                shutil.rmtree(stale_run)


def _protect_under_root(protected: set[Path], root_resolved: Path, raw_path: object) -> None:
    if not isinstance(raw_path, (str, Path)) or not str(raw_path):
        return
    try:
        candidate = Path(raw_path).resolve()
    except OSError:
        return
    if candidate == root_resolved:
        return
    if candidate.is_relative_to(root_resolved):
        rel = candidate.relative_to(root_resolved)
        if rel.parts:
            protected.add(root_resolved / rel.parts[0])


def prune_old_daily_sources(
    sync_root: str | Path,
    *,
    active_sources: Mapping[str, object] | None = None,
    keep: int = 2,
) -> list[str]:
    """Prune superseded dated daily-sources directories while protecting active & seed trees."""
    if keep < 1:
        raise ValueError('keep must be at least 1')
    root = Path(sync_root)
    if root.is_symlink() or not root.is_dir():
        return []
    if root.stat().st_uid != os.getuid():
        return []
    root_resolved = root.resolve()

    protected: set[Path] = set()
    for val in (active_sources or {}).values():
        _protect_under_root(protected, root_resolved, val)

    buckets: dict[str, list[Path]] = {name: [] for name, _ in _DAILY_SOURCE_BUCKETS}
    for child in sorted(root_resolved.iterdir(), key=lambda p: p.name):
        if child.is_symlink() or not child.is_dir():
            continue
        if child.stat().st_uid != os.getuid():
            continue
        for bucket_name, pattern in _DAILY_SOURCE_BUCKETS:
            if pattern.fullmatch(child.name):
                buckets[bucket_name].append(child)
                break

    # Protect any daily-sources directory referenced as metadata-source by a kept or protected US dir.
    kept_us = set(buckets['us'][-keep:]) | {p for p in buckets['us'] if p in protected}
    for us_dir in kept_us:
        meta_ptr = us_dir / 'metadata-source.json'
        if meta_ptr.is_file() and not meta_ptr.is_symlink():
            try:
                meta_obj = strict_json(load_private(meta_ptr))
                if isinstance(meta_obj, dict):
                    _protect_under_root(protected, root_resolved, meta_obj.get('directory'))
            except (OSError, ValueError):
                pass

    removed: list[str] = []
    for bucket_name, entries in buckets.items():
        if len(entries) <= keep:
            continue
        for old_dir in entries[:-keep]:
            if old_dir in protected:
                continue
            if old_dir.is_symlink() or not old_dir.is_dir():
                continue
            shutil.rmtree(old_dir)
            removed.append(old_dir.name)
    return sorted(removed)


def _sources_fingerprint(sources: Mapping[str, object]) -> str:
    """Compute a deterministic fingerprint over active source paths, key manifests, and bundle versions."""
    from .market_data.sector_taxonomy import TW_TAXONOMY_VERSION, US_TAXONOMY_VERSION
    from .sector_hierarchy import HIERARCHY_VERSION
    from .technical_indicators import INDICATOR_VERSION
    from .web_bundle import WEB_BUNDLE_VERSION

    digest = hashlib.sha256()
    digest.update(
        json.dumps(
            {
                'web_bundle_version': WEB_BUNDLE_VERSION,
                'indicator_version': INDICATOR_VERSION,
                'hierarchy_version': HIERARCHY_VERSION,
                'tw_taxonomy_version': TW_TAXONOMY_VERSION,
                'us_taxonomy_version': US_TAXONOMY_VERSION,
                'history_guard_version': HISTORY_GUARD_VERSION,
            },
            sort_keys=True,
        ).encode('utf-8')
    )
    key_files = (
        'plan.json',
        'manifest.json',
        'identity.json',
        'metadata-source.json',
        'metadata-overrides.json',
        'etf-manifest.json',
        'daily-sync-quality.json',
    )
    for role in sorted(sources):
        val = sources[role]
        digest.update(f'\n{role}={val}\n'.encode('utf-8'))
        if not isinstance(val, (str, Path)) or not str(val):
            continue
        p = Path(val)
        if p.is_symlink() or not p.is_dir():
            continue
        for fname in key_files:
            candidate = p / fname
            if candidate.is_file() and not candidate.is_symlink():
                digest.update(f'file:{fname}:'.encode('utf-8'))
                digest.update(hashlib.sha256(candidate.read_bytes()).hexdigest().encode('ascii'))
        if role == 'tw_source_dir':
            quality = p.parent / 'daily-sync-quality.json'
            if quality.is_file() and not quality.is_symlink():
                digest.update(hashlib.sha256(quality.read_bytes()).digest())
        if role == 'tw_daily_dir':
            for day_file in sorted(p.glob('day-*.json')):
                if day_file.is_file() and not day_file.is_symlink():
                    digest.update(f'day:{day_file.name}:'.encode('utf-8'))
                    digest.update(hashlib.sha256(day_file.read_bytes()).hexdigest().encode('ascii'))
    return digest.hexdigest()


def _try_unchanged_published_bundle(state: Path, root: Path, fingerprint: str) -> dict | None:
    """Return existing verified bundle info when sources & schema match last published fingerprint."""
    record_path = state / 'last-published-fingerprint.json'
    target = root / 'daily-web-bundle.sqlite3'
    if not (record_path.is_file() and not record_path.is_symlink() and target.is_file() and not target.is_symlink()):
        return None
    try:
        saved = strict_json(load_private(record_path))
        if (
            not isinstance(saved, dict)
            or saved.get('schema') != 'daily-published-fingerprint-v1'
            or saved.get('fingerprint') != fingerprint
            or not isinstance(saved.get('snapshot_id'), str)
        ):
            return None
        published = _bundle_metadata(target)
        if published['snapshot_id'] != saved['snapshot_id']:
            return None
        return published
    except (OSError, ValueError):
        return None


def _try_unchanged_held_bundle(state: Path, root: Path, fingerprint: str) -> dict | None:
    """Return cached held-publication record when active sources & guard version match a prior held run."""
    record_path = state / 'last-held-fingerprint.json'
    target = root / 'daily-web-bundle.sqlite3'
    if not (record_path.is_file() and not record_path.is_symlink() and target.is_file() and not target.is_symlink()):
        return None
    try:
        saved = strict_json(load_private(record_path))
        website = saved.get('website') if isinstance(saved, dict) else None
        if (
            not isinstance(saved, dict)
            or saved.get('schema') != 'daily-held-fingerprint-v1'
            or saved.get('fingerprint') != fingerprint
            or not isinstance(saved.get('snapshot_id'), str)
            or not isinstance(website, dict)
            or not isinstance(website.get('snapshot_id'), str)
        ):
            return None
        published = _bundle_metadata(target)
        if published['snapshot_id'] != website['snapshot_id']:
            return None
        return saved
    except (OSError, ValueError):
        return None


def run_daily_update(config, *, refresh=True, send=True, force_rebuild=False, syncer=None, builder=None,
                     gmail_sender=None, telegram_sender=None, channel_sender=None, now=None):
    """Run one locked daily update; preserve a recoverable status on every stage failure."""
    if not isinstance(config, Mapping) or config.get('schema') != 'daily-update-v1':
        raise ValueError('Invalid daily update configuration')
    mode = _delivery_mode(config)
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError('Daily execution time needs a UTC offset')
    if 'cloud_import_root' in config:
        validate_cloud_input_layout(config)
    state = _directory(config['state_dir'])
    root = _directory(config['output_root'])
    status_path = root / 'daily-update-status.json'
    fd = os.open(state / '.daily.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as lock:
        _acquire_daily_lock(lock)
        cloud_inputs = 'cloud_import_root' in config
        status = {'schema': 'daily-update-status-v1', 'delivery_mode': mode, 'status': 'running',
                  'started_at': now.astimezone(timezone.utc).isoformat(),
                  'stage': 'preparation' if cloud_inputs else 'acquisition',
                  'website': {'status': 'previous_result_retained'}, 'channels': {}}
        def checkpoint():
            save_private_json(status_path, status, replace=True)
        checkpoint()
        build_dir: Path | None = None
        try:
            if cloud_inputs:
                preparation, _ = _prepare_inputs(config, refresh=refresh)
                status['preparation'] = {'status': 'ready', 'repairs': preparation['repairs']}
                status['stage'] = 'acquisition'
                checkpoint()
            pointer = state / 'current-sources.json'
            sources = (dict(strict_json(load_private(pointer))['sources'])
                       if not refresh and pointer.is_file() else dict(config['sources']))
            if refresh:
                if syncer is None:
                    from .market_data.daily_sync import refresh_daily_sources
                    syncer = refresh_daily_sources
                sources = syncer(config, now=now)
            effective_send = bool(send and mode != 'web_only')
            source_fp = _sources_fingerprint(sources)
            can_skip_unchanged = (
                bool(refresh)
                and not force_rebuild
                and not effective_send
                and bool(config.get('skip_unchanged_rebuild', True))
            )
            unchanged_published = (
                _try_unchanged_published_bundle(state, root, source_fp)
                if can_skip_unchanged
                else None
            )
            if unchanged_published is not None:
                status['snapshot_id'] = unchanged_published['snapshot_id']
                status['markets'] = {
                    market: {'as_of': unchanged_published['as_of_' + market]} for market in ('TW', 'US')
                }
                status['website'] = {
                    'status': 'unchanged_retained',
                    'snapshot_id': unchanged_published['snapshot_id'],
                    'markets': {market: unchanged_published['as_of_' + market] for market in ('TW', 'US')},
                    'is_full_market_complete': unchanged_published.get('is_full_market_complete') == '1',
                }
                status['channels'] = {
                    channel: {'status': 'disabled'} for channel in ('gmail', 'telegram', 'line', 'notion')
                }
                status['status'] = 'complete'
                status['stage'] = 'finished'
                status['finished_at'] = datetime.now(timezone.utc).isoformat()
                checkpoint()
                return status
            unchanged_held = (
                _try_unchanged_held_bundle(state, root, source_fp)
                if can_skip_unchanged
                else None
            )
            if unchanged_held is not None:
                status['snapshot_id'] = unchanged_held['snapshot_id']
                if isinstance(unchanged_held.get('markets'), dict):
                    status['markets'] = unchanged_held['markets']
                status['website'] = unchanged_held['website']
                status['channels'] = {
                    channel: {'status': 'disabled'} for channel in ('gmail', 'telegram', 'line', 'notion')
                }
                status['status'] = 'attention_required'
                status['stage'] = 'finished'
                status['finished_at'] = datetime.now(timezone.utc).isoformat()
                checkpoint()
                return status
            status['stage'] = 'build'; checkpoint()
            prune_bundles_cfg = config.get('prune_old_run_bundles')
            keep_bundles = (
                prune_bundles_cfg
                if isinstance(prune_bundles_cfg, int) and not isinstance(prune_bundles_cfg, bool)
                else 1
            )
            keep_dirs_raw = config.get('keep_recent_run_dirs', 7)
            keep_dirs = keep_dirs_raw if isinstance(keep_dirs_raw, int) and not isinstance(keep_dirs_raw, bool) else 7
            if prune_bundles_cfg:
                # Reclaim superseded ~370 MB run bundles before writing a new candidate on bounded volumes.
                _prune_old_run_bundles(root / 'runs', keep=max(0, keep_bundles - 1), prune_dirs=False)
            directory = root / 'runs' / now.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
            build_dir = directory
            result = (builder or run_daily_verification)(**sources, output_dir=directory, send_gmail=False)
            status['snapshot_id'] = result['snapshot_id']
            status['markets'] = result['markets']
            status['stage'] = 'website'; checkpoint()
            status['website'] = publish_website_bundle(result['web_bundle_path'], root,
                                                       snapshot_id=result['snapshot_id'])
            build_dir = None
            published_ok = status['website']['status'] == 'published_local'
            if prune_bundles_cfg:
                _prune_old_run_bundles(
                    root / 'runs',
                    keep=keep_bundles,
                    keep_run_dirs=keep_dirs,
                    prune_dirs=published_ok,
                )
            if published_ok:
                (state / 'last-held-fingerprint.json').unlink(missing_ok=True)
                save_private_json(
                    state / 'last-published-fingerprint.json',
                    {
                        'schema': 'daily-published-fingerprint-v1',
                        'fingerprint': source_fp,
                        'snapshot_id': status['website']['snapshot_id'],
                        'published_at': datetime.now(timezone.utc).isoformat(),
                    },
                    replace=True,
                )
                prune_sources_cfg = config.get('prune_old_daily_sources', prune_bundles_cfg)
                if prune_sources_cfg and config.get('sync_root'):
                    keep_sources = (
                        prune_sources_cfg
                        if isinstance(prune_sources_cfg, int) and not isinstance(prune_sources_cfg, bool)
                        else 2
                    )
                    prune_old_daily_sources(config['sync_root'], active_sources=sources, keep=keep_sources)
            else:
                save_private_json(
                    state / 'last-held-fingerprint.json',
                    {
                        'schema': 'daily-held-fingerprint-v1',
                        'fingerprint': source_fp,
                        'snapshot_id': result['snapshot_id'],
                        'markets': result['markets'],
                        'website': status['website'],
                        'held_at': datetime.now(timezone.utc).isoformat(),
                    },
                    replace=True,
                )
            status['stage'] = 'notifications'; checkpoint()
            if effective_send and not published_ok:
                status['channels'] = {
                    channel: {'status': 'held_website_release'} for channel in ('gmail', 'telegram', 'line', 'notion')
                }
                channels_ok = False
            elif effective_send:
                status['channels']['gmail'] = _gmail_delivery(config, result, state, gmail_sender or send_gmail_report)
                tg_runner = telegram_sender or deliver_telegram_report
                status['channels']['telegram'] = tg_runner(config.get('telegram_credentials'), result, state)
                if channel_sender is None:
                    from .notifications.daily_channels import deliver_daily_channels
                    channel_sender = deliver_daily_channels
                status['channels'].update(channel_sender(config, result, state))
                configured_channels = {
                    ch: val for ch, val in status['channels'].items() if val.get('status') != 'not_configured'
                }
                accepted = {'provider_accepted', 'already_accepted'}
                channels_ok = bool(configured_channels) and all(
                    s['status'] in accepted for s in configured_channels.values()
                )
                if not configured_channels:
                    status['hint'] = 'no_notification_channels_configured'
            else:
                status['channels'] = {
                    channel: {'status': 'disabled'} for channel in ('gmail', 'telegram', 'line', 'notion')
                }
                channels_ok = True
            status['status'] = (
                'complete'
                if status['website']['status'] == 'published_local' and channels_ok
                else 'attention_required'
            )
            status['stage'] = 'finished'
            status['finished_at'] = datetime.now(timezone.utc).isoformat()
            checkpoint()
            return status
        except Exception as exc:
            if build_dir is not None and build_dir.is_dir() and not build_dir.is_symlink():
                partial_bundle = build_dir / 'daily-web-bundle.sqlite3'
                if partial_bundle.is_file() and not partial_bundle.is_symlink():
                    partial_bundle.unlink(missing_ok=True)
            _clean_orphan_run_temps(root / 'runs')
            status['status'] = 'failed'
            status['error_code'] = status['stage'] + '_failed'
            status.update(_safe_failure_reason(exc))
            status['finished_at'] = datetime.now(timezone.utc).isoformat()
            checkpoint()
            return status


def main(argv=None):
    parser = ArgumentParser(description='Refresh daily data, publish website and deliver configured notifications')
    parser.add_argument('--config', type=Path, default=Path('data/local/daily-update.json'))
    parser.add_argument('--output-dir', type=Path, help='Override the published website/output root')
    parser.add_argument('--no-refresh', action='store_true', help='Explicit offline rebuild; does not fetch new market data')
    parser.add_argument('--no-send', action='store_true')
    parser.add_argument('--force-rebuild', action='store_true', help='Rebuild SQLite/XLSX even when active sources are unchanged')
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument('--preflight', action='store_true', help='Inspect inputs without repairing or downloading')
    operation.add_argument('--prepare-cloud-inputs', action='store_true',
                           help='Repair and inspect bounded cloud imports under the daily lock; do not download or build')
    args = parser.parse_args(argv)
    try:
        config = strict_json(load_private(args.config))
        mode = _delivery_mode(config)
        if args.output_dir is not None:
            config = {**config, 'output_root': str(args.output_dir)}
        if args.prepare_cloud_inputs:
            result = _prepare_inputs_command(config, refresh=not args.no_refresh)
        elif args.preflight:
            if config.get('schema') != 'daily-update-v1':
                raise ValueError('Invalid daily configuration')
            report = inspect_daily_inputs(config, refresh=not args.no_refresh)
            checks = {
                channel: (
                    None
                    if not config.get(channel + '_credentials')
                    else Path(config[channel + '_credentials']).is_file()
                )
                for channel in ('gmail', 'telegram', 'line', 'notion')
            }
            channels_ready = any(val is True for val in checks.values()) and not any(val is False for val in checks.values())
            effective_send = (not args.no_send) and (mode != 'web_only')
            ready = report['ready'] and (not effective_send or channels_ready)
            result = {'status': 'ready' if ready else 'attention_required', 'delivery_mode': mode,
                      'refresh_enabled': not args.no_refresh,
                      **{key: report[key] for key in (
                          'issue_codes', 'source_directories_present', 'source_inputs_ready',
                          'market_data_credentials_present', 'market_data_credentials_valid')},
                      'notification_credentials_present': checks}
        else:
            result = run_daily_update(
                config,
                refresh=not args.no_refresh,
                send=not args.no_send,
                force_rebuild=args.force_rebuild,
            )
    except DailyUpdateAlreadyRunning:
        result = {'schema': 'daily-update-preparation-v1' if args.prepare_cloud_inputs else 'daily-update-status-v1',
                  'status': 'skipped', 'reason_code': 'already_running'}
    except DailyInputError as exc:
        result = {'schema': 'daily-update-preparation-v1' if args.prepare_cloud_inputs else 'daily-update-status-v1',
                  'status': 'attention_required' if args.prepare_cloud_inputs or args.preflight else 'failed',
                  **_safe_failure_reason(exc), 'issue_codes': [{'code': exc.code, 'role': exc.role}]}
    except Exception:
        result = {'schema': 'daily-update-preparation-v1' if args.prepare_cloud_inputs else 'daily-update-status-v1',
                  'status': 'attention_required' if args.prepare_cloud_inputs else 'failed',
                  'error_code': 'daily_configuration_or_lock_unavailable', 'reason_code': 'unexpected_failure'}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] in ('ready', 'complete', 'skipped') else 1


if __name__ == '__main__':
    raise SystemExit(main())
