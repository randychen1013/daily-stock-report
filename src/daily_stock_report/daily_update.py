"""Daily acquisition, atomic local website publication and independent notification receipts.

The private configuration contains paths and destination credentials, never frontend data.
An ambiguous delivery is recorded before another run can send the same result again.
"""

from argparse import ArgumentParser
from collections.abc import Mapping
from datetime import date, datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from .market_data.acquisition_io import load_private, save_private_json, strict_json
from .notifications.gmail_delivery import load_delivery_credentials, send_gmail_report
from .notifications.gmail_oauth import validate_email_addr
from .notifications.telegram_delivery import deliver_telegram_report
from .verification_runner import run_daily_verification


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
    state = _directory(config['state_dir'])
    root = _directory(config['output_root'])
    status_path = root / 'daily-update-status.json'
    fd = os.open(state / '.daily.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError('Daily update is already running') from None
        status = {'schema': 'daily-update-status-v1', 'delivery_mode': mode, 'status': 'running',
                  'started_at': now.astimezone(timezone.utc).isoformat(), 'stage': 'acquisition',
                  'website': {'status': 'previous_result_retained'}, 'channels': {}}
        def checkpoint():
            save_private_json(status_path, status, replace=True)
        checkpoint()
        try:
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
        except Exception:
            status['status'] = 'failed'
            status['error_code'] = status['stage'] + '_failed'
            status['finished_at'] = datetime.now(timezone.utc).isoformat()
            checkpoint()
            return status


def main(argv=None):
    parser = ArgumentParser(description='Refresh daily data, publish website and deliver configured notifications')
    parser.add_argument('--config', type=Path, default=Path('data/local/daily-update.json'))
    parser.add_argument('--output-dir', type=Path, help='Override the published website/output root')
    parser.add_argument('--no-refresh', action='store_true', help='Explicit offline rebuild; does not fetch new market data')
    parser.add_argument('--no-send', action='store_true')
    parser.add_argument('--preflight', action='store_true')
    args = parser.parse_args(argv)
    try:
        config = strict_json(load_private(args.config))
        mode = _delivery_mode(config)
        if args.output_dir is not None:
            config = {**config, 'output_root': str(args.output_dir)}
        if args.preflight:
            if config.get('schema') != 'daily-update-v1':
                raise ValueError('Invalid daily configuration')
            source_ready = isinstance(config.get('sources'), dict) and all(
                isinstance(config['sources'].get(key), str) and bool(config['sources'][key])
                and Path(config['sources'][key]).is_dir()
                for key in ('tw_source_dir', 'tw_prices_dir', 'us_dir'))
            checks = {
                channel: (
                    None
                    if not config.get(channel + '_credentials')
                    else Path(config[channel + '_credentials']).is_file()
                )
                for channel in ('gmail', 'telegram', 'line', 'notion')
            }
            acquisition_ready = bool(config.get('market_data_credentials') and Path(config['market_data_credentials']).is_file())
            channels_ready = any(val is True for val in checks.values()) and not any(val is False for val in checks.values())
            effective_send = (not args.no_send) and (mode != 'web_only')
            ready = source_ready and (args.no_refresh or acquisition_ready) and (not effective_send or channels_ready)
            result = {'status': 'ready' if ready else 'attention_required', 'delivery_mode': mode,
                      'refresh_enabled': not args.no_refresh,
                      'source_directories_present': source_ready, 'market_data_credentials_present': acquisition_ready,
                      'notification_credentials_present': checks}
        else:
            result = run_daily_update(config, refresh=not args.no_refresh, send=not args.no_send)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result['status'] in ('ready', 'complete') else 1
    except Exception:
        print('{"status":"failed","error_code":"daily_configuration_or_lock_unavailable"}')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
