"""Generate a private macOS launchd schedule without enabling it implicitly."""

from argparse import ArgumentParser
import os
from pathlib import Path
import plistlib


def schedule_payload(project_directory, *, config_path=None, hour_minutes=((8, 30), (15, 30), (17, 30))):
    root = Path(project_directory).resolve()
    configuration = Path(config_path).resolve() if config_path else root/'data/local/daily-update.json'
    intervals = []
    for hour, minute in hour_minutes:
        if type(hour) is not int or type(minute) is not int or not 0 <= hour <= 23 or not 0 <= minute <= 59:
            raise ValueError('Invalid daily schedule time')
        intervals.append({'Hour': hour, 'Minute': minute})
    if not intervals:
        raise ValueError('Provide at least one daily schedule time')
    return {'Label': 'local.daily-stock-report',
            'ProgramArguments': [str(root/'.venv/bin/python'), '-m', 'daily_stock_report.daily_update',
                                 '--config', str(configuration)],
            'WorkingDirectory': str(root), 'StartCalendarInterval': intervals,
            'EnvironmentVariables': {'TZ': 'Asia/Taipei'},
            'StandardOutPath': str(root/'data/local/daily-update-state/launchd.out.log'),
            'StandardErrorPath': str(root/'data/local/daily-update-state/launchd.err.log'),
            'ProcessType': 'Background', 'RunAtLoad': False}


def write_schedule(path, project_directory, *, config_path=None):
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Schedule path must not be a symlink')
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = schedule_payload(project_directory, config_path=config_path)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as handle:
        plistlib.dump(payload, handle)
    return path


def main(argv=None):
    parser = ArgumentParser(description='Write a daily launchd plist; does not install or start it')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--project-dir', type=Path, default=Path.cwd())
    parser.add_argument('--config', type=Path)
    args = parser.parse_args(argv)
    try:
        write_schedule(args.output, args.project_dir, config_path=args.config)
    except (ValueError, OSError):
        print('{"status":"failed","error_code":"schedule_not_written"}')
        return 1
    print('{"status":"schedule_written","installed":false}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
