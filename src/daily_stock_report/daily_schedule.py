"""Generate a private macOS launchd schedule without enabling it implicitly."""

from argparse import ArgumentParser
import os
from pathlib import Path
import plistlib


def schedule_payload(project_directory, *, config_path=None, hour_minutes=((9, 30), (15, 30), (17, 30)), web_only=False):
    root = Path(project_directory).resolve()
    configuration = Path(config_path).resolve() if config_path else root/'data/local/daily-update.json'
    intervals = []
    for hour, minute in hour_minutes:
        if type(hour) is not int or type(minute) is not int or not 0 <= hour <= 23 or not 0 <= minute <= 59:
            raise ValueError('Invalid daily schedule time')
        intervals.append({'Hour': hour, 'Minute': minute})
    if not intervals:
        raise ValueError('Provide at least one daily schedule time')
    program_args = [str(root/'.venv/bin/python'), '-m', 'daily_stock_report.daily_update',
                    '--config', str(configuration)]
    if web_only:
        program_args.append('--no-send')
    return {'Label': 'local.daily-stock-report',
            'ProgramArguments': program_args,
            'WorkingDirectory': str(root), 'StartCalendarInterval': intervals,
            'EnvironmentVariables': {'TZ': 'Asia/Taipei'},
            'StandardOutPath': str(root/'data/local/daily-update-state/launchd.out.log'),
            'StandardErrorPath': str(root/'data/local/daily-update-state/launchd.err.log'),
            'ProcessType': 'Background', 'RunAtLoad': False}


def web_schedule_payload(project_directory, *, port=8000, output_dir=None):
    """Build a persistent loopback LaunchAgent payload for the local screener website."""
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('Invalid loopback web server port')
    root = Path(project_directory).resolve()
    args = ['/bin/sh', str(root / 'scripts/run_screener_web.sh'), '--port', str(port)]
    if output_dir is not None:
        args.extend(['--output-dir', str(Path(output_dir).resolve())])
    return {
        'Label': 'local.daily-stock-report.web',
        'ProgramArguments': args,
        'WorkingDirectory': str(root),
        'EnvironmentVariables': {'PORT': str(port), 'TZ': 'Asia/Taipei'},
        'StandardOutPath': str(root / 'data/local/daily-update-state/web.out.log'),
        'StandardErrorPath': str(root / 'data/local/daily-update-state/web.err.log'),
        'ProcessType': 'Background',
        'KeepAlive': True,
        'RunAtLoad': True,
    }


def _write_private_plist(path, payload):
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Schedule path must not be a symlink')
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as handle:
        plistlib.dump(payload, handle)
    return path


def write_schedule(path, project_directory, *, config_path=None, web_only=False):
    payload = schedule_payload(project_directory, config_path=config_path, web_only=web_only)
    return _write_private_plist(path, payload)


SYNC_SCHEDULE_SLOTS = ((10, 0), (16, 0), (18, 0), (20, 30))


def sync_schedule_payload(
    project_directory,
    *,
    project_id,
    service_id,
    environment_id,
    railway_bin=None,
    hour_minutes=SYNC_SCHEDULE_SLOTS,
):
    """Build a LaunchAgent payload that syncs Railway's daily data into local data/local."""
    for label, value in (('project_id', project_id), ('service_id', service_id), ('environment_id', environment_id)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'Missing {label} for Railway sync schedule')
    intervals = []
    for hour, minute in hour_minutes:
        if type(hour) is not int or type(minute) is not int or not 0 <= hour <= 23 or not 0 <= minute <= 59:
            raise ValueError('Invalid sync schedule time')
        intervals.append({'Hour': hour, 'Minute': minute})
    if not intervals:
        raise ValueError('Provide at least one sync schedule time')
    root = Path(project_directory).resolve()
    args = [
        str(root / '.venv/bin/python'),
        '-m',
        'daily_stock_report.railway_sync',
        '--project-dir', str(root),
        '--project-id', project_id.strip(),
        '--service-id', service_id.strip(),
        '--environment-id', environment_id.strip(),
    ]
    if railway_bin:
        args.extend(['--railway-bin', str(Path(railway_bin).expanduser())])
    return {
        'Label': 'local.daily-stock-report.sync',
        'ProgramArguments': args,
        'WorkingDirectory': str(root),
        'StartCalendarInterval': intervals,
        'EnvironmentVariables': {'TZ': 'Asia/Taipei'},
        'StandardOutPath': str(root / 'data/local/daily-update-state/sync.out.log'),
        'StandardErrorPath': str(root / 'data/local/daily-update-state/sync.err.log'),
        'ProcessType': 'Background',
        'RunAtLoad': False,
    }


def write_web_schedule(path, project_directory, *, port=8000, output_dir=None):
    payload = web_schedule_payload(project_directory, port=port, output_dir=output_dir)
    return _write_private_plist(path, payload)


def write_sync_schedule(
    path,
    project_directory,
    *,
    project_id,
    service_id,
    environment_id,
    railway_bin=None,
    hour_minutes=SYNC_SCHEDULE_SLOTS,
):
    payload = sync_schedule_payload(
        project_directory,
        project_id=project_id,
        service_id=service_id,
        environment_id=environment_id,
        railway_bin=railway_bin,
        hour_minutes=hour_minutes,
    )
    return _write_private_plist(path, payload)


def main(argv=None):
    parser = ArgumentParser(description='Write a daily, web, or Railway sync launchd plist; does not install it')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--project-dir', type=Path, default=Path.cwd())
    parser.add_argument('--config', type=Path)
    parser.add_argument('--kind', choices=('daily', 'web', 'sync'), default='daily')
    parser.add_argument('--web-only', action='store_true', help='Configure daily schedule with --no-send (web only)')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--project-id')
    parser.add_argument('--service-id')
    parser.add_argument('--environment-id')
    parser.add_argument('--railway-bin')
    args = parser.parse_args(argv)
    try:
        if args.kind == 'web':
            write_web_schedule(args.output, args.project_dir, port=args.port, output_dir=args.output_dir)
        elif args.kind == 'sync':
            write_sync_schedule(
                args.output,
                args.project_dir,
                project_id=args.project_id,
                service_id=args.service_id,
                environment_id=args.environment_id,
                railway_bin=args.railway_bin,
            )
        else:
            write_schedule(args.output, args.project_dir, config_path=args.config, web_only=args.web_only)
    except (ValueError, OSError):
        print('{"status":"failed","error_code":"schedule_not_written"}')
        return 1
    print('{"status":"schedule_written","installed":false}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
