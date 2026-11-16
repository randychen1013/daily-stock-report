"""Generate a private macOS launchd schedule without enabling it implicitly."""

from argparse import ArgumentParser
import os
from pathlib import Path
import plistlib


def schedule_payload(project_directory, *, config_path=None, hour_minutes=((8, 30), (15, 30), (17, 30)), web_only=False):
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


def write_web_schedule(path, project_directory, *, port=8000, output_dir=None):
    payload = web_schedule_payload(project_directory, port=port, output_dir=output_dir)
    return _write_private_plist(path, payload)


def main(argv=None):
    parser = ArgumentParser(description='Write a daily or web launchd plist; does not install or start it')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--project-dir', type=Path, default=Path.cwd())
    parser.add_argument('--config', type=Path)
    parser.add_argument('--kind', choices=('daily', 'web'), default='daily')
    parser.add_argument('--web-only', action='store_true', help='Configure daily schedule with --no-send (web only)')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.kind == 'web':
            write_web_schedule(args.output, args.project_dir, port=args.port, output_dir=args.output_dir)
        else:
            write_schedule(args.output, args.project_dir, config_path=args.config, web_only=args.web_only)
    except (ValueError, OSError):
        print('{"status":"failed","error_code":"schedule_not_written"}')
        return 1
    print('{"status":"schedule_written","installed":false}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
