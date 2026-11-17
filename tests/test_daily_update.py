"""Daily publication and per-channel delivery keep user-visible progress recoverable."""

from datetime import datetime, timezone
import json
import hashlib
from pathlib import Path
import sqlite3

import pytest

from daily_stock_report.daily_update import publish_website_bundle, run_daily_update
from daily_stock_report.market_data.acquisition_io import save_private_json


def preflight_sources(tmp_path):
    """Minimal private source identities, not existence-only empty placeholders."""
    for name in ('tw-source', 'tw-prices', 'us', 'state', 'outputs'):
        (tmp_path / name).mkdir(mode=0o700)
    tw_plan = {'schema': 'tw-source-candidate-plan-v1', 'as_of': '2026-11-13',
               'calendar': ['2026-11-13'], 'benchmark': 'IX0001',
               'universe': [{'symbol': '2330', 'listed_on': '1962-02-09', 'name': 'fixture'}],
               'full_market_verified': False}
    tw_plan['plan_sha256'] = hashlib.sha256(json.dumps(tw_plan, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    save_private_json(tmp_path / 'tw-source' / 'plan.json', tw_plan)
    save_private_json(tmp_path / 'tw-prices' / 'identity.json', {
        'schema': 'tw-raw-collection-v1', 'mode': 'prices', 'plan_sha256': tw_plan['plan_sha256']})
    save_private_json(tmp_path / 'us' / 'identity.json', {
        'schema': 'us-raw-verification-v1', 'as_of': '2026-11-13',
        'sessions': ['2026-11-12', '2026-11-13'], 'exchanges': ['XNAS', 'XNYS', 'XASE'],
        'adjusted': True, 'include_otc': False})
    keys = tmp_path / 'keys.json'
    save_private_json(keys, {'MASSIVE_API_KEY': 'fixture-massive-secret', 'FUGLE_API_KEY': 'fixture-fugle-secret'})
    return keys


def bundle(path, identity='result-1', *, complete=True, tw='2026-11-13', us='2026-11-13'):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        connection.executemany('INSERT INTO meta VALUES (?, ?)', [
            ('snapshot_id', identity), ('as_of_TW', tw), ('as_of_US', us),
            ('is_full_market_complete', '1' if complete else '0')])
        connection.execute('CREATE TABLE stocks (market TEXT, symbol TEXT)')
        connection.executemany('INSERT INTO stocks VALUES (?, ?)', [('TW', '2330'), ('US', 'ABC')])
    path.chmod(0o600)
    return path


def config(tmp_path):
    return {'schema': 'daily-update-v1', 'state_dir': str(tmp_path/'state'),
            'output_root': str(tmp_path/'outputs'), 'sources': {
                'tw_source_dir': 'tw-source', 'tw_prices_dir': 'tw-prices', 'us_dir': 'us'},
            'gmail_credentials': str(tmp_path/'gmail.json')}


def credentials(path):
    path.write_text(json.dumps({'sender_email':'sender@example.invalid',
                               'recipient_email':'fixture@example.invalid','app_password':'fixture-password'}))
    path.chmod(0o600)


def builder_for(tmp_path, calls, identity='result-1'):
    def build(**kwargs):
        calls.append(kwargs)
        destination = Path(kwargs['output_dir'])
        destination.mkdir(parents=True, exist_ok=True)
        database = bundle(destination/'daily-web-bundle.sqlite3', identity)
        workbook = destination/'report.xlsx'; workbook.write_bytes(b'fixture-xlsx')
        workbook.chmod(0o600)
        body = destination/'daily-report-body.txt'; body.write_text('daily report')
        body.chmod(0o600)
        return {'snapshot_id': identity, 'web_bundle_path': str(database),
                'xlsx_path': str(workbook), 'body_path': str(body),
                'is_full_market_complete': True,
                'markets': {'TW': {'as_of': '2026-11-13'}, 'US': {'as_of': '2026-11-13'}}}
    return build


def test_daily_run_publishes_before_gmail_and_repeated_result_is_not_resent(tmp_path):
    calls = []; sent = []
    def sender(**kwargs):
        assert (tmp_path/'outputs'/'daily-web-bundle.sqlite3').exists()
        sent.append(kwargs)
        return {'status': 'provider_accepted', 'attachment_sha256': 'a'*64}
    cfg = config(tmp_path)
    # Credentials are interpreted by the actual Gmail sender, not exposed by orchestration.
    credentials(Path(cfg['gmail_credentials']))
    for run in range(2):
        status = run_daily_update(cfg, refresh=False, builder=builder_for(tmp_path, calls),
                                  gmail_sender=sender,
                                  now=datetime(2026, 11, 15, 8, run, tzinfo=timezone.utc))
    assert len(sent) == 1
    assert status['website']['status'] == 'published_local'
    assert status['channels']['gmail']['status'] == 'already_accepted'
    assert all(call['send_gmail'] is False for call in calls)
    assert 'fixture@example.invalid' not in json.dumps(status)


def test_gmail_failure_does_not_roll_back_published_site_or_leak_diagnostics(tmp_path):
    cfg = config(tmp_path)
    credentials(Path(cfg['gmail_credentials']))
    def sender(**_):
        raise ValueError('private bearer secret and recipient')
    status = run_daily_update(cfg, refresh=False, builder=builder_for(tmp_path, []), gmail_sender=sender)
    assert status['website']['status'] == 'published_local'
    assert status['channels']['gmail']['status'] == 'delivery_unknown'
    assert 'secret' not in json.dumps(status)
    assert status['status'] == 'attention_required'


def test_ambiguous_gmail_failure_is_not_blindly_retried(tmp_path):
    cfg = config(tmp_path); credentials(Path(cfg['gmail_credentials']))
    attempts = []
    def sender(**_):
        attempts.append(1); raise TimeoutError('ambiguous')
    run_daily_update(cfg, refresh=False, builder=builder_for(tmp_path, []), gmail_sender=sender)
    status = run_daily_update(cfg, refresh=False, builder=builder_for(tmp_path, []), gmail_sender=sender)
    assert len(attempts) == 1
    assert status['channels']['gmail']['status'] == 'delivery_unknown'


def test_no_send_publishes_without_any_external_transport(tmp_path):
    status = run_daily_update(config(tmp_path), refresh=False, send=False,
                              builder=builder_for(tmp_path, []),
                              gmail_sender=lambda **_: pytest.fail('must not send'))
    assert status['website']['status'] == 'published_local'
    assert status['channels']['gmail']['status'] == 'disabled'


def test_missing_configured_gmail_credentials_is_explicit_while_site_updates(tmp_path):
    status = run_daily_update(config(tmp_path), refresh=False, builder=builder_for(tmp_path, []))
    assert status['website']['status'] == 'published_local'
    assert status['channels']['gmail']['status'] == 'missing_credentials'
    assert status['status'] == 'attention_required'


def test_acquisition_failure_preserves_previous_website_and_records_safe_failure(tmp_path):
    cfg = config(tmp_path); old = bundle(tmp_path/'outputs'/'daily-web-bundle.sqlite3', 'old')
    before = old.read_bytes()
    def syncer(*_, **__):
        raise ValueError('sensitive provider diagnostics')
    status = run_daily_update(cfg, syncer=syncer,
                             builder=lambda **_: pytest.fail('no stale rebuild after sync failure'))
    assert old.read_bytes() == before
    assert status['status'] == 'failed'
    assert status['stage'] == 'acquisition'
    assert status['error_code'] == 'acquisition_failed'
    assert 'sensitive' not in json.dumps(status)


def test_partial_update_does_not_replace_previously_complete_website(tmp_path):
    source = bundle(tmp_path/'run'/'daily-web-bundle.sqlite3', 'partial', complete=False, tw='2026-11-16')
    previous = bundle(tmp_path/'site'/'daily-web-bundle.sqlite3', 'complete')
    before = previous.read_bytes()
    result = publish_website_bundle(source, previous.parent, snapshot_id='partial')
    assert result['status'] == 'held_incomplete'
    assert previous.read_bytes() == before


def test_same_date_correction_is_published_and_older_date_is_not(tmp_path):
    previous = bundle(tmp_path/'site'/'daily-web-bundle.sqlite3', 'old')
    correction = bundle(tmp_path/'run1'/'daily-web-bundle.sqlite3', 'correction')
    assert publish_website_bundle(correction, previous.parent, snapshot_id='correction')['status'] == 'published_local'
    earlier = bundle(tmp_path/'run2'/'daily-web-bundle.sqlite3', 'earlier', us='2026-11-12')
    assert publish_website_bundle(earlier, previous.parent, snapshot_id='earlier')['status'] == 'held_older_data'


def test_corrupt_or_wrong_identity_bundle_cannot_replace_website(tmp_path):
    source = bundle(tmp_path/'run'/'daily-web-bundle.sqlite3', 'actual')
    with pytest.raises(ValueError):
        publish_website_bundle(source, tmp_path/'site', snapshot_id='claimed')
    source.write_bytes(b'not sqlite')
    with pytest.raises(ValueError):
        publish_website_bundle(source, tmp_path/'site', snapshot_id='actual')


def test_single_convenient_channel_telegram_succeeds_with_unused_channels_unset(tmp_path):
    tg_creds = tmp_path / 'telegram.json'
    save_creds = {'bot_token': '123456:fakeTokenABC', 'chat_ids': ['99887766']}
    tg_creds.write_text(json.dumps(save_creds), encoding='utf-8')
    tg_creds.chmod(0o600)
    cfg = {
        'schema': 'daily-update-v1',
        'state_dir': str(tmp_path / 'state'),
        'output_root': str(tmp_path / 'outputs'),
        'sources': {'tw_source_dir': 'tw-source', 'tw_prices_dir': 'tw-prices', 'us_dir': 'us'},
        'telegram_credentials': str(tg_creds),
    }
    sent = []

    def tg_sender(credentials_path, result, state_dir):
        sent.append((str(credentials_path), result['snapshot_id']))
        return {'status': 'provider_accepted', 'snapshot_id': result['snapshot_id']}

    status = run_daily_update(
        cfg,
        refresh=False,
        builder=builder_for(tmp_path, []),
        telegram_sender=tg_sender,
    )
    assert len(sent) == 1
    assert status['status'] == 'complete'
    assert status['website']['status'] == 'published_local'
    assert status['channels']['telegram']['status'] == 'provider_accepted'
    assert status['channels']['gmail']['status'] == 'not_configured'
    assert status['channels']['line']['status'] == 'not_configured'
    assert status['channels']['notion']['status'] == 'not_configured'


def test_single_convenient_channel_gmail_succeeds_with_unused_channels_unset(tmp_path):
    cfg = config(tmp_path)
    credentials(Path(cfg['gmail_credentials']))
    status = run_daily_update(
        cfg,
        refresh=False,
        builder=builder_for(tmp_path, []),
        gmail_sender=lambda **_: {'status': 'provider_accepted', 'attachment_sha256': 'a' * 64},
    )
    assert status['status'] == 'complete'
    assert status['channels']['gmail']['status'] == 'provider_accepted'
    assert status['channels']['telegram']['status'] == 'not_configured'


def test_zero_configured_channels_with_send_requires_attention(tmp_path):
    cfg = {
        'schema': 'daily-update-v1',
        'state_dir': str(tmp_path / 'state'),
        'output_root': str(tmp_path / 'outputs'),
        'sources': {'tw_source_dir': 'tw-source', 'tw_prices_dir': 'tw-prices', 'us_dir': 'us'},
    }
    status = run_daily_update(cfg, refresh=False, builder=builder_for(tmp_path, []))
    assert status['website']['status'] == 'published_local'
    assert status['status'] == 'attention_required'


def test_preflight_cli_ready_with_single_configured_channel(tmp_path, capsys):
    from daily_stock_report.daily_update import main as daily_main

    keys = preflight_sources(tmp_path)
    tg = tmp_path / 'telegram.json'
    tg.write_text(json.dumps({'bot_token': '123:abc', 'chat_ids': ['1']}), encoding='utf-8')
    tg.chmod(0o600)
    cfg_path = tmp_path / 'daily-update.json'
    cfg_path.write_text(
        json.dumps(
            {
                'schema': 'daily-update-v1',
                'state_dir': str(tmp_path / 'state'),
                'output_root': str(tmp_path / 'outputs'),
                'market_data_credentials': str(keys),
                'telegram_credentials': str(tg),
                'gmail_credentials': None,
                'line_credentials': None,
                'notion_credentials': None,
                'sources': {
                    'tw_source_dir': str(tmp_path / 'tw-source'),
                    'tw_prices_dir': str(tmp_path / 'tw-prices'),
                    'us_dir': str(tmp_path / 'us'),
                },
            }
        ),
        encoding='utf-8',
    )
    cfg_path.chmod(0o600)
    rc = daily_main(['--config', str(cfg_path), '--preflight'])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out['status'] == 'ready'
    assert out['notification_credentials_present']['telegram'] is True
    assert out['notification_credentials_present']['gmail'] is None


def test_symlink_destinations_are_rejected(tmp_path):
    source = bundle(tmp_path/'run'/'daily-web-bundle.sqlite3')
    target = tmp_path/'target'; target.mkdir()
    link = tmp_path/'link'; link.symlink_to(target, target_is_directory=True)
    with pytest.raises(ValueError):
        publish_website_bundle(source, link, snapshot_id='result-1')


def test_web_only_delivery_mode_succeeds_and_passes_preflight_without_channels(tmp_path, capsys):
    from daily_stock_report.daily_update import main as daily_main

    keys = preflight_sources(tmp_path)
    cfg_dict = {
        'schema': 'daily-update-v1',
        'delivery_mode': 'web_only',
        'state_dir': str(tmp_path / 'state'),
        'output_root': str(tmp_path / 'outputs'),
        'market_data_credentials': str(keys),
        'gmail_credentials': None,
        'telegram_credentials': None,
        'line_credentials': None,
        'notion_credentials': None,
        'sources': {
            'tw_source_dir': str(tmp_path / 'tw-source'),
            'tw_prices_dir': str(tmp_path / 'tw-prices'),
            'us_dir': str(tmp_path / 'us'),
        },
    }
    cfg_path = tmp_path / 'daily-update.json'
    cfg_path.write_text(json.dumps(cfg_dict), encoding='utf-8')
    cfg_path.chmod(0o600)

    rc = daily_main(['--config', str(cfg_path), '--preflight'])
    assert rc == 0
    preflight = json.loads(capsys.readouterr().out)
    assert preflight['status'] == 'ready'
    assert preflight['delivery_mode'] == 'web_only'

    status = run_daily_update(cfg_dict, refresh=False, builder=builder_for(tmp_path, []))
    assert status['status'] == 'complete'
    assert status['website']['status'] == 'published_local'
    assert status['channels'] == {
        'gmail': {'status': 'disabled'},
        'telegram': {'status': 'disabled'},
        'line': {'status': 'disabled'},
        'notion': {'status': 'disabled'},
    }


def test_invalid_delivery_mode_is_rejected(tmp_path):
    cfg = {
        'schema': 'daily-update-v1',
        'delivery_mode': 'invalid_mode',
        'state_dir': str(tmp_path / 'state'),
        'output_root': str(tmp_path / 'outputs'),
        'sources': {'tw_source_dir': 'tw-source', 'tw_prices_dir': 'tw-prices', 'us_dir': 'us'},
    }
    with pytest.raises(ValueError):
        run_daily_update(cfg, refresh=False, builder=builder_for(tmp_path, []))


def test_prune_old_run_bundles_removes_superseded_sqlite_while_keeping_reports(tmp_path):
    counter = iter(range(1, 5))

    def report_builder(*, output_dir, **kwargs):
        idx = next(counter)
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True, mode=0o700)
        wb = bundle(out / 'daily-web-bundle.sqlite3', identity=f'snap-{idx}', tw='2026-11-16', us='2026-11-13')
        xlsx = out / f'report-{idx}.xlsx'
        xlsx.write_bytes(b'xlsx-' + str(idx).encode('ascii'))
        return {'snapshot_id': f'snap-{idx}', 'markets': {'TW': '2026-11-16'}, 'web_bundle_path': str(wb)}

    cfg = {
        'schema': 'daily-update-v1',
        'delivery_mode': 'web_only',
        'prune_old_run_bundles': True,
        'state_dir': str(tmp_path / 'state'),
        'output_root': str(tmp_path / 'outputs'),
        'sources': {'tw_source_dir': 'tw-source', 'tw_prices_dir': 'tw-prices', 'us_dir': 'us'},
    }

    t1 = datetime(2026, 11, 16, 8, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 11, 16, 9, 0, tzinfo=timezone.utc)
    assert run_daily_update(cfg, now=t1, refresh=False, builder=report_builder)['status'] == 'complete'
    assert run_daily_update(cfg, now=t2, refresh=False, builder=report_builder)['status'] == 'complete'

    runs = sorted((tmp_path / 'outputs' / 'runs').iterdir())
    assert len(runs) == 2
    assert not (runs[0] / 'daily-web-bundle.sqlite3').exists()
    assert (runs[0] / 'report-1.xlsx').is_file()
    assert (runs[1] / 'daily-web-bundle.sqlite3').is_file()
    assert (runs[1] / 'report-2.xlsx').is_file()
    with sqlite3.connect(tmp_path / 'outputs' / 'daily-web-bundle.sqlite3') as conn:
        snap = conn.execute("SELECT value FROM meta WHERE key = 'snapshot_id'").fetchone()[0]
    assert snap == 'snap-2'
