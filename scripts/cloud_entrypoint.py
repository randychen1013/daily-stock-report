"""Container entrypoint for Mac-independent cloud web + web-only daily update scheduler."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from daily_stock_report.cloud_runtime import ensure_cloud_layout, next_taipei_schedule_delay, write_cloud_daily_config


def _bootstrap_owner_user(python_exe: str, env: dict[str, str]) -> None:
    username = env.pop("CLOUD_BOOTSTRAP_USERNAME", "").strip()
    password = env.pop("CLOUD_BOOTSTRAP_PASSWORD", "").strip()
    if not username or not password:
        return
    script = (
        "import os, sys, django; django.setup(); "
        "from django.contrib.auth import get_user_model; "
        "U = get_user_model(); "
        "u = os.environ['BOOTSTRAP_U']; p = os.environ['BOOTSTRAP_P']; "
        "print('exists') if U.objects.exists() else (U.objects.create_user(username=u, password=p), print('created'))"
    )
    child_env = {**env, "BOOTSTRAP_U": username, "BOOTSTRAP_P": password}
    subprocess.run([python_exe, "-c", script], env=child_env, check=True)


def _scheduler_loop(python_exe: str, config_path: Path, env: dict[str, str], stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        _, delay = next_taipei_schedule_delay()
        if stop_event.wait(delay):
            break
        preflight = subprocess.run(
            [python_exe, "-m", "daily_stock_report.daily_update", "--config", str(config_path), "--preflight"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if preflight.returncode == 0:
            subprocess.run(
                [python_exe, "-m", "daily_stock_report.daily_update", "--config", str(config_path)],
                env=env,
                check=False,
            )


def main() -> int:
    data_dir = os.environ.get("CLOUD_DATA_DIR", "/data")
    layout = ensure_cloud_layout(data_dir)
    config_path = Path(layout["local_root"]) / "daily-update.json"
    if not config_path.exists():
        write_cloud_daily_config(layout["local_root"], layout)

    env = dict(os.environ)
    env.setdefault("TZ", "Asia/Taipei")
    env.setdefault("DJANGO_SETTINGS_MODULE", "daily_stock_report.webapp.settings.private_cloud")
    env.setdefault("DJANGO_ENVIRONMENT", "production")
    env.setdefault("DJANGO_BEHIND_TLS_PROXY", "1")
    env.setdefault("STOCK_REPORT_PRIVATE_OWNER_USE", "1")
    env.setdefault("STOCK_REPORT_SOURCE", "verification-daily")
    env["DJANGO_DB_PATH"] = layout["db_path"]
    env["DJANGO_STATIC_ROOT"] = layout["static_root"]
    env["STOCK_REPORT_OUTPUT_DIR"] = layout["outputs_dir"]
    if not env.get("DJANGO_SECRET_KEY"):
        env["DJANGO_SECRET_KEY"] = Path(layout["django_secret_file"]).read_text(encoding="utf-8").strip()

    python_exe = sys.executable
    subprocess.run([python_exe, "-m", "daily_stock_report.webapp.manage", "migrate", "--noinput"], env=env, check=True)
    subprocess.run(
        [python_exe, "-m", "daily_stock_report.webapp.manage", "collectstatic", "--noinput"],
        env=env,
        check=True,
    )
    _bootstrap_owner_user(python_exe, env)

    stop_event = threading.Event()
    if os.environ.get("CLOUD_DISABLE_SCHEDULER", "") != "1":
        t = threading.Thread(
            target=_scheduler_loop,
            args=(python_exe, config_path, env, stop_event),
            daemon=True,
        )
        t.start()

    gunicorn_proc = subprocess.Popen(
        [
            "gunicorn",
            "daily_stock_report.webapp.wsgi:application",
            "--bind",
            "127.0.0.1:8001",
            "--workers",
            os.environ.get("WEB_CONCURRENCY", "2"),
            "--threads",
            "4",
            "--timeout",
            "60",
        ],
        env=env,
    )

    caddyfile = "/app/deploy/Caddyfile.vps" if env.get("CLOUD_PUBLIC_DOMAIN") else "/app/deploy/Caddyfile"
    caddy_proc = subprocess.Popen(["caddy", "run", "--config", caddyfile], env=env)

    try:
        while True:
            if gunicorn_proc.poll() is not None:
                return gunicorn_proc.returncode or 1
            if caddy_proc.poll() is not None:
                return caddy_proc.returncode or 1
            time.sleep(2)
    finally:
        stop_event.set()
        for proc in (caddy_proc, gunicorn_proc):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
