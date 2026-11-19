"""No-network regressions for imported cloud cache readiness and repair."""
import json
import os
import stat
from pathlib import Path

import pytest

from daily_stock_report.cloud_runtime import ensure_cloud_layout, write_cloud_daily_config
from daily_stock_report.market_data.acquisition_io import save_private_json


@pytest.fixture
def seeded_cloud(tmp_path):
    layout = ensure_cloud_layout(tmp_path / 'volume')
    root = Path(layout['local_root'])
    sources = {
        'tw_source_dir': str(root / 'tw-verification-source-20261113-v1'),
        'tw_prices_dir': str(root / 'tw-prices-20261113-v1'),
        'us_dir': str(root / 'daily-sources/US-2026-11-13'),
        'us_etf_dir': str(root / 'daily-sources/US-ETF-2026-11-13'),
    }
    for value in sources.values():
        Path(value).mkdir(parents=True, mode=0o700)
    save_private_json(Path(sources['tw_source_dir']) / 'plan.json', {'as_of': '2026-11-13', 'calendar': ['2026-11-13']})
    save_private_json(Path(sources['tw_source_dir']) / 'stock-info.json', {'data': []})
    save_private_json(Path(sources['tw_prices_dir']) / 'identity.json', {'schema': 'tw-raw-collection-v1'})
    save_private_json(Path(sources['us_dir']) / 'identity.json', {'schema': 'us-raw-verification-v1', 'as_of': '2026-11-13'})
    save_private_json(Path(sources['us_etf_dir']) / 'tickers-XNAS-000.json', {'results': []})
    key = Path(layout['creds_dir']) / 'keys.json'
    save_private_json(key, {'MASSIVE_API_KEY': 'fixture-massive-secret', 'FUGLE_API_KEY': 'fixture-fugle-secret'})
    path = write_cloud_daily_config(root, layout, existing_sources=sources)
    config = json.loads(path.read_text())
    config['cloud_import_root'] = str(root)
    return config, root


def codes(report):
    return {item['code'] for item in report['issue_codes']}


def test_readonly_inspection_and_idempotent_tightening(seeded_cloud):
    from daily_stock_report.daily_inputs import inspect_daily_inputs, prepare_cloud_daily_inputs
    config, root = seeded_cloud
    key = Path(config['market_data_credentials'])
    original = key.read_bytes()
    key.chmod(0o644)
    assert 'file_permissions' in codes(inspect_daily_inputs(config))
    assert key.stat().st_mode & 0o777 == 0o644
    result = prepare_cloud_daily_inputs(config)
    assert result['status'] == 'ready' and result['repairs']['permissions'] == 1
    assert key.read_bytes() == original and key.stat().st_mode & 0o777 == 0o600
    assert inspect_daily_inputs(config)['ready']
    assert not any(prepare_cloud_daily_inputs(config)['repairs'].values())


def test_metadata_locator_and_both_companion_levels(seeded_cloud):
    from daily_stock_report.daily_inputs import inspect_daily_inputs, prepare_cloud_daily_inputs
    config, root = seeded_cloud
    target = root / 'us-verification-20261112-v1'
    target.mkdir(mode=0o700)
    save_private_json(target / 'identity.json', {'schema': 'us-raw-verification-v1', 'as_of': '2026-11-12'})
    pointer = Path(config['sources']['us_dir']) / 'metadata-source.json'
    prior = {'schema': 'us-prior-metadata-source-v1', 'as_of': '2026-11-12', 'directory': '/Users/fixture/data/local/' + target.name}
    save_private_json(pointer, prior)
    companions = [root / 'us-etf-metadata', root / 'daily-sources/us-etf-metadata']
    for p in companions:
        p.mkdir(mode=0o700)
        save_private_json(p / 'tickers-old.json', {'results': []})
        (p / 'tickers-old.json').chmod(0o644)
    assert not inspect_daily_inputs(config)['ready']
    result = prepare_cloud_daily_inputs(config)
    assert result['repairs']['metadata_locators'] == 1
    assert json.loads(pointer.read_text()) == {**prior, 'directory': str(target)}
    assert all((p / 'tickers-old.json').stat().st_mode & 0o777 == 0o600 for p in companions)
    assert inspect_daily_inputs(config)['ready']


@pytest.mark.parametrize('target_date,expected', [(None, 'metadata_source_missing'), ('2026-11-11', 'metadata_identity_mismatch')])
def test_missing_or_wrong_metadata_blocks_before_any_repair(seeded_cloud, target_date, expected):
    from daily_stock_report.daily_inputs import DailyInputError, prepare_cloud_daily_inputs
    config, root = seeded_cloud
    key = Path(config['market_data_credentials'])
    key.chmod(0o644)
    target = root / 'us-verification-20261112-v1'
    if target_date:
        target.mkdir(mode=0o700)
        save_private_json(target / 'identity.json', {'schema': 'us-raw-verification-v1', 'as_of': target_date})
    pointer = Path(config['sources']['us_dir']) / 'metadata-source.json'
    prior = {'schema': 'us-prior-metadata-source-v1', 'as_of': '2026-11-12', 'directory': '/Users/fixture/' + target.name}
    save_private_json(pointer, prior)
    with pytest.raises(DailyInputError) as caught:
        prepare_cloud_daily_inputs(config)
    assert caught.value.code == expected
    assert key.stat().st_mode & 0o777 == 0o644
    assert json.loads(pointer.read_text()) == prior


@pytest.mark.parametrize('unsafe', ['web', 'outputs', 'daily-update-state', '.', 'daily-sources', '../outside'])
def test_cloud_scope_rejected_without_mutating_files(seeded_cloud, unsafe):
    from daily_stock_report.daily_inputs import DailyInputError, prepare_cloud_daily_inputs
    config, root = seeded_cloud
    key = Path(config['market_data_credentials'])
    key.chmod(0o644)
    config['sources']['tw_source_dir'] = str(root / unsafe)
    with pytest.raises(DailyInputError):
        prepare_cloud_daily_inputs(config)
    assert key.stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize('kind', ['symlink', 'hardlink', 'fifo'])
def test_non_regular_or_shared_source_files_rejected(seeded_cloud, tmp_path, kind):
    from daily_stock_report.daily_inputs import DailyInputError, prepare_cloud_daily_inputs
    config, root = seeded_cloud
    key = Path(config['market_data_credentials'])
    key.chmod(0o644)
    path = Path(config['sources']['us_dir']) / 'bad.json'
    outside = tmp_path / 'outside.json'
    outside.write_text('unchanged')
    if kind == 'symlink': path.symlink_to(outside)
    elif kind == 'hardlink': os.link(outside, path)
    else: os.mkfifo(path)
    with pytest.raises(DailyInputError):
        prepare_cloud_daily_inputs(config)
    assert outside.read_text() == 'unchanged'
    assert key.stat().st_mode & 0o777 == 0o644


def test_current_sources_are_checked_and_not_silently_discarded(seeded_cloud):
    from daily_stock_report.daily_inputs import inspect_daily_inputs, prepare_cloud_daily_inputs
    config, root = seeded_cloud
    active = root / 'daily-sources/US-2026-11-16'
    active.mkdir(mode=0o700)
    save_private_json(active / 'identity.json', {'as_of': '2026-11-16', 'schema': 'us-raw-verification-v1'})
    save_private_json(active / 'day-2026-11-16.json', {})
    raw = (active / 'day-2026-11-16.json').read_bytes()
    (active / 'day-2026-11-16.json').chmod(0o644)
    pointer = Path(config['state_dir']) / 'current-sources.json'
    save_private_json(pointer, {'schema': 'daily-current-sources-v1', 'sources': {**config['sources'], 'us_dir': str(active)}})
    assert not inspect_daily_inputs(config)['ready']
    prepare_cloud_daily_inputs(config)
    assert pointer.is_file() and (active / 'day-2026-11-16.json').read_bytes() == raw
    assert inspect_daily_inputs(config)['ready']


@pytest.mark.parametrize('content', ['{}', '{"MASSIVE_API_KEY": "a", "FUGLE_API_KEY": "bad key"}', '{"MASSIVE_API_KEY":"a","MASSIVE_API_KEY":"b"}'])
def test_invalid_credentials_are_safe_and_offline_does_not_need_keys(seeded_cloud, content):
    from daily_stock_report.daily_inputs import inspect_daily_inputs
    config, root = seeded_cloud
    key = Path(config['market_data_credentials'])
    key.write_text(content)
    report = inspect_daily_inputs(config)
    assert not report['ready'] and not report['market_data_credentials_valid']
    assert 'bad key' not in json.dumps(report) and str(root) not in json.dumps(report)
    offline = inspect_daily_inputs(config, refresh=False)
    assert offline['ready'] and offline['market_data_credentials_valid'] is None


def test_error_vocabulary_does_not_accept_secret_payloads():
    from daily_stock_report.daily_inputs import DailyInputError
    error = DailyInputError('fixture-secret-value', '/private/fixture-secret')
    assert 'fixture-secret' not in str(error)


def test_readonly_rechecks_permissions_after_open(seeded_cloud, monkeypatch):
    from daily_stock_report.daily_inputs import inspect_daily_inputs
    config, root = seeded_cloud
    key = Path(config['market_data_credentials'])
    original = os.open
    def race(path, flags, *args, **kwargs):
        if Path(path).name == 'keys.json':
            key.chmod(0o644)
        return original(path, flags, *args, **kwargs)
    monkeypatch.setattr(os, 'open', race)
    report = inspect_daily_inputs(config)
    assert not report['ready'] and 'file_permissions' in codes(report)


@pytest.mark.parametrize('can_repair', [False, True])
def test_foreign_owner_is_adopted_only_when_privileged(seeded_cloud, monkeypatch, can_repair):
    import daily_stock_report.daily_inputs as inputs
    config, root = seeded_cloud
    key = Path(config['market_data_credentials'])
    original_bytes = key.read_bytes()
    inode = key.stat().st_ino
    repaired = []
    old_lstat, old_fstat, old_chown = Path.lstat, os.fstat, os.fchown
    def altered(info):
        if info.st_ino == inode and not repaired:
            values = list(info)
            values[stat.ST_UID] = info.st_uid + 12345
            return os.stat_result(values)
        return info
    monkeypatch.setattr(Path, 'lstat', lambda path: altered(old_lstat(path)))
    monkeypatch.setattr(os, 'fstat', lambda fd: altered(old_fstat(fd)))
    def fake_chown(fd, uid, gid):
        if old_fstat(fd).st_ino == inode:
            repaired.append((uid, gid))
        else:
            old_chown(fd, uid, gid)
    monkeypatch.setattr(os, 'fchown', fake_chown)
    monkeypatch.setattr(inputs, '_can_change_owner', lambda: can_repair)
    assert 'file_owner_mismatch' in codes(inputs.inspect_daily_inputs(config))
    if can_repair:
        result = inputs.prepare_cloud_daily_inputs(config)
        assert result['repairs']['ownership'] == 1 and repaired == [(os.getuid(), os.getgid())]
    else:
        with pytest.raises(inputs.DailyInputError, match='owner_repair_denied'):
            inputs.prepare_cloud_daily_inputs(config)
        assert not repaired
    assert key.read_bytes() == original_bytes


def test_tw_implicit_extras_are_prepared(seeded_cloud):
    from daily_stock_report.daily_inputs import prepare_cloud_daily_inputs
    config, root = seeded_cloud
    extras = root / 'tw-extras-20261113-v1'
    extras.mkdir(mode=0o700)
    save_private_json(extras / 'raw.json', {})
    (extras / 'raw.json').chmod(0o644)
    assert prepare_cloud_daily_inputs(config)['repairs']['permissions'] == 1


def test_future_prior_metadata_is_rejected(seeded_cloud):
    from daily_stock_report.daily_inputs import DailyInputError, prepare_cloud_daily_inputs
    config, root = seeded_cloud
    target = root / 'us-verification-20261117-v1'
    target.mkdir(mode=0o700)
    save_private_json(target / 'identity.json', {'schema': 'us-raw-verification-v1', 'as_of': '2026-11-17'})
    save_private_json(Path(config['sources']['us_dir']) / 'metadata-source.json', {
        'schema': 'us-prior-metadata-source-v1', 'as_of': '2026-11-17', 'directory': str(target),
    })
    with pytest.raises(DailyInputError, match='metadata_identity_mismatch'):
        prepare_cloud_daily_inputs(config)


def test_wrong_configuration_schema_is_rejected_before_repair(seeded_cloud):
    from daily_stock_report.daily_inputs import DailyInputError, prepare_cloud_daily_inputs
    config, root = seeded_cloud
    key = Path(config['market_data_credentials'])
    key.chmod(0o644)
    config['schema'] = 'unknown'
    with pytest.raises(DailyInputError, match='configuration_invalid'):
        prepare_cloud_daily_inputs(config)
    assert key.stat().st_mode & 0o777 == 0o644


def test_real_preparation_then_publish_without_network(seeded_cloud, tmp_path):
    from daily_stock_report.daily_update import run_daily_update
    from tests.test_daily_update import builder_for
    config, root = seeded_cloud
    key = Path(config['market_data_credentials'])
    original = key.read_bytes()
    key.chmod(0o644)
    fetched, built = [], []
    def syncer(cfg, **kwargs):
        assert key.stat().st_mode & 0o777 == 0o600
        fetched.append(1)
        return cfg['sources']
    result = run_daily_update(config, syncer=syncer, builder=builder_for(tmp_path, built))
    assert result['status'] == 'complete' and result['website']['status'] == 'published_local'
    assert result['preparation']['repairs']['permissions'] == 1
    assert fetched == [1] and len(built) == 1 and key.read_bytes() == original


def test_real_missing_metadata_blocks_fetch_and_preserves_website(seeded_cloud):
    from daily_stock_report.daily_update import run_daily_update
    config, root = seeded_cloud
    website = Path(config['output_root']) / 'daily-web-bundle.sqlite3'
    website.write_bytes(b'last-published-result')
    pointer = Path(config['sources']['us_dir']) / 'metadata-source.json'
    save_private_json(pointer, {'schema': 'us-prior-metadata-source-v1', 'as_of': '2026-11-12',
                               'directory': '/Users/fixture/us-verification-20261112-v1'})
    def forbidden(**kwargs):
        pytest.fail('blocked input must not fetch or build')
    result = run_daily_update(config, syncer=forbidden, builder=forbidden)
    assert result['status'] == 'failed' and result['error_code'] == 'preparation_failed'
    assert result['reason_code'] == 'metadata_source_missing' and result['role'] == 'us_metadata'
    assert website.read_bytes() == b'last-published-result'
    assert '/Users/' not in json.dumps(result) and 'fixture-fugle-secret' not in json.dumps(result)


def test_real_offline_cloud_run_uses_current_cache_without_keys(seeded_cloud, tmp_path):
    from daily_stock_report.daily_update import run_daily_update
    from tests.test_daily_update import builder_for
    config, root = seeded_cloud
    save_private_json(Path(config['state_dir']) / 'current-sources.json', {
        'schema': 'daily-current-sources-v1', 'sources': config['sources'],
    })
    Path(config['market_data_credentials']).unlink()
    def forbidden(**kwargs):
        pytest.fail('offline rebuild must not download')
    built = []
    result = run_daily_update(config, refresh=False, syncer=forbidden, builder=builder_for(tmp_path, built))
    assert result['status'] == 'complete' and len(built) == 1


def test_local_public_event_evidence_remains_supported_but_cloud_is_hardened(seeded_cloud):
    from daily_stock_report.daily_inputs import inspect_daily_inputs, prepare_cloud_daily_inputs
    config, root = seeded_cloud
    events = root / 'tw-official-events-20261114'
    events.mkdir(mode=0o755)
    events.chmod(0o755)
    public = events / 'twse_twt49u.json'
    public.write_text('{}')
    public.chmod(0o644)
    config['sources']['tw_events_dir'] = str(events)
    config.pop('cloud_import_root')
    assert inspect_daily_inputs(config)['ready']
    config['cloud_import_root'] = str(root)
    assert not inspect_daily_inputs(config)['ready']
    prepare_cloud_daily_inputs(config)
    assert public.read_text() == '{}'
    assert public.stat().st_mode & 0o777 == 0o600 and events.stat().st_mode & 0o777 == 0o700


def test_us_metadata_overrides_are_validated_by_daily_inputs(seeded_cloud):
    import hashlib
    from daily_stock_report.daily_inputs import inspect_daily_inputs

    config, root = seeded_cloud
    us_dir = Path(config['sources']['us_dir'])
    detail_name = 'details-' + hashlib.sha256(b'GM').hexdigest() + '.json'
    save_private_json(us_dir / detail_name, {'status': 'OK'})
    save_private_json(us_dir / 'metadata-overrides.json', {
        'schema': 'us-metadata-overrides-v1',
        'as_of_by_symbol': {'GM': '2026-11-13'},
    })
    assert inspect_daily_inputs(config)['ready'] is True

    # Missing referenced detail file fails readiness.
    (us_dir / detail_name).unlink()
    missing = inspect_daily_inputs(config)
    assert missing['ready'] is False
    assert missing['issue_codes'] == [{'code': 'metadata_source_missing', 'role': 'us_metadata'}]

    # Future override date beyond us_dir as_of fails readiness.
    save_private_json(us_dir / detail_name, {'status': 'OK'})
    save_private_json(us_dir / 'metadata-overrides.json', {
        'schema': 'us-metadata-overrides-v1',
        'as_of_by_symbol': {'GM': '2026-11-14'},
    }, replace=True)
    future = inspect_daily_inputs(config)
    assert future['ready'] is False
    assert future['issue_codes'] == [{'code': 'metadata_identity_mismatch', 'role': 'us_metadata'}]
