"""Daily publication and per-channel delivery keep user-visible progress recoverable."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

import pytest

from daily_stock_report.daily_update import publish_website_bundle, run_daily_update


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


def test_symlink_destinations_are_rejected(tmp_path):
    source = bundle(tmp_path/'run'/'daily-web-bundle.sqlite3')
    target = tmp_path/'target'; target.mkdir()
    link = tmp_path/'link'; link.symlink_to(target, target_is_directory=True)
    with pytest.raises(ValueError):
        publish_website_bundle(source, link, snapshot_id='result-1')
