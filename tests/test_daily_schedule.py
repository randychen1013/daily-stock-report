from pathlib import Path
import plistlib

import pytest

from daily_stock_report.daily_schedule import schedule_payload, write_schedule


def test_schedule_uses_absolute_paths_and_three_daily_refresh_opportunities(tmp_path):
    destination=write_schedule(tmp_path/'daily.plist',tmp_path/'project')
    data=plistlib.loads(destination.read_bytes())
    assert data['WorkingDirectory']==str((tmp_path/'project').resolve())
    assert data['StartCalendarInterval']==[{'Hour':9,'Minute':30},{'Hour':15,'Minute':30},{'Hour':17,'Minute':30}]
    assert data['RunAtLoad'] is False
    assert data['EnvironmentVariables']['TZ']=='Asia/Taipei'
    assert destination.stat().st_mode & 0o777==0o600


def test_schedule_does_not_overwrite_existing_or_follow_symlink(tmp_path):
    destination=write_schedule(tmp_path/'daily.plist',tmp_path)
    with pytest.raises(FileExistsError):write_schedule(destination,tmp_path)
    link=tmp_path/'link';link.symlink_to(destination)
    with pytest.raises(ValueError):write_schedule(link,tmp_path)


def test_invalid_schedule_time_rejected(tmp_path):
    with pytest.raises(ValueError):schedule_payload(tmp_path,hour_minutes=((24,0),))


def test_web_schedule_writes_private_loopback_launchagent(tmp_path):
    from daily_stock_report.daily_schedule import write_web_schedule

    destination = write_web_schedule(tmp_path / 'web.plist', tmp_path / 'project', port=8000)
    data = plistlib.loads(destination.read_bytes())
    assert data['Label'] == 'local.daily-stock-report.web'
    assert data['KeepAlive'] is True
    assert data['RunAtLoad'] is True
    assert data['EnvironmentVariables']['PORT'] == '8000'
    assert data['ProgramArguments'][1].endswith('scripts/run_screener_web.sh')
    assert destination.stat().st_mode & 0o777 == 0o600


def test_schedule_web_only_appends_no_send(tmp_path):
    payload = schedule_payload(tmp_path / 'project', web_only=True)
    assert '--no-send' in payload['ProgramArguments']


def test_sync_schedule_writes_private_railway_sync_launchagent(tmp_path):
    from daily_stock_report.daily_schedule import write_sync_schedule

    destination = write_sync_schedule(
        tmp_path / 'sync.plist',
        tmp_path / 'project',
        project_id='proj-1',
        service_id='svc-1',
        environment_id='env-1',
        railway_bin='/Users/test/.railway/bin/railway',
    )
    data = plistlib.loads(destination.read_bytes())
    assert data['Label'] == 'local.daily-stock-report.sync'
    assert data['RunAtLoad'] is False
    assert data['StartCalendarInterval'] == [
        {'Hour': 10, 'Minute': 0},
        {'Hour': 16, 'Minute': 0},
        {'Hour': 18, 'Minute': 0},
        {'Hour': 20, 'Minute': 30},
    ]
    assert data['EnvironmentVariables']['TZ'] == 'Asia/Taipei'
    assert 'daily_stock_report.railway_sync' in data['ProgramArguments']
    assert '--project-id' in data['ProgramArguments'] and 'proj-1' in data['ProgramArguments']
    assert destination.stat().st_mode & 0o777 == 0o600
