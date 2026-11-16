"""Container entrypoint for Mac-independent cloud web + web-only daily update scheduler."""

from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

from daily_stock_report.cloud_runtime import (
    ensure_cloud_layout,
    next_taipei_schedule_delay,
    resolve_cloud_runtime_env,
    sync_cloud_daily_config,
)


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


def _scheduler_loop(
    python_exe: str,
    layout: dict[str, str],
    env: dict[str, str],
    stop_event: threading.Event,
) -> None:
    while not stop_event.is_set():
        _, delay = next_taipei_schedule_delay()
        if stop_event.wait(delay):
            break
        config_path = sync_cloud_daily_config(layout["local_root"], layout)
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


def _wait_for_gunicorn(host: str, port: int, proc: subprocess.Popen[bytes] | subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and proc.poll() is None:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)


def main() -> int:
    data_dir = os.environ.get("CLOUD_DATA_DIR", "/data")
    layout = ensure_cloud_layout(data_dir)
    sync_cloud_daily_config(layout["local_root"], layout)
    env = resolve_cloud_runtime_env(os.environ, layout)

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
            args=(python_exe, layout, env, stop_event),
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
    _wait_for_gunicorn("127.0.0.1", 8001, gunicorn_proc)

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
