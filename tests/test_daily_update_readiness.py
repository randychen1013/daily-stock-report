"""Input preparation and locking stop import faults before expensive downloads."""

import errno
import fcntl
import json
from pathlib import Path

import pytest

from daily_stock_report import daily_update
from daily_stock_report.market_data.acquisition_io import save_private_json
from tests.test_daily_update import builder_for, bundle


def configuration(tmp_path, *, cloud=False):
    sources = {}
    for role, name in (("tw_source_dir", "tw-source"), ("tw_prices_dir", "tw-prices"), ("us_dir", "us")):
        directory = tmp_path / name
        directory.mkdir(mode=0o700)
        sources[role] = str(directory)
    save_private_json(Path(sources['tw_source_dir']) / 'plan.json', {
        'schema': 'tw-source-candidate-plan-v1', 'as_of': '2026-11-13',
        'calendar': ['2026-11-13'], 'universe': [], 'plan_sha256': 'a' * 64,
    })
    save_private_json(Path(sources['us_dir']) / 'identity.json', {
        'schema': 'us-raw-verification-v1', 'as_of': '2026-11-13',
        'sessions': ['2026-11-13'], 'exchanges': ['XNAS', 'XNYS', 'XASE'],
        'adjusted': True, 'include_otc': False,
    })
    keys = tmp_path / 'keys.json'
    save_private_json(keys, {'MASSIVE_API_KEY': 'fixture-massive-secret', 'FUGLE_API_KEY': 'fixture-fugle-secret'})
    cfg = {'schema': 'daily-update-v1', 'delivery_mode': 'web_only',
           'state_dir': str(tmp_path / ('daily-update-state' if cloud else 'state')),
           'output_root': str(tmp_path / 'outputs'),
           'market_data_credentials': str(keys), 'sources': sources}
    if cloud:
        cfg['cloud_import_root'] = str(tmp_path)
        cfg['sync_root'] = str(tmp_path / 'daily-sources')
    path = tmp_path / 'daily-update.json'
    save_private_json(path, cfg)
    return cfg, path


def inspection(*, ready=True, code='file_owner_mismatch', role='market_data_credentials'):
    return {'ready': ready, 'issue_codes': [] if ready else [{'code': code, 'role': role}],
            'source_directories_present': True, 'source_inputs_ready': True,
            'market_data_credentials_present': True, 'market_data_credentials_valid': ready}


def active_status(cfg):
    state = Path(cfg['state_dir'])
    state.mkdir(mode=0o700, exist_ok=True)
    output = Path(cfg['output_root'])
    output.mkdir(mode=0o700, exist_ok=True)
    status = output / 'daily-update-status.json'
    save_private_json(status, {'status': 'running', 'started_at': 'fixture-active-job'})
    return state, status, status.read_bytes()


def test_preflight_inspects_inputs_without_repair_or_rewriting_status(tmp_path, monkeypatch, capsys):
    cfg, path = configuration(tmp_path, cloud=True)
    _, status, before = active_status(cfg)
    calls = []
    monkeypatch.setattr(daily_update, 'inspect_daily_inputs', lambda config, *, refresh: calls.append((config, refresh)) or inspection(), raising=False)
    monkeypatch.setattr(daily_update, 'prepare_cloud_daily_inputs', lambda **_: pytest.fail('preflight must be read-only'), raising=False)

    assert daily_update.main(['--config', str(path), '--preflight']) == 0
    result = json.loads(capsys.readouterr().out)
    assert calls == [(cfg, True)]
    assert result['status'] == 'ready'
    assert result['source_inputs_ready'] is True
    assert result['market_data_credentials_valid'] is True
    assert result['issue_codes'] == []
    assert result['notification_credentials_present'] == {'gmail': None, 'telegram': None, 'line': None, 'notion': None}
    assert status.read_bytes() == before


def test_preflight_present_but_unreadable_credentials_are_not_ready(tmp_path, monkeypatch, capsys):
    _, path = configuration(tmp_path)
    monkeypatch.setattr(daily_update, 'inspect_daily_inputs', lambda config, *, refresh: inspection(ready=False), raising=False)

    assert daily_update.main(['--config', str(path), '--preflight']) == 1
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'attention_required'
    assert result['market_data_credentials_present'] is True
    assert result['market_data_credentials_valid'] is False
    assert result['issue_codes'] == [{'code': 'file_owner_mismatch', 'role': 'market_data_credentials'}]
    assert 'fixture-massive-secret' not in json.dumps(result)
    assert str(tmp_path) not in json.dumps(result)


def test_offline_preflight_passes_refresh_false_to_input_inspector(tmp_path, monkeypatch, capsys):
    _, path = configuration(tmp_path)
    seen = []
    monkeypatch.setattr(daily_update, 'inspect_daily_inputs', lambda config, *, refresh: seen.append(refresh) or inspection(), raising=False)
    assert daily_update.main(['--config', str(path), '--preflight', '--no-refresh']) == 0
    assert seen == [False]
    assert json.loads(capsys.readouterr().out)['refresh_enabled'] is False


def test_preparation_cli_holds_daily_lock_and_never_overwrites_running_status(tmp_path, monkeypatch, capsys):
    cfg, path = configuration(tmp_path, cloud=True)
    state, status, before = active_status(cfg)
    calls = []

    def prepare(config, *, refresh):
        with (state / '.daily.lock').open('a') as competing:
            with pytest.raises(BlockingIOError):
                fcntl.flock(competing, fcntl.LOCK_EX | fcntl.LOCK_NB)
        calls.append(('prepare', refresh))
        return {'status': 'ready', 'repairs': {'ownership': 2, 'permissions': 1, 'metadata_locators': 1}}

    monkeypatch.setattr(daily_update, 'prepare_cloud_daily_inputs', prepare, raising=False)
    monkeypatch.setattr(daily_update, 'inspect_daily_inputs', lambda config, *, refresh: calls.append(('inspect', refresh)) or inspection(), raising=False)
    monkeypatch.setattr(daily_update, 'run_daily_update', lambda *args, **kwargs: pytest.fail('preparation cannot download or build'))
    assert daily_update.main(['--config', str(path), '--prepare-cloud-inputs']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['schema'] == 'daily-update-preparation-v1'
    assert result['status'] == 'ready'
    assert result['repairs'] == {'ownership': 2, 'permissions': 1, 'metadata_locators': 1}
    assert calls == [('prepare', True), ('inspect', True)]
    assert status.read_bytes() == before


@pytest.mark.parametrize('flag,schema', [
    (None, 'daily-update-status-v1'),
    ('--prepare-cloud-inputs', 'daily-update-preparation-v1'),
])
def test_busy_daily_lock_is_safe_skip_and_preserves_active_status(tmp_path, monkeypatch, capsys, flag, schema):
    cfg, path = configuration(tmp_path, cloud=True)
    state, status, before = active_status(cfg)
    monkeypatch.setattr(daily_update, 'prepare_cloud_daily_inputs', lambda *args, **kwargs: pytest.fail('busy job cannot prepare'), raising=False)
    monkeypatch.setattr(daily_update, 'inspect_daily_inputs', lambda *args, **kwargs: pytest.fail('busy job cannot inspect'), raising=False)
    with (state / '.daily.lock').open('a') as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        args = ['--config', str(path)] + ([flag] if flag else [])
        assert daily_update.main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['schema'] == schema
    assert result['status'] == 'skipped'
    assert result['reason_code'] == 'already_running'
    assert status.read_bytes() == before


def test_cloud_run_prepares_and_inspects_under_lock_before_fetching(tmp_path, monkeypatch):
    cfg, _ = configuration(tmp_path, cloud=True)
    order = []
    real_builder = builder_for(tmp_path, [])

    def prepare(config, *, refresh):
        with (Path(cfg['state_dir']) / '.daily.lock').open('a') as competing:
            with pytest.raises(BlockingIOError):
                fcntl.flock(competing, fcntl.LOCK_EX | fcntl.LOCK_NB)
        order.append('prepare')
        return {'status': 'ready', 'repairs': {'ownership': 1, 'permissions': 0, 'metadata_locators': 0}}

    def inspect(config, *, refresh):
        order.append('inspect')
        return inspection()

    def syncer(config, *, now):
        order.append('fetch')
        return cfg['sources']

    def builder(**kwargs):
        order.append('build')
        return real_builder(**kwargs)

    monkeypatch.setattr(daily_update, 'prepare_cloud_daily_inputs', prepare, raising=False)
    monkeypatch.setattr(daily_update, 'inspect_daily_inputs', inspect, raising=False)
    result = daily_update.run_daily_update(cfg, syncer=syncer, builder=builder)
    assert result['status'] == 'complete'
    assert order == ['prepare', 'inspect', 'fetch', 'build']


def test_cloud_preparation_issue_keeps_previous_bundle_without_fetching(tmp_path, monkeypatch):
    cfg, _ = configuration(tmp_path, cloud=True)
    previous = bundle(Path(cfg['output_root']) / 'daily-web-bundle.sqlite3', 'previous')
    before = previous.read_bytes()
    monkeypatch.setattr(daily_update, 'prepare_cloud_daily_inputs', lambda config, *, refresh: {'status': 'ready', 'repairs': {}}, raising=False)
    monkeypatch.setattr(daily_update, 'inspect_daily_inputs', lambda config, *, refresh: inspection(ready=False), raising=False)
    result = daily_update.run_daily_update(cfg,
        syncer=lambda *args, **kwargs: pytest.fail('invalid inputs must not fetch'),
        builder=lambda **kwargs: pytest.fail('invalid inputs must not build'))
    assert result['status'] == 'failed'
    assert result['stage'] == 'preparation'
    assert result['error_code'] == 'preparation_failed'
    assert result['reason_code'] == 'file_owner_mismatch'
    assert result['role'] == 'market_data_credentials'
    assert result['website']['status'] == 'previous_result_retained'
    assert previous.read_bytes() == before


def test_preparation_cli_reports_safe_input_issue_without_overwriting_status(tmp_path, monkeypatch, capsys):
    cfg, path = configuration(tmp_path, cloud=True)
    _, status, before = active_status(cfg)
    monkeypatch.setattr(daily_update, 'prepare_cloud_daily_inputs', lambda config, *, refresh: {'status': 'ready', 'repairs': {}}, raising=False)
    monkeypatch.setattr(daily_update, 'inspect_daily_inputs', lambda config, *, refresh: inspection(ready=False), raising=False)
    assert daily_update.main(['--config', str(path), '--prepare-cloud-inputs']) == 1
    result = json.loads(capsys.readouterr().out)
    assert result['schema'] == 'daily-update-preparation-v1'
    assert result['status'] == 'attention_required'
    assert result['issue_codes'] == [{'code': 'file_owner_mismatch', 'role': 'market_data_credentials'}]
    assert result['reason_code'] == 'file_owner_mismatch'
    assert status.read_bytes() == before


def test_unexpected_preparation_error_is_redacted_and_keeps_active_status(tmp_path, monkeypatch, capsys):
    cfg, path = configuration(tmp_path, cloud=True)
    _, status, before = active_status(cfg)

    def fail(config, *, refresh):
        raise ValueError('fixture-massive-secret /Users/private/account/path')

    monkeypatch.setattr(daily_update, 'prepare_cloud_daily_inputs', fail, raising=False)
    assert daily_update.main(['--config', str(path), '--prepare-cloud-inputs']) == 1
    result = json.loads(capsys.readouterr().out)
    assert result['schema'] == 'daily-update-preparation-v1'
    assert result['status'] == 'attention_required'
    assert result['reason_code'] == 'unexpected_failure'
    assert 'fixture-massive-secret' not in json.dumps(result)
    assert '/Users/private' not in json.dumps(result)
    assert status.read_bytes() == before


def test_offline_cloud_rebuild_uses_current_sources_without_fetching(tmp_path, monkeypatch):
    cfg, _ = configuration(tmp_path, cloud=True)
    state = Path(cfg['state_dir'])
    state.mkdir(mode=0o700)
    current = {**cfg['sources'], 'us_dir': str(tmp_path / 'new-current-us')}
    save_private_json(state / 'current-sources.json', {'schema': 'daily-current-sources-v1', 'sources': current})
    refresh_flags = []
    build_calls = []
    monkeypatch.setattr(daily_update, 'prepare_cloud_daily_inputs', lambda config, *, refresh: refresh_flags.append(refresh) or {'status': 'ready', 'repairs': {}}, raising=False)
    monkeypatch.setattr(daily_update, 'inspect_daily_inputs', lambda config, *, refresh: inspection(), raising=False)
    result = daily_update.run_daily_update(cfg, refresh=False,
        syncer=lambda *args, **kwargs: pytest.fail('offline retry must reuse downloaded evidence'),
        builder=builder_for(tmp_path, build_calls))
    assert result['status'] == 'complete'
    assert refresh_flags == [False]
    assert build_calls[0]['us_dir'] == current['us_dir']


def test_invalid_configuration_json_does_not_leak_its_contents(tmp_path, capsys):
    path = tmp_path / 'daily-update.json'
    path.write_text('{"fixture-massive-secret": invalid /Users/private/account/path')
    path.chmod(0o600)
    assert daily_update.main(['--config', str(path)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'failed'
    assert result['reason_code'] == 'unexpected_failure'
    assert 'fixture-massive-secret' not in json.dumps(result)
    assert '/Users/private' not in json.dumps(result)


def test_preparation_rejects_outside_lock_directory_before_any_creation(tmp_path, capsys):
    cfg, path = configuration(tmp_path, cloud=True)
    outside = tmp_path / 'outside-lock-scope'
    cfg['state_dir'] = str(outside)
    save_private_json(path, cfg, replace=True)
    assert daily_update.main(['--config', str(path), '--prepare-cloud-inputs']) == 1
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'attention_required'
    assert result['reason_code'] == 'cloud_layout_invalid'
    assert not outside.exists()
    assert not Path(cfg['output_root']).exists()


def test_actual_cloud_run_validates_layout_before_state_or_output_creation(tmp_path):
    from daily_stock_report.daily_inputs import DailyInputError

    cfg, _ = configuration(tmp_path, cloud=True)
    outside = tmp_path / 'outside-lock-scope'
    cfg['state_dir'] = str(outside)
    with pytest.raises(DailyInputError) as caught:
        daily_update.run_daily_update(cfg,
            syncer=lambda *args, **kwargs: pytest.fail('invalid layout cannot fetch'),
            builder=lambda **kwargs: pytest.fail('invalid layout cannot build'))
    assert caught.value.code == 'cloud_layout_invalid'
    assert not outside.exists()
    assert not Path(cfg['output_root']).exists()


def test_unexpected_build_failure_uses_fixed_reason_without_exception_text(tmp_path):
    cfg, _ = configuration(tmp_path)
    previous = bundle(Path(cfg['output_root']) / 'daily-web-bundle.sqlite3', 'previous')
    before = previous.read_bytes()

    def fail(**kwargs):
        raise ValueError('fixture-massive-secret /Users/private/account/path provider-body')

    result = daily_update.run_daily_update(cfg, refresh=False, builder=fail)
    assert result['error_code'] == 'build_failed'
    assert result['reason_code'] == 'unexpected_failure'
    assert previous.read_bytes() == before
    assert 'fixture-massive-secret' not in json.dumps(result)
    assert '/Users/private' not in json.dumps(result)


def test_non_busy_lock_oserror_is_not_misclassified(tmp_path, monkeypatch):
    cfg, _ = configuration(tmp_path)

    def fail(*args):
        raise OSError(errno.EIO, 'fixture-sensitive-io-error')

    monkeypatch.setattr(daily_update.fcntl, 'flock', fail)
    with pytest.raises(OSError) as caught:
        daily_update.run_daily_update(cfg, refresh=False, builder=lambda **kwargs: pytest.fail('cannot build'))
    assert caught.value.errno == errno.EIO


def test_preparation_and_preflight_flags_are_mutually_exclusive(tmp_path):
    _, path = configuration(tmp_path)
    with pytest.raises(SystemExit) as caught:
        daily_update.main(['--config', str(path), '--preflight', '--prepare-cloud-inputs'])
    assert caught.value.code == 2
