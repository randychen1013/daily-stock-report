"""Cloud scheduler reports safe outcomes and survives isolated command failures."""

from datetime import datetime
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import threading

import pytest


@pytest.fixture
def scheduler():
    path = Path(__file__).resolve().parents[1] / 'scripts' / 'cloud_entrypoint.py'
    spec = importlib.util.spec_from_file_location('tested_cloud_entrypoint', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def preparation(status='ready', **extra):
    return {'schema': 'daily-update-preparation-v1', 'status': status, **extra}


def preflight(status='ready', **extra):
    return {'status': status, 'source_directories_present': True,
            'market_data_credentials_present': True, **extra}


def update(status='complete', **extra):
    return {'schema': 'daily-update-status-v1', 'status': status, 'stage': 'finished',
            'website': {'status': 'published_local'},
            'markets': {'TW': {'as_of': '2026-11-17'}, 'US': {'as_of': '2026-11-16'}}, **extra}


class StopAfterSlots:
    def __init__(self, slots=1):
        self.slots = slots
        self.waits = []

    def is_set(self):
        return False

    def wait(self, delay):
        self.waits.append(delay)
        return len(self.waits) > self.slots


def events(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def harness(monkeypatch, scheduler, replies, *, slots=1, env=None):
    commands = []
    results = iter(replies)
    layout = {'local_root': '/data/local'}
    monkeypatch.setattr(scheduler, 'sync_cloud_daily_config', lambda *_: Path('/data/local/daily-update.json'))
    monkeypatch.setattr(scheduler, 'next_taipei_schedule_delay',
                        lambda: (datetime.fromisoformat('2026-11-18T08:30:00+08:00'), 600))

    def run(command, env, *, timeout):
        commands.append((command, timeout))
        item = next(results)
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, tuple):
            code, payload = item
        else:
            code, payload = 0, item
        return subprocess.CompletedProcess(command, code,
                                           json.dumps(payload) if isinstance(payload, dict) else payload, '')

    monkeypatch.setattr(scheduler, '_capture_daily_command', run)
    stopped = StopAfterSlots(slots)
    scheduler._scheduler_loop('python-fixture', layout, env or {}, stopped)
    return commands, stopped


def test_startup_only_prepares_and_checks_then_slot_runs_update(scheduler, monkeypatch, capsys):
    commands, stopped = harness(monkeypatch, scheduler,
                                [preparation(), preflight(), preparation(), preflight(), update()])
    flags = [command[-1] for command, _ in commands]
    assert flags == ['--prepare-cloud-inputs', '--preflight', '--prepare-cloud-inputs', '--preflight',
                     '/data/local/daily-update.json']
    assert all(timeout == 90 for _, timeout in commands[:-1])
    assert commands[-1][1] == float(scheduler.DEFAULT_DAILY_UPDATE_TIMEOUT)
    records = events(capsys)
    assert all(record['schema'] == 'cloud-scheduler-v1' for record in records)
    waiting = [record for record in records if record['event'] == 'waiting']
    assert waiting[0]['next_run'] == '2026-11-18T08:30:00+08:00'
    assert len([record for record in records if record['event'] == 'starting']) == 1
    finished = [record for record in records if record['event'] == 'finished'][0]
    assert finished['status'] == 'complete'
    assert finished['website_status'] == 'published_local'
    assert finished['market_dates'] == {'TW': '2026-11-17', 'US': '2026-11-16'}
    assert stopped.waits == [600, 600]


def test_busy_preparation_skips_both_startup_and_slot_without_preflight(scheduler, monkeypatch, capsys):
    busy = preparation('skipped', reason_code='already_running')
    commands, _ = harness(monkeypatch, scheduler, [busy, busy])
    assert len(commands) == 2
    assert all(command[-1] == '--prepare-cloud-inputs' for command, _ in commands)
    skipped = [record for record in events(capsys) if record['event'] == 'skipped']
    assert len(skipped) == 2 and all(record['reason_code'] == 'already_running' for record in skipped)


def test_missing_input_blocks_without_download_and_unknown_codes_are_redacted(scheduler, monkeypatch, capsys):
    blocked = (1, preparation('attention_required', issues=[{'code': 'secret_value', 'role': 'secret_role'}],
                             issue_codes=['secret_value'], private='secret_value'))
    commands, _ = harness(monkeypatch, scheduler, [blocked, blocked])
    assert len(commands) == 2
    records = events(capsys)
    assert 'secret' not in json.dumps(records)
    assert all(record['issue_codes'] == ['invalid_result'] for record in records if record['event'] == 'blocked')


def test_readiness_logs_safe_role_and_repair_counts(scheduler, monkeypatch, capsys):
    repaired = preparation(repairs={'ownership': 15, 'permissions': 2, 'metadata_locators': 1,
                                    'private_secret': 'never-print-this'})
    blocked = (1, preparation('attention_required', issue_codes=[
        {'code': 'file_owner_mismatch', 'role': 'us_etf_companion'},
        {'code': 'file_owner_mismatch', 'role': 'secret-role'},
    ]))
    harness(monkeypatch, scheduler, [repaired, preflight(), blocked])
    records = events(capsys)
    ready = next(record for record in records if record['event'] == 'ready')
    assert ready['repairs'] == {'ownership': 15, 'permissions': 2, 'metadata_locators': 1}
    blocked_record = next(record for record in records if record['event'] == 'blocked')
    assert {'code': 'file_owner_mismatch', 'role': 'us_etf_companion'} in blocked_record['issues']
    assert 'secret' not in json.dumps(records) and 'never-print-this' not in json.dumps(records)


def test_preflight_failure_never_launches_update(scheduler, monkeypatch, capsys):
    commands, _ = harness(monkeypatch, scheduler, [preparation(), (1, preflight('attention_required')),
                                                  preparation(), (1, preflight('attention_required'))])
    assert len(commands) == 4
    assert all(command[-1] in ('--prepare-cloud-inputs', '--preflight') for command, _ in commands)
    assert len([record for record in events(capsys) if record['event'] == 'preflight_failed']) == 2


@pytest.mark.parametrize('bad_result', ['private-secret', '{"status":',
                                      '{"schema":"daily-update-preparation-v1","status":"ready","status":"attention_required"}',
                                      '{"schema":"daily-update-preparation-v1","status":"ready","extra":NaN}',
                                      {'schema': 'private-secret', 'status': 'ready'},
                                      preparation('private-secret'),
                                      (3, preparation())])
def test_malformed_preparation_stays_safe_and_recovers_next_slot(scheduler, monkeypatch, capsys, bad_result):
    commands, _ = harness(monkeypatch, scheduler, [bad_result, preparation(), preflight(), update()])
    records = events(capsys)
    assert len(commands) == 4
    assert 'private-secret' not in json.dumps(records)
    assert records[1]['event'] == 'blocked' and records[1]['reason_code'] == 'invalid_result'
    assert any(record['event'] == 'finished' and record['status'] == 'complete' for record in records)


def test_command_exception_does_not_kill_scheduler_or_leak_message(scheduler, monkeypatch, capsys):
    commands, _ = harness(monkeypatch, scheduler,
                          [OSError('private-secret'), preparation(), preflight(), update()])
    records = events(capsys)
    assert len(commands) == 4
    assert 'private-secret' not in json.dumps(records)
    assert any(record['event'] == 'blocked' and record['reason_code'] == 'command_failed' for record in records)
    assert any(record['event'] == 'finished' and record['status'] == 'complete' for record in records)


def test_configuration_sync_failure_is_isolated_to_one_round(scheduler, monkeypatch, capsys):
    calls = []
    def sync(*_):
        calls.append(1)
        if len(calls) == 1:
            raise ValueError('private-secret')
        return Path('/data/local/daily-update.json')
    monkeypatch.setattr(scheduler, 'sync_cloud_daily_config', sync)
    monkeypatch.setattr(scheduler, 'next_taipei_schedule_delay',
                        lambda: (datetime.fromisoformat('2026-11-18T08:30:00+08:00'), 600))
    results = iter([preparation(), preflight(), update()])
    monkeypatch.setattr(scheduler, '_capture_daily_command',
                        lambda command, env, timeout: subprocess.CompletedProcess(command, 0, json.dumps(next(results)), ''))
    scheduler._scheduler_loop('python-fixture', {'local_root': '/data/local'}, {}, StopAfterSlots())
    records = events(capsys)
    assert len(calls) == 2
    assert 'private-secret' not in json.dumps(records)
    assert any(record['reason_code'] == 'configuration_unavailable' for record in records if record['event'] == 'blocked')
    assert any(record['event'] == 'finished' for record in records)


def test_update_busy_is_not_logged_as_success_or_failure(scheduler, monkeypatch, capsys):
    busy = {'schema': 'daily-update-status-v1', 'status': 'skipped', 'reason_code': 'already_running'}
    harness(monkeypatch, scheduler, [preparation(), preflight(), preparation(), preflight(), busy])
    records = events(capsys)
    assert records[-2]['event'] == 'skipped' and records[-2]['reason_code'] == 'already_running'
    assert not any(record['event'] == 'finished' for record in records)


def test_update_projection_excludes_unknown_fields_and_unsafe_dates(scheduler, monkeypatch, capsys):
    result = update('failed', extra='private-secret', error_code='private-secret',
                    markets={'TW': {'as_of': 'private-secret'}, 'US': {'as_of': '2026-11-16', 'secret': 'private-secret'}})
    harness(monkeypatch, scheduler, [preparation(), preflight(), preparation(), preflight(), (1, result)])
    records = events(capsys)
    assert 'private-secret' not in json.dumps(records)
    finished = [record for record in records if record['event'] == 'finished'][0]
    assert finished['market_dates'] == {'US': '2026-11-16'}


@pytest.mark.parametrize('change', [
    {'stage': None}, {'stage': 'acquisition'}, {'website': None},
    {'website': {'status': 'previous_result_retained'}}, {'website': {'status': ['private-secret']}},
    {'markets': {'TW': {'as_of': '2026-11-17'}}},
])
def test_contradictory_or_incomplete_success_is_rejected(scheduler, monkeypatch, capsys, change):
    harness(monkeypatch, scheduler, [preparation(), preflight(), preparation(), preflight(), update(**change)])
    records = events(capsys)
    finished = [record for record in records if record['event'] == 'finished'][0]
    assert finished['status'] == 'failed' and finished['reason_code'] == 'invalid_result'
    assert 'private-secret' not in json.dumps(records)


def test_invalid_update_output_is_safe_and_next_slot_still_runs(scheduler, monkeypatch, capsys):
    harness(monkeypatch, scheduler,
            [preparation(), preflight(), preparation(), preflight(), 'private-secret',
             preparation(), preflight(), update()], slots=2)
    records = events(capsys)
    assert 'private-secret' not in json.dumps(records)
    finished = [record for record in records if record['event'] == 'finished']
    assert [record['status'] for record in finished] == ['failed', 'complete']
    assert finished[0]['reason_code'] == 'invalid_result'


def test_safe_failed_update_keeps_stage_and_error_code(scheduler, monkeypatch, capsys):
    result = update('failed', stage='build', error_code='build_failed',
                    website={'status': 'previous_result_retained'}, unsafe='private-secret')
    harness(monkeypatch, scheduler, [preparation(), preflight(), preparation(), preflight(), (1, result)])
    records = events(capsys)
    assert 'private-secret' not in json.dumps(records)
    finished = [record for record in records if record['event'] == 'finished'][0]
    assert finished['status'] == 'failed' and finished['stage'] == 'build'
    assert finished['error_code'] == 'build_failed'
    assert finished['website_status'] == 'previous_result_retained'


@pytest.mark.parametrize('fields', [
    {'issues': [{'code': 'file_missing', 'role': 'private-secret'}]},
    {'issue_codes': ['file_missing']},
    {'issue_codes': [{'code': 'file_missing', 'role': 'private-secret'}]},
])
def test_fixed_issue_code_is_preserved_but_role_and_extras_are_ignored(scheduler, monkeypatch, capsys, fields):
    blocked = (1, preparation('attention_required', **fields))
    harness(monkeypatch, scheduler, [blocked, blocked])
    records = events(capsys)
    assert 'private-secret' not in json.dumps(records)
    assert all(record['issue_codes'] == ['file_missing'] for record in records if record['event'] == 'blocked')


def test_actual_input_inspector_codes_reach_scheduler_without_private_paths(scheduler, monkeypatch, capsys, tmp_path):
    from daily_stock_report.daily_inputs import inspect_daily_inputs
    config = {'state_dir': str(tmp_path / 'private-secret-state'),
              'market_data_credentials': str(tmp_path / 'private-secret-key.json'),
              'sources': {role: str(tmp_path / ('private-secret-' + role))
                          for role in ('tw_source_dir', 'tw_prices_dir', 'us_dir')}}
    report = inspect_daily_inputs(config)
    assert not report['ready']
    blocked = (1, preparation('attention_required', **report))
    commands, _ = harness(monkeypatch, scheduler, [blocked, blocked])
    assert len(commands) == 2
    records = events(capsys)
    assert 'private-secret' not in json.dumps(records)
    assert all(record['issue_codes'] == ['file_missing'] for record in records if record['event'] == 'blocked')


def test_stopped_scheduler_does_not_launch_startup_preparation(scheduler, monkeypatch):
    stop = threading.Event()
    stop.set()
    monkeypatch.setattr(scheduler, '_capture_daily_command', lambda *_, **__: pytest.fail('stopped scheduler ran'))
    scheduler._scheduler_loop('python-fixture', {}, {}, stop)


def test_schedule_error_waits_before_recovery(scheduler, monkeypatch, capsys):
    commands = []
    monkeypatch.setattr(scheduler, 'sync_cloud_daily_config', lambda *_: Path('/data/local/daily-update.json'))
    results = iter([preparation(), preflight(), preparation(), preflight(), update()])
    def run(command, env, *, timeout):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, json.dumps(next(results)), '')
    monkeypatch.setattr(scheduler, '_capture_daily_command', run)
    schedule = iter([ValueError('private-secret'), (datetime.fromisoformat('2026-11-18T08:30:00+08:00'), 600),
                     (datetime.fromisoformat('2026-11-18T15:30:00+08:00'), 600)])
    def next_slot():
        value = next(schedule)
        if isinstance(value, Exception):
            raise value
        return value
    monkeypatch.setattr(scheduler, 'next_taipei_schedule_delay', next_slot)
    stop = StopAfterSlots(slots=2)
    scheduler._scheduler_loop('python-fixture', {'local_root': '/data/local'}, {}, stop)
    records = events(capsys)
    assert 'private-secret' not in json.dumps(records)
    assert stop.waits == [60, 600, 600]
    assert len(commands) == 5
    assert any(record.get('reason_code') == 'schedule_unavailable' for record in records)


def test_real_capture_discards_stderr_and_bounds_stdout(scheduler):
    command = [sys.executable, '-c', "import sys; print('safe'); print('private-secret',file=sys.stderr)"]
    result = scheduler._capture_daily_command(command, None, timeout=5)
    assert result.returncode == 0 and result.stdout == 'safe\n' and not result.stderr
    with pytest.raises(scheduler.SchedulerCommandError) as caught:
        scheduler._capture_daily_command([sys.executable, '-c', "print('x'*300000)"], None, timeout=5)
    assert caught.value.code == 'output_limit'


def test_real_capture_timeout_is_bounded_and_safe(scheduler, monkeypatch):
    created = []
    popen = subprocess.Popen
    def observe(*args, **kwargs):
        process = popen(*args, **kwargs)
        created.append(process)
        return process
    monkeypatch.setattr(scheduler.subprocess, 'Popen', observe)
    with pytest.raises(scheduler.SchedulerCommandError) as caught:
        scheduler._capture_daily_command([sys.executable, '-c', 'import time; time.sleep(5)'], None, timeout=0.05)
    assert caught.value.code == 'command_timeout'
    assert 'sleep' not in str(caught.value)
    assert len(created) == 1 and created[0].poll() is not None


def test_disabled_scheduler_does_not_start_thread(scheduler, monkeypatch, capsys):
    monkeypatch.setenv('CLOUD_DISABLE_SCHEDULER', '1')
    monkeypatch.setattr(scheduler, 'ensure_cloud_layout', lambda *_: {'local_root': '/data/local'})
    monkeypatch.setattr(scheduler, 'sync_cloud_daily_config', lambda *_: Path('/data/local/daily-update.json'))
    monkeypatch.setattr(scheduler, 'resolve_cloud_runtime_env', lambda *_: {})
    monkeypatch.setattr(scheduler, '_wait_for_gunicorn', lambda *_: None)
    monkeypatch.setattr(scheduler.subprocess, 'run', lambda *_, **__: None)
    monkeypatch.setattr(scheduler.subprocess, 'Popen', lambda *_, **__: type('Stopped', (), {'poll': lambda self: 1, 'returncode': 1})())
    monkeypatch.setattr(scheduler.threading, 'Thread', lambda **_: pytest.fail('disabled scheduler started'))
    assert scheduler.main() == 1
    assert events(capsys) == [{'schema': 'cloud-scheduler-v1', 'event': 'disabled', 'trigger': 'startup'}]


def test_startup_configuration_error_does_not_prevent_web_process_start(scheduler, monkeypatch, capsys):
    monkeypatch.setenv('CLOUD_DISABLE_SCHEDULER', '1')
    monkeypatch.setattr(scheduler, 'ensure_cloud_layout', lambda *_: {'local_root': '/data/local'})
    def unavailable(*_):
        raise ValueError('private-secret')
    monkeypatch.setattr(scheduler, 'sync_cloud_daily_config', unavailable)
    monkeypatch.setattr(scheduler, 'resolve_cloud_runtime_env', lambda *_: {})
    monkeypatch.setattr(scheduler, '_wait_for_gunicorn', lambda *_: None)
    monkeypatch.setattr(scheduler.subprocess, 'run', lambda *_, **__: None)
    processes = []
    def process(*args, **kwargs):
        processes.append(args[0][0])
        return type('Stopped', (), {'poll': lambda self: 1, 'returncode': 1})()
    monkeypatch.setattr(scheduler.subprocess, 'Popen', process)
    assert scheduler.main() == 1
    records = events(capsys)
    assert processes == ['gunicorn', 'caddy']
    assert records[0]['event'] == 'blocked' and records[0]['reason_code'] == 'configuration_unavailable'
    assert 'private-secret' not in json.dumps(records)


@pytest.mark.parametrize('reason_code', [
    'provider_rejected', 'provider_unavailable', 'provider_invalid_payload', 'tw_history_incomplete',
])
def test_update_projection_preserves_provider_and_history_regression_codes(scheduler, monkeypatch, capsys, reason_code):
    result = update(
        'failed',
        stage='website',
        error_code='website_failed',
        reason_code=reason_code,
        website={'status': 'held_history_regression'},
    )
    harness(monkeypatch, scheduler, [preparation(), preflight(), preparation(), preflight(), (1, result)])
    finished = [record for record in events(capsys) if record['event'] == 'finished'][0]
    assert finished['status'] == 'failed'
    assert finished['reason_code'] == reason_code
    assert finished['website_status'] == 'held_history_regression'


def test_update_projection_projects_safe_regression_summary_and_strips_unsafe_values(scheduler, monkeypatch, capsys):
    result = update(
        'attention_required',
        stage='finished',
        website={
            'status': 'held_history_regression',
            'regression_summary': {
                'markets': {
                    'US': {
                        'truncated_count': 3,
                        'dropped_count': 0,
                        'missing_benchmarks': [],
                        'sample_symbols': ['EP', 'GM', 'ITGR', '/secret/path/leak'],
                    },
                    'BAD': {'truncated_count': 99},
                }
            },
        },
    )
    harness(monkeypatch, scheduler, [preparation(), preflight(), preparation(), preflight(), (1, result)])
    finished = [record for record in events(capsys) if record['event'] == 'finished'][0]
    assert finished['website_status'] == 'held_history_regression'
    assert finished['regression_summary'] == {
        'US': {'truncated_count': 3, 'dropped_count': 0, 'missing_benchmarks': [], 'sample_symbols': ['EP', 'GM', 'ITGR']}
    }
    assert '/secret/path' not in json.dumps(finished)


def test_update_accepts_unchanged_retained_and_env_timeout_override(scheduler, monkeypatch, capsys):
    assert scheduler._daily_update_timeout({'CLOUD_DAILY_UPDATE_TIMEOUT_SECONDS': '7200'}) == 7200.0
    assert scheduler._daily_update_timeout({'CLOUD_DAILY_UPDATE_TIMEOUT_SECONDS': 'invalid'}) == float(scheduler.DEFAULT_DAILY_UPDATE_TIMEOUT)
    unchanged = update('complete', website={'status': 'unchanged_retained'})
    harness(monkeypatch, scheduler, [preparation(), preflight(), preparation(), preflight(), unchanged])
    finished = [record for record in events(capsys) if record['event'] == 'finished'][0]
    assert finished['status'] == 'complete'
    assert finished['website_status'] == 'unchanged_retained'


def test_entrypoint_registers_sigterm_handler_for_graceful_shutdown(scheduler, monkeypatch):
    import signal

    monkeypatch.setenv('CLOUD_DISABLE_SCHEDULER', '1')
    monkeypatch.setattr(scheduler, 'ensure_cloud_layout', lambda *_: {'local_root': '/data/local'})
    monkeypatch.setattr(scheduler, 'sync_cloud_daily_config', lambda *_: Path('/data/local/daily-update.json'))
    monkeypatch.setattr(scheduler, 'resolve_cloud_runtime_env', lambda *_: {})
    monkeypatch.setattr(scheduler, '_wait_for_gunicorn', lambda *_: None)
    monkeypatch.setattr(scheduler.subprocess, 'run', lambda *_, **__: None)

    registered = {}

    def fake_signal(sig, handler):
        registered[sig] = handler

    monkeypatch.setattr(scheduler.signal, 'signal', fake_signal)

    terminated = []

    class FakeProc:
        def __init__(self, name):
            self.name = name
            self._rc = None

        def poll(self):
            if self.name == 'gunicorn' and signal.SIGTERM in registered and self._rc is None:
                # Trigger SIGTERM on first poll to exercise clean graceful shutdown path.
                registered[signal.SIGTERM](signal.SIGTERM, None)
            return self._rc

        def terminate(self):
            terminated.append(self.name)
            self._rc = 0

        def wait(self, timeout=None):
            return 0

        def kill(self):
            self._rc = -9

    monkeypatch.setattr(scheduler.subprocess, 'Popen', lambda cmd, **kwargs: FakeProc(cmd[0]))
    assert scheduler.main() == 0
    assert signal.SIGTERM in registered and signal.SIGINT in registered
    assert terminated == ['caddy', 'gunicorn']


def _write_meta_bundle(outputs_dir: Path, meta: dict[str, str]) -> Path:
    import sqlite3

    outputs_dir.mkdir(parents=True, exist_ok=True)
    path = outputs_dir / 'daily-web-bundle.sqlite3'
    path.unlink(missing_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        conn.executemany('INSERT INTO meta VALUES (?, ?)', list(meta.items()))
        conn.commit()
    return path


def test_startup_rebuild_triggers_offline_update_only_when_bundle_versions_stale(scheduler, monkeypatch, capsys, tmp_path):
    from daily_stock_report.market_data.sector_taxonomy import TW_TAXONOMY_VERSION, US_TAXONOMY_VERSION
    from daily_stock_report.sector_hierarchy import HIERARCHY_VERSION
    from daily_stock_report.technical_indicators import INDICATOR_VERSION
    from daily_stock_report.web_bundle import WEB_BUNDLE_VERSION

    outputs_dir = tmp_path / 'outputs'
    _write_meta_bundle(
        outputs_dir,
        {
            'bundle_version': WEB_BUNDLE_VERSION,
            'indicator_version': 'daily-technical-v2',
            'hierarchy_version': HIERARCHY_VERSION,
            'taxonomy_version_TW': TW_TAXONOMY_VERSION,
            'taxonomy_version_US': US_TAXONOMY_VERSION,
        },
    )
    layout = {'local_root': str(tmp_path), 'outputs_dir': str(outputs_dir)}
    commands = []
    replies = iter([preparation(), preflight(), update(), preparation(), preflight(), update()])
    monkeypatch.setattr(scheduler, 'sync_cloud_daily_config', lambda *_: Path('/data/local/daily-update.json'))
    monkeypatch.setattr(
        scheduler,
        'next_taipei_schedule_delay',
        lambda: (datetime.fromisoformat('2026-11-21T09:30:00+08:00'), 600),
    )

    def run(command, env, *, timeout):
        commands.append((command, timeout))
        return subprocess.CompletedProcess(command, 0, json.dumps(next(replies)), '')

    monkeypatch.setattr(scheduler, '_capture_daily_command', run)
    scheduler._scheduler_loop('python-fixture', layout, {}, StopAfterSlots())

    assert len(commands) == 6
    assert commands[0][0][-2:] == ['--prepare-cloud-inputs', '--no-refresh']
    assert commands[1][0][-2:] == ['--preflight', '--no-refresh']
    assert commands[2][0][-2:] == ['--no-refresh', '--no-send']
    assert commands[3][0][-1] == '--prepare-cloud-inputs'
    assert commands[4][0][-1] == '--preflight'
    assert commands[5][0][-1] == '/data/local/daily-update.json'
    records = events(capsys)
    startup_finished = [r for r in records if r['event'] == 'finished' and r['trigger'] == 'startup_rebuild']
    assert len(startup_finished) == 1 and startup_finished[0]['status'] == 'complete'

    # Matching all 5 version keys -> readiness-only startup (no startup update)
    _write_meta_bundle(
        outputs_dir,
        {
            'bundle_version': WEB_BUNDLE_VERSION,
            'indicator_version': INDICATOR_VERSION,
            'hierarchy_version': HIERARCHY_VERSION,
            'taxonomy_version_TW': TW_TAXONOMY_VERSION,
            'taxonomy_version_US': US_TAXONOMY_VERSION,
        },
    )
    commands.clear()
    replies = iter([preparation(), preflight(), preparation(), preflight(), update()])
    scheduler._scheduler_loop('python-fixture', layout, {}, StopAfterSlots())
    assert [c[0][-1] for c in commands] == [
        '--prepare-cloud-inputs', '--preflight', '--prepare-cloud-inputs', '--preflight', '/data/local/daily-update.json'
    ]

    # Missing or unreadable bundle -> safe readiness-only startup without crashing
    (outputs_dir / 'daily-web-bundle.sqlite3').write_text('corrupted-not-sqlite', encoding='utf-8')
    commands.clear()
    replies = iter([preparation(), preflight(), preparation(), preflight(), update()])
    scheduler._scheduler_loop('python-fixture', layout, {}, StopAfterSlots())
    assert [c[0][-1] for c in commands] == [
        '--prepare-cloud-inputs', '--preflight', '--prepare-cloud-inputs', '--preflight', '/data/local/daily-update.json'
    ]


def test_startup_rebuild_triggers_when_current_sources_ahead_of_published_bundle_unless_held(scheduler, monkeypatch, tmp_path):
    from daily_stock_report.daily_update import _sources_fingerprint
    from daily_stock_report.market_data.acquisition_io import save_private_json
    from daily_stock_report.market_data.sector_taxonomy import TW_TAXONOMY_VERSION, US_TAXONOMY_VERSION
    from daily_stock_report.sector_hierarchy import HIERARCHY_VERSION
    from daily_stock_report.technical_indicators import INDICATOR_VERSION
    from daily_stock_report.web_bundle import WEB_BUNDLE_VERSION

    outputs_dir = tmp_path / 'outputs'
    state_dir = tmp_path / 'daily-update-state'
    tw_src = tmp_path / 'daily-sources' / 'TW-2026-11-30' / 'source'
    us_dir = tmp_path / 'daily-sources' / 'US-2026-11-27'
    for d in (state_dir, tw_src, us_dir):
        d.mkdir(parents=True, mode=0o700)
    save_private_json(tw_src / 'plan.json', {'as_of': '2026-11-30'})
    save_private_json(us_dir / 'daily-sync-quality.json', {'as_of': '2026-11-27'})
    sources = {'tw_source_dir': str(tw_src), 'tw_prices_dir': str(tw_src), 'us_dir': str(us_dir)}
    save_private_json(state_dir / 'current-sources.json', {'schema': 'daily-current-sources-v1', 'sources': sources})

    _write_meta_bundle(
        outputs_dir,
        {
            'snapshot_id': 'snap-old',
            'bundle_version': WEB_BUNDLE_VERSION,
            'indicator_version': INDICATOR_VERSION,
            'hierarchy_version': HIERARCHY_VERSION,
            'taxonomy_version_TW': TW_TAXONOMY_VERSION,
            'taxonomy_version_US': US_TAXONOMY_VERSION,
            'as_of_TW': '2026-11-27',
            'as_of_US': '2026-11-25',
        },
    )
    layout = {'local_root': str(tmp_path), 'state_dir': str(state_dir), 'outputs_dir': str(outputs_dir)}

    # Active sources (11/30, 11/27) are ahead of published bundle (11/27, 11/25) -> triggers offline startup_rebuild!
    assert scheduler._published_bundle_needs_rebuild(layout) is True

    # If those exact sources were already evaluated and held on the current guard version -> skip startup thrash!
    save_private_json(
        state_dir / 'last-held-fingerprint.json',
        {
            'schema': 'daily-held-fingerprint-v1',
            'fingerprint': _sources_fingerprint(sources),
            'snapshot_id': 'snap-cand',
            'website': {'status': 'held_history_regression', 'snapshot_id': 'snap-old'},
        },
    )
    assert scheduler._published_bundle_needs_rebuild(layout) is False

    # Bumping HISTORY_GUARD_VERSION invalidates an older held fingerprint and triggers startup_rebuild!
    import daily_stock_report.daily_update as du_mod

    assert du_mod.HISTORY_GUARD_VERSION == 'history-guard-v4'
    monkeypatch.setattr(du_mod, 'HISTORY_GUARD_VERSION', 'history-guard-v3')
    old_guard_fp = _sources_fingerprint(sources)
    monkeypatch.setattr(du_mod, 'HISTORY_GUARD_VERSION', 'history-guard-v4')
    assert old_guard_fp != _sources_fingerprint(sources)
    save_private_json(
        state_dir / 'last-held-fingerprint.json',
        {
            'schema': 'daily-held-fingerprint-v1',
            'fingerprint': old_guard_fp,
            'snapshot_id': 'snap-cand',
            'website': {'status': 'held_history_regression', 'snapshot_id': 'snap-old'},
        },
        replace=True,
    )
    assert scheduler._published_bundle_needs_rebuild(layout) is True

    # Bumping WEB_BUNDLE_VERSION also invalidates a prior held fingerprint (e.g. web-bundle-v4 -> v5).
    import daily_stock_report.web_bundle as wb_mod

    assert wb_mod.WEB_BUNDLE_VERSION == 'web-bundle-v5'
    monkeypatch.setattr(wb_mod, 'WEB_BUNDLE_VERSION', 'web-bundle-v4')
    old_bundle_fp = _sources_fingerprint(sources)
    monkeypatch.setattr(wb_mod, 'WEB_BUNDLE_VERSION', 'web-bundle-v5')
    assert old_bundle_fp != _sources_fingerprint(sources)
    save_private_json(
        state_dir / 'last-held-fingerprint.json',
        {
            'schema': 'daily-held-fingerprint-v1',
            'fingerprint': old_bundle_fp,
            'snapshot_id': 'snap-cand',
            'website': {'status': 'held_history_regression', 'snapshot_id': 'snap-old'},
        },
        replace=True,
    )
    assert scheduler._published_bundle_needs_rebuild(layout) is True

    # Once published bundle catches up to 11/30 & 11/27 -> False!
    (state_dir / 'last-held-fingerprint.json').unlink()
    _write_meta_bundle(
        outputs_dir,
        {
            'snapshot_id': 'snap-new',
            'bundle_version': WEB_BUNDLE_VERSION,
            'indicator_version': INDICATOR_VERSION,
            'hierarchy_version': HIERARCHY_VERSION,
            'taxonomy_version_TW': TW_TAXONOMY_VERSION,
            'taxonomy_version_US': US_TAXONOMY_VERSION,
            'as_of_TW': '2026-11-30',
            'as_of_US': '2026-11-27',
        },
    )
    assert scheduler._published_bundle_needs_rebuild(layout) is False


@pytest.mark.parametrize(
    ("source", "website_status", "capture_result", "expected"),
    [
        ("verification-daily", "published_local", (0, "TW momentum records: 2"), "complete"),
        ("verification-daily", "unchanged_retained", (0, "TW momentum records: 0"), "complete"),
        ("verification-daily", "published_local", (1, "private error"), "failed"),
        ("verification-daily", "published_local", RuntimeError("private error"), "failed"),
        ("verification-daily", "held_history_regression", None, None),
        ("verification-daily", "held_insufficient_storage", None, None),
        ("demo", "published_local", None, None),
    ],
)
def test_scheduler_captures_momentum_only_after_verified_publication(
    scheduler, monkeypatch, capsys, source, website_status, capture_result, expected,
):
    held = website_status.startswith("held")
    result = update("attention_required" if held else "complete")
    result["website"]["status"] = website_status
    replies = [preparation(), preflight(), preparation(), preflight(), (int(held), result)]
    if capture_result is not None:
        replies.append(capture_result)
    commands, _ = harness(monkeypatch, scheduler, replies, env={"STOCK_REPORT_SOURCE": source})
    records = events(capsys)
    assert "private error" not in json.dumps(records)
    assert [row["status"] for row in records if row["event"] == "finished"] == [result["status"]]
    journal_commands = [index for index, (command, _timeout) in enumerate(commands) if command[-1] == "capture_momentum"]
    journal_events = [(index, row["status"]) for index, row in enumerate(records) if row["event"] == "momentum_capture"]
    if expected is None:
        assert journal_commands == journal_events == []
    else:
        assert journal_commands == [len(commands) - 1]
        assert len(journal_events) == 1
        assert journal_events[0][1] == expected
        assert journal_events[0][0] > next(index for index, row in enumerate(records) if row["event"] == "finished")
