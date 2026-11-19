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
import sqlite3
import tempfile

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


def _stock_kinds(connection):
    columns = {row[1] for row in connection.execute('PRAGMA table_info(stocks)')}
    if 'kind' in columns:
        return {(m, s): k for m, s, k in connection.execute('SELECT market, symbol, kind FROM stocks')}
    return {(m, s): None for m, s in connection.execute('SELECT market, symbol FROM stocks')}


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
        calendars = {}
        truncated = {'TW': [], 'US': []}
        dropped = {'TW': [], 'US': []}
        missing_benchmarks = {'TW': [], 'US': []}
        for market, symbol, raw in old.execute('SELECT market,symbol,series_json FROM candles'):
            calendar = calendars.get(market)
            if calendar is None:
                calendar = calendars[market] = set(json.loads(metadata['sessions_' + market]))
            required = {bar[0] for bar in json.loads(raw) if bar[0] in calendar}
            if not required:
                continue
            row = new.execute('SELECT series_json FROM candles WHERE market=? AND symbol=?', (market, symbol)).fetchone()
            if row is not None:
                if not required.issubset({bar[0] for bar in json.loads(row[0])}):
                    truncated.setdefault(market, []).append(symbol)
            elif (market, symbol) in new_stocks:
                truncated.setdefault(market, []).append(symbol)
            elif (market, symbol) in _BENCHMARK_KEYS or (market, symbol) not in old_stocks:
                missing_benchmarks.setdefault(market, []).append(symbol)
            else:
                dropped.setdefault(market, []).append((symbol, old_stocks[(market, symbol)]))

        regressed_markets = {}
        for market in ('TW', 'US'):
            trunc = sorted(set(truncated.get(market, [])))
            miss_bm = sorted(set(missing_benchmarks.get(market, [])))
            drop_items = sorted(set(dropped.get(market, [])))
            drop_exceeded = False
            if drop_items:
                if market != 'US':
                    drop_exceeded = True
                else:
                    old_us_total = sum(1 for m, _ in old_stocks if m == 'US')
                    max_us_drop = min(50, max(10, int(old_us_total * 0.005)))
                    if old_us_total < 50 or len(drop_items) > max_us_drop:
                        drop_exceeded = True
                    else:
                        by_kind = {}
                        for _, kind in drop_items:
                            if kind:
                                by_kind[kind] = by_kind.get(kind, 0) + 1
                        for kind, cnt in by_kind.items():
                            old_kind_total = sum(1 for (m, _), k in old_stocks.items() if m == 'US' and k == kind)
                            if old_kind_total >= 20 and cnt > max(5, int(old_kind_total * 0.01)):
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


def _prune_old_run_bundles(runs_dir: Path, *, keep: int = 1) -> None:
    """Remove superseded run SQLite bundles while keeping .xlsx reports and newest runs."""
    if keep < 1:
        raise ValueError('keep must be at least 1')
    if not runs_dir.is_dir() or runs_dir.is_symlink():
        return
    run_dirs = sorted(p for p in runs_dir.iterdir() if p.is_dir() and not p.is_symlink())
    for old_run in run_dirs[:-keep]:
        bundle_file = old_run / 'daily-web-bundle.sqlite3'
        if bundle_file.is_file() and not bundle_file.is_symlink():
            bundle_file.unlink()


def run_daily_update(config, *, refresh=True, send=True, syncer=None, builder=None,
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
            status['stage'] = 'build'; checkpoint()
            directory = root / 'runs' / now.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
            result = (builder or run_daily_verification)(**sources, output_dir=directory, send_gmail=False)
            status['snapshot_id'] = result['snapshot_id']
            status['markets'] = result['markets']
            status['stage'] = 'website'; checkpoint()
            status['website'] = publish_website_bundle(result['web_bundle_path'], root,
                                                       snapshot_id=result['snapshot_id'])
            if config.get('prune_old_run_bundles'):
                keep = config['prune_old_run_bundles'] if isinstance(config['prune_old_run_bundles'], int) and not isinstance(config['prune_old_run_bundles'], bool) else 1
                _prune_old_run_bundles(root / 'runs', keep=keep)
            status['stage'] = 'notifications'; checkpoint()
            effective_send = bool(send and mode != 'web_only')
            if effective_send:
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
            result = run_daily_update(config, refresh=not args.no_refresh, send=not args.no_send)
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
