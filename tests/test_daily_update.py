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


def test_prune_old_daily_sources_protects_active_metadata_and_seeds(tmp_path):
    from daily_stock_report.daily_update import prune_old_daily_sources

    sync_root = tmp_path / 'daily-sources'
    sync_root.mkdir(mode=0o700)
    # Create 4 dated US dirs, 3 US-ETF dirs, 4 TW dirs (mix of -fast and plain), 3 TW-EXTRAS, plus a non-dated seed dir
    for name in (
        'US-2026-11-16', 'US-2026-11-17', 'US-2026-11-18', 'US-2026-11-19',
        'US-ETF-2026-11-17', 'US-ETF-2026-11-18', 'US-ETF-2026-11-19',
        'TW-2026-11-16-fast', 'TW-2026-11-17', 'TW-2026-11-18', 'TW-2026-11-19',
        'TW-EXTRAS-2026-11-17', 'TW-EXTRAS-2026-11-18', 'TW-EXTRAS-2026-11-19',
        'us-verification-20261112-v1',
    ):
        (sync_root / name).mkdir(mode=0o700)
    (sync_root / 'TW-2026-11-17' / 'source').mkdir(mode=0o700)
    # Kept US-2026-11-19 points metadata-source.json at US-2026-11-16 -> must protect US-2026-11-16!
    save_private_json(
        sync_root / 'US-2026-11-19' / 'metadata-source.json',
        {'schema': 'us-prior-metadata-source-v1', 'directory': str(sync_root / 'US-2026-11-16'), 'as_of': '2026-11-16'},
    )
    active_sources = {
        'tw_source_dir': str(sync_root / 'TW-2026-11-17' / 'source'),
        'us_dir': str(sync_root / 'US-2026-11-19'),
        'us_etf_dir': str(sync_root / 'US-ETF-2026-11-19'),
    }
    removed = prune_old_daily_sources(sync_root, active_sources=active_sources, keep=2)
    assert removed == ['TW-2026-11-16-fast', 'TW-EXTRAS-2026-11-17', 'US-2026-11-17', 'US-ETF-2026-11-17']
    assert (sync_root / 'US-2026-11-16').is_dir()  # Protected by metadata-source.json
    assert (sync_root / 'TW-2026-11-17').is_dir()  # Protected by active tw_source_dir parent
    assert (sync_root / 'us-verification-20261112-v1').is_dir()  # Non-dated seed untouched
    assert (sync_root / 'US-2026-11-18').is_dir() and (sync_root / 'US-2026-11-19').is_dir()


def test_prune_run_dirs_beyond_keep_and_skip_pruning_when_publication_held(tmp_path):
    sync_root = tmp_path / 'daily-sources'
    sync_root.mkdir(mode=0o700)
    for d in ('US-2026-11-16', 'US-2026-11-17', 'US-2026-11-18'):
        (sync_root / d).mkdir(mode=0o700)

    def make_builder(identity, tw, us):
        def _build(*, output_dir, **kwargs):
            out = Path(output_dir)
            out.mkdir(parents=True, exist_ok=True, mode=0o700)
            wb = bundle(out / 'daily-web-bundle.sqlite3', identity=identity, tw=tw, us=us)
            (out / 'report.xlsx').write_bytes(b'xlsx')
            return {'snapshot_id': identity, 'markets': {'TW': {'as_of': tw}, 'US': {'as_of': us}}, 'web_bundle_path': str(wb)}
        return _build

    cfg = {
        'schema': 'daily-update-v1',
        'delivery_mode': 'web_only',
        'prune_old_run_bundles': True,
        'keep_recent_run_dirs': 2,
        'prune_old_daily_sources': 2,
        'state_dir': str(tmp_path / 'state'),
        'sync_root': str(sync_root),
        'output_root': str(tmp_path / 'outputs'),
        'sources': {'tw_source_dir': 'tw-source', 'tw_prices_dir': 'tw-prices', 'us_dir': str(sync_root / 'US-2026-11-18')},
    }
    # Publish 3 times -> keeps only 2 run dirs and prunes oldest US-2026-11-16
    for i in range(1, 4):
        res = run_daily_update(
            cfg, now=datetime(2026, 11, 18, 8, i, tzinfo=timezone.utc),
            refresh=False, builder=make_builder(f'snap-{i}', '2026-11-18', '2026-11-18'),
        )
        assert res['status'] == 'complete'
    assert len(list((tmp_path / 'outputs' / 'runs').iterdir())) == 2
    assert not (sync_root / 'US-2026-11-16').exists()

    # Now add an old dir and run a held (older data) update -> must NOT prune!
    (sync_root / 'US-2026-11-15').mkdir(mode=0o700)
    held = run_daily_update(
        cfg, now=datetime(2026, 11, 18, 9, 0, tzinfo=timezone.utc),
        refresh=False, builder=make_builder('snap-old', '2026-11-17', '2026-11-17'),
    )
    assert held['website']['status'] == 'held_older_data'
    assert (sync_root / 'US-2026-11-15').is_dir()


def test_unchanged_sources_short_circuit_redundant_rebuild_in_web_only_mode(tmp_path):
    tw_src = tmp_path / 'tw-src'
    us_dir = tmp_path / 'us-dir'
    tw_src.mkdir(mode=0o700)
    us_dir.mkdir(mode=0o700)
    save_private_json(tw_src / 'plan.json', {'as_of': '2026-11-19'})
    save_private_json(us_dir / 'identity.json', {'as_of': '2026-11-18'})
    sources = {'tw_source_dir': str(tw_src), 'tw_prices_dir': str(tw_src), 'us_dir': str(us_dir)}
    cfg = {
        'schema': 'daily-update-v1',
        'delivery_mode': 'web_only',
        'state_dir': str(tmp_path / 'state'),
        'output_root': str(tmp_path / 'outputs'),
        'sources': sources,
    }
    build_calls = []

    def build(**kwargs):
        build_calls.append(kwargs)
        out = Path(kwargs['output_dir'])
        out.mkdir(parents=True, exist_ok=True, mode=0o700)
        wb = bundle(out / 'daily-web-bundle.sqlite3', identity='snap-unchanged', tw='2026-11-19', us='2026-11-18')
        return {'snapshot_id': 'snap-unchanged', 'web_bundle_path': str(wb),
                'markets': {'TW': {'as_of': '2026-11-19'}, 'US': {'as_of': '2026-11-18'}}}

    first = run_daily_update(cfg, refresh=True, syncer=lambda *_, **__: dict(sources), builder=build,
                             now=datetime(2026, 11, 20, 1, 30, tzinfo=timezone.utc))
    assert first['status'] == 'complete' and first['website']['status'] == 'published_local'
    assert len(build_calls) == 1

    # Second slot with identical sources skips heavy builder cleanly.
    second = run_daily_update(cfg, refresh=True, syncer=lambda *_, **__: dict(sources),
                              builder=lambda **_: pytest.fail('must short-circuit unchanged build'),
                              now=datetime(2026, 11, 20, 7, 30, tzinfo=timezone.utc))
    assert second['status'] == 'complete'
    assert second['website']['status'] == 'unchanged_retained'
    assert second['snapshot_id'] == 'snap-unchanged'
    assert second['markets'] == {'TW': {'as_of': '2026-11-19'}, 'US': {'as_of': '2026-11-18'}}

    # Explicit force_rebuild=True bypasses short-circuit.
    third = run_daily_update(cfg, refresh=True, force_rebuild=True, syncer=lambda *_, **__: dict(sources),
                             builder=build, now=datetime(2026, 11, 20, 9, 30, tzinfo=timezone.utc))
    assert third['status'] == 'complete' and third['website']['status'] == 'published_local'
    assert len(build_calls) == 2


def test_held_runs_prune_superseded_sqlite_clean_failed_builds_and_short_circuit_unchanged_held_sources(tmp_path, monkeypatch):
    import daily_stock_report.daily_update as du

    sync_root = tmp_path / 'daily-sources'
    tw_src = sync_root / 'TW-2026-11-27' / 'source'
    us_dir = sync_root / 'US-2026-11-25'
    old_us_dir = sync_root / 'US-2026-11-20'
    for d in (tw_src, us_dir, old_us_dir):
        d.mkdir(parents=True, mode=0o700)
    save_private_json(tw_src / 'plan.json', {'as_of': '2026-11-27'})
    save_private_json(us_dir / 'identity.json', {'as_of': '2026-11-25'})

    sources = {'tw_source_dir': str(tw_src), 'tw_prices_dir': str(tw_src), 'us_dir': str(us_dir)}
    cfg = {
        'schema': 'daily-update-v1',
        'delivery_mode': 'web_only',
        'prune_old_run_bundles': True,
        'prune_old_daily_sources': 1,
        'state_dir': str(tmp_path / 'state'),
        'sync_root': str(sync_root),
        'output_root': str(tmp_path / 'outputs'),
        'sources': sources,
    }

    def build_published(**kwargs):
        out = Path(kwargs['output_dir'])
        out.mkdir(parents=True, exist_ok=True, mode=0o700)
        wb = bundle(out / 'daily-web-bundle.sqlite3', identity='snap-good-1', tw='2026-11-27', us='2026-11-25')
        (out / 'good-1.xlsx').write_bytes(b'xlsx-1')
        return {'snapshot_id': 'snap-good-1', 'web_bundle_path': str(wb),
                'markets': {'TW': {'as_of': '2026-11-27'}, 'US': {'as_of': '2026-11-25'}}}

    r1 = run_daily_update(cfg, refresh=True, syncer=lambda *_, **__: dict(sources), builder=build_published,
                          now=datetime(2026, 11, 27, 9, 30, tzinfo=timezone.utc))
    assert r1['status'] == 'complete' and r1['website']['status'] == 'published_local'
    assert not old_us_dir.exists()

    # Re-create an older daily-source dir; next run changes sources and produces a held snapshot.
    protected_during_hold = sync_root / 'US-2026-11-24'
    protected_during_hold.mkdir(mode=0o700)
    us_dir_next = sync_root / 'US-2026-11-27'
    us_dir_next.mkdir(mode=0o700)
    save_private_json(us_dir_next / 'identity.json', {'as_of': '2026-11-27'})
    held_sources = {**sources, 'us_dir': str(us_dir_next)}
    held_builds = []

    def build_held(**kwargs):
        held_builds.append(kwargs['output_dir'])
        out = Path(kwargs['output_dir'])
        out.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Older TW date triggers held_older_data deterministically.
        wb = bundle(out / 'daily-web-bundle.sqlite3', identity='snap-held-1', tw='2026-11-26', us='2026-11-27')
        (out / 'held-1.xlsx').write_bytes(b'xlsx-held')
        return {'snapshot_id': 'snap-held-1', 'web_bundle_path': str(wb),
                'markets': {'TW': {'as_of': '2026-11-26'}, 'US': {'as_of': '2026-11-27'}}}

    r2 = run_daily_update(cfg, refresh=True, syncer=lambda *_, **__: dict(held_sources), builder=build_held,
                          now=datetime(2026, 11, 28, 1, 30, tzinfo=timezone.utc))
    assert r2['status'] == 'attention_required'
    assert r2['website']['status'] == 'held_older_data'
    assert len(held_builds) == 1
    # Superseded run[0] SQLite must be pruned even when held, while keeping xlsx & protecting daily-sources!
    run_dirs = sorted((tmp_path / 'outputs' / 'runs').iterdir())
    assert len(run_dirs) == 2
    assert not (run_dirs[0] / 'daily-web-bundle.sqlite3').exists()
    assert (run_dirs[0] / 'good-1.xlsx').is_file()
    assert (run_dirs[1] / 'daily-web-bundle.sqlite3').is_file()
    assert protected_during_hold.is_dir()

    # Subsequent scheduled slot with identical held sources short-circuits without rebuilding 370MB SQLite!
    r3 = run_daily_update(
        cfg, refresh=True, syncer=lambda *_, **__: dict(held_sources),
        builder=lambda **_: pytest.fail('must short-circuit unchanged held build'),
        now=datetime(2026, 11, 28, 7, 30, tzinfo=timezone.utc),
    )
    assert r3['status'] == 'attention_required'
    assert r3['website']['status'] == 'held_older_data'
    assert r3['snapshot_id'] == 'snap-held-1'

    # If a forced build fails mid-way after writing partial SQLite / .tmp files, partial bundles are cleaned up!
    def build_crash(**kwargs):
        out = Path(kwargs['output_dir'])
        out.mkdir(parents=True, exist_ok=True, mode=0o700)
        (out / 'daily-web-bundle.sqlite3').write_bytes(b'partial-sqlite-bytes')
        (out / '.daily-web-bundle.sqlite3.abc.tmp').write_bytes(b'partial-tmp-bytes')
        raise RuntimeError('ENOSPC simulated')

    r4 = run_daily_update(cfg, refresh=True, force_rebuild=True, syncer=lambda *_, **__: dict(held_sources),
                          builder=build_crash, now=datetime(2026, 11, 28, 9, 30, tzinfo=timezone.utc))
    assert r4['status'] == 'failed' and r4['error_code'] == 'build_failed'
    for rd in (tmp_path / 'outputs' / 'runs').iterdir():
        assert not list(rd.glob('*.tmp'))
    crashed_dir = sorted((tmp_path / 'outputs' / 'runs').iterdir())[-1]
    assert not (crashed_dir / 'daily-web-bundle.sqlite3').exists()

    # Bumping HISTORY_GUARD_VERSION invalidates last-held-fingerprint automatically and publishes cleanly!
    monkeypatch.setattr(du, 'HISTORY_GUARD_VERSION', 'history-guard-test-bump')

    def build_recovered(**kwargs):
        out = Path(kwargs['output_dir'])
        out.mkdir(parents=True, exist_ok=True, mode=0o700)
        wb = bundle(out / 'daily-web-bundle.sqlite3', identity='snap-good-2', tw='2026-11-30', us='2026-11-27')
        (out / 'good-2.xlsx').write_bytes(b'xlsx-2')
        return {'snapshot_id': 'snap-good-2', 'web_bundle_path': str(wb),
                'markets': {'TW': {'as_of': '2026-11-30'}, 'US': {'as_of': '2026-11-27'}}}

    r5 = run_daily_update(cfg, refresh=True, syncer=lambda *_, **__: dict(held_sources), builder=build_recovered,
                          now=datetime(2026, 11, 30, 9, 30, tzinfo=timezone.utc))
    assert r5['status'] == 'complete' and r5['website']['status'] == 'published_local'
    assert not (tmp_path / 'state' / 'last-held-fingerprint.json').exists()



def test_audit_b_relisted_bundle_recovers_from_prior_held_state_and_isolates_unrelated_truncation(tmp_path):
    sessions_old = ['2026-12-01', '2026-12-02']
    sessions_new = ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04']

    def bar(day):
        return [day, '30', '31', '29', '30', 1000, True, '30', True]

    def make_relist_bundle(path, identity, sessions, us_rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as con:
            con.execute('CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            con.executemany('INSERT INTO meta VALUES (?, ?)', [
                ('snapshot_id', identity),
                ('as_of_TW', sessions[-1]),
                ('as_of_US', sessions[-1]),
                ('is_full_market_complete', '1'),
                ('sessions_TW', json.dumps(sessions)),
                ('sessions_US', json.dumps(sessions)),
            ])
            con.execute('CREATE TABLE stocks (market TEXT, symbol TEXT, kind TEXT, listed_on TEXT)')
            con.execute('CREATE TABLE candles (market TEXT, symbol TEXT, series_json TEXT)')
            base = [
                ('TW', '2330', 'common_stock', '1994-09-05', [bar(d) for d in sessions]),
                ('TW', 'IX0001', 'index', None, [bar(d) for d in sessions]),
                ('US', 'QQQ', 'index', '1999-03-10', [bar(d) for d in sessions]),
            ]
            for market, sym, kind, listed_on, bars in base + us_rows:
                con.execute('INSERT INTO stocks VALUES (?, ?, ?, ?)', (market, sym, kind, listed_on))
                con.execute('INSERT INTO candles VALUES (?, ?, ?)', (market, sym, json.dumps(bars)))
        path.chmod(0o600)
        return path

    preflight_sources(tmp_path)
    cfg = {
        **config(tmp_path),
        'delivery_mode': 'web_only',
        'prune_old_run_bundles': True,
    }
    sources = {
        'tw_source_dir': str(tmp_path / 'tw-source'),
        'tw_prices_dir': str(tmp_path / 'tw-prices'),
        'us_dir': str(tmp_path / 'us'),
    }
    save_private_json(tmp_path / 'state' / 'current-sources.json', {'schema': 'daily-current-sources-v1', 'sources': sources}, replace=True)

    # 1. Seed published 12/02 bundle where PBT has 1980-10-24 and NVDA has 1999-01-22
    make_relist_bundle(
        tmp_path / 'outputs' / 'daily-web-bundle.sqlite3',
        'snap-1202',
        sessions_old,
        [
            ('US', 'PBT', 'common_stock', '1980-10-24', [bar(d) for d in sessions_old]),
            ('US', 'NVDA', 'common_stock', '1999-01-22', [bar(d) for d in sessions_old]),
        ],
    )
    # Pre-seed a stale last-held-fingerprint from an older guard version (simulating 12/04 held state on Railway)
    save_private_json(
        tmp_path / 'state' / 'last-held-fingerprint.json',
        {
            'schema': 'daily-held-fingerprint-v1',
            'fingerprint': '0' * 64,
            'snapshot_id': 'snap-1204',
            'website': {'status': 'held_history_regression', 'snapshot_id': 'snap-1202'},
        },
        replace=True,
    )

    # 2. If NVDA genuinely truncates alongside PBT's valid relisting, publication stays held and ONLY blames NVDA!
    def build_mixed(**kwargs):
        out = Path(kwargs['output_dir'])
        wb = make_relist_bundle(
            out / 'daily-web-bundle.sqlite3',
            'snap-mixed',
            sessions_new,
            [
                ('US', 'PBT', 'common_stock', '2026-12-02', [bar('2026-12-02'), bar('2026-12-03'), bar('2026-12-04')]),
                ('US', 'NVDA', 'common_stock', '1999-01-22', [bar('2026-12-03'), bar('2026-12-04')]),
            ],
        )
        return {'snapshot_id': 'snap-mixed', 'web_bundle_path': str(wb), 'markets': {'TW': {'as_of': '2026-12-04'}, 'US': {'as_of': '2026-12-04'}}}

    r_mixed = run_daily_update(cfg, refresh=False, send=False, builder=build_mixed, now=datetime(2026, 12, 7, 1, 0, tzinfo=timezone.utc))
    assert r_mixed['status'] == 'attention_required'
    assert r_mixed['website']['status'] == 'held_history_regression'
    assert r_mixed['website']['regression_summary']['markets']['US']['sample_symbols'] == ['NVDA']

    # 3. Offline startup_rebuild (refresh=False, send=False) with valid PBT relisting + intact NVDA publishes cleanly and clears held state!
    def build_clean_1204(**kwargs):
        out = Path(kwargs['output_dir'])
        wb = make_relist_bundle(
            out / 'daily-web-bundle.sqlite3',
            'snap-1204',
            sessions_new,
            [
                ('US', 'PBT', 'common_stock', '2026-12-02', [bar('2026-12-02'), bar('2026-12-03'), bar('2026-12-04')]),
                ('US', 'NVDA', 'common_stock', '1999-01-22', [bar(d) for d in sessions_new]),
            ],
        )
        return {'snapshot_id': 'snap-1204', 'web_bundle_path': str(wb), 'markets': {'TW': {'as_of': '2026-12-04'}, 'US': {'as_of': '2026-12-04'}}}

    r_ok = run_daily_update(cfg, refresh=False, send=False, builder=build_clean_1204, now=datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc))
    assert r_ok['status'] == 'complete'
    assert r_ok['website']['status'] == 'published_local'
    assert r_ok['website']['snapshot_id'] == 'snap-1204'
    assert not (tmp_path / 'state' / 'last-held-fingerprint.json').exists()
    assert (tmp_path / 'state' / 'last-published-fingerprint.json').is_file()


def test_held_candidate_never_delivers_any_report(tmp_path, monkeypatch):
    from daily_stock_report import daily_update
    cfg = config(tmp_path)
    credentials(Path(cfg['gmail_credentials']))
    monkeypatch.setattr(daily_update, 'publish_website_bundle', lambda *a, **kw: {
        'snapshot_id': 'prior', 'status': 'held_history_regression',
    })

    def forbidden(*args, **kwargs):
        pytest.fail('The candidate snapshot was not published')

    status = run_daily_update(
        cfg, refresh=False, builder=builder_for(tmp_path, []),
        gmail_sender=forbidden, telegram_sender=forbidden, channel_sender=forbidden,
    )
    assert status['status'] == 'attention_required'
    assert set(entry['status'] for entry in status['channels'].values()) == {'held_website_release'}


def test_publication_holds_when_atomic_copy_has_no_room(tmp_path, monkeypatch):
    from collections import namedtuple
    from daily_stock_report import daily_update
    root = tmp_path / "outputs"
    first = bundle(tmp_path / "prior.sqlite", "prior")
    publish_website_bundle(first, root, snapshot_id="prior")
    candidate = bundle(tmp_path / "new.sqlite", "new")
    monkeypatch.setattr(daily_update.shutil, "disk_usage", lambda _: namedtuple("Disk", "free")(0))
    assert publish_website_bundle(candidate, root, snapshot_id="new") == {
        "status": "held_insufficient_storage", "snapshot_id": "prior",
    }
    with sqlite3.connect(root / "daily-web-bundle.sqlite3") as db:
        assert db.execute("SELECT value FROM meta WHERE key='snapshot_id'").fetchone() == ("prior",)
