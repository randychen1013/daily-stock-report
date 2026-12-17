"""Container entrypoint for Mac-independent cloud web + web-only daily update scheduler."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
import json
import os
from pathlib import Path
import re
import selectors
import signal
import socket
import sqlite3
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
from daily_stock_report.daily_inputs import INPUT_ISSUE_CODES, INPUT_ROLES
from daily_stock_report.market_data.acquisition_io import strict_json


MAX_COMMAND_OUTPUT = 256 * 1024
READINESS_TIMEOUT = 90
DEFAULT_DAILY_UPDATE_TIMEOUT = 10800
_ACTIVE_PROCESSES_LOCK = threading.Lock()
_ACTIVE_PROCESSES: set[subprocess.Popen] = set()
SAFE_ISSUE_CODES = INPUT_ISSUE_CODES | {"invalid_result"}
SAFE_ERROR_CODES = frozenset({
    "preparation_failed", "acquisition_failed", "build_failed", "website_failed",
    "notifications_failed", "daily_configuration_or_lock_unavailable",
})
SAFE_STAGES = frozenset({"preparation", "acquisition", "build", "website", "notifications", "finished"})
SAFE_WEBSITE_STATUSES = frozenset({
    "published_local", "unchanged_retained", "previous_result_retained", "held_older_data",
    "held_incomplete", "held_history_regression", "held_insufficient_storage",
})


def _daily_update_timeout(env) -> float:
    raw = (env or {}).get("CLOUD_DAILY_UPDATE_TIMEOUT_SECONDS", "").strip()
    if raw:
        try:
            value = float(raw)
            if 60.0 <= value <= 86400.0:
                return value
        except ValueError:
            pass
    return float(DEFAULT_DAILY_UPDATE_TIMEOUT)


def _terminate_active_daily_commands(grace_seconds: float = 5.0) -> None:
    with _ACTIVE_PROCESSES_LOCK:
        procs = list(_ACTIVE_PROCESSES)
    for proc in procs:
        if proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
    deadline = time.monotonic() + grace_seconds
    for proc in procs:
        if proc.poll() is None:
            remaining = max(0.0, deadline - time.monotonic())
            try:
                proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass


class SchedulerCommandError(Exception):
    """A fixed diagnostic code; child output and exception messages stay private."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _scheduler_event(event: str, trigger: str, **fields) -> None:
    print(json.dumps({"schema": "cloud-scheduler-v1", "event": event,
                      "trigger": trigger, **fields}), flush=True)


def _capture_daily_command(command, env, *, timeout):
    """Capture bounded stdout, discard stderr, and reap an interrupted child."""
    process = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    with _ACTIVE_PROCESSES_LOCK:
        _ACTIVE_PROCESSES.add(process)
    output = bytearray()
    deadline = None if timeout is None else time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while selector.get_map():
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    raise SchedulerCommandError("command_timeout")
                for key, _ in selector.select(remaining):
                    chunk = os.read(key.fd, min(8192, MAX_COMMAND_OUTPUT + 1 - len(output)))
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    output.extend(chunk)
                    if len(output) > MAX_COMMAND_OUTPUT:
                        raise SchedulerCommandError("output_limit")
        remaining = None if deadline is None else max(0, deadline - time.monotonic())
        try:
            code = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            raise SchedulerCommandError("command_timeout") from None
        try:
            stdout = output.decode("utf-8")
        except UnicodeDecodeError:
            raise SchedulerCommandError("invalid_result") from None
        return subprocess.CompletedProcess(command, code, stdout, "")
    finally:
        with _ACTIVE_PROCESSES_LOCK:
            _ACTIVE_PROCESSES.discard(process)
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdout.close()


def _result_object(completed, *, schema=None):
    try:
        value = strict_json(completed.stdout)
    except (ValueError, TypeError):
        raise SchedulerCommandError("invalid_result") from None
    if not isinstance(value, dict) or schema is not None and value.get("schema") != schema:
        raise SchedulerCommandError("invalid_result")
    return value


def _safe_issue_codes(result):
    codes = result.get("issue_codes", [])
    issues = result.get("issues", [])
    if not isinstance(codes, list) or not isinstance(issues, list):
        return ["invalid_result"]
    values = [code.get("code") if isinstance(code, dict) else code for code in codes]
    values.extend(issue.get("code") if isinstance(issue, dict) else None for issue in issues)
    return sorted({value if isinstance(value, str) and value in SAFE_ISSUE_CODES else "invalid_result"
                   for value in values})


def _safe_issues(result):
    pairs = set()
    for name in ("issue_codes", "issues"):
        values = result.get(name, [])
        if not isinstance(values, list):
            continue
        for value in values:
            code = value.get("code") if isinstance(value, dict) else value
            role = value.get("role") if isinstance(value, dict) else None
            pairs.add((code if isinstance(code, str) and code in SAFE_ISSUE_CODES else "invalid_result",
                       role if isinstance(role, str) and role in INPUT_ROLES else "configuration"))
    return [{"code": code, "role": role} for code, role in sorted(pairs)]


def _safe_repairs(result):
    values = result.get("repairs")
    if not isinstance(values, dict):
        return {}
    return {key: values[key] for key in ("ownership", "permissions", "metadata_locators")
            if type(values.get(key)) is int and 0 <= values[key] <= 200_000}


def _readiness_result(completed, *, preparation):
    result = _result_object(completed, schema="daily-update-preparation-v1" if preparation else None)
    status = result.get("status")
    if status == "skipped" and preparation and completed.returncode == 0 and result.get("reason_code") == "already_running":
        return status, result
    if status not in ("ready", "attention_required") or completed.returncode != (0 if status == "ready" else 1):
        raise SchedulerCommandError("invalid_result")
    return status, result


_SAFE_TICKER_RE = re.compile(r"^[A-Z0-9._-]{1,16}$")


def _safe_regression_summary(website):
    raw = website.get("regression_summary") if isinstance(website, dict) else None
    markets = raw.get("markets") if isinstance(raw, dict) else None
    if not isinstance(markets, dict):
        return None
    projected = {}
    for market in ("TW", "US"):
        entry = markets.get(market)
        if not isinstance(entry, dict):
            continue
        truncated = entry.get("truncated_count")
        dropped = entry.get("dropped_count")
        if type(truncated) is not int or not 0 <= truncated <= 200_000:
            truncated = 0
        if type(dropped) is not int or not 0 <= dropped <= 200_000:
            dropped = 0
        benchmarks = [
            s for s in (entry.get("missing_benchmarks") or [])
            if isinstance(s, str) and _SAFE_TICKER_RE.fullmatch(s)
        ][:5]
        samples = [
            s for s in (entry.get("sample_symbols") or [])
            if isinstance(s, str) and _SAFE_TICKER_RE.fullmatch(s)
        ][:10]
        projected[market] = {
            "truncated_count": truncated,
            "dropped_count": dropped,
            "missing_benchmarks": benchmarks,
            "sample_symbols": samples,
        }
    return projected or None


def _update_summary(completed):
    result = _result_object(completed, schema="daily-update-status-v1")
    status = result.get("status")
    if status == "skipped" and completed.returncode == 0 and result.get("reason_code") == "already_running":
        return {"status": status, "reason_code": "already_running"}
    if status not in ("complete", "failed", "attention_required") or completed.returncode != (0 if status == "complete" else 1):
        raise SchedulerCommandError("invalid_result")
    summary = {"status": status}
    if isinstance(result.get("stage"), str) and result["stage"] in SAFE_STAGES:
        summary["stage"] = result["stage"]
    website = result.get("website")
    if isinstance(website, dict) and isinstance(website.get("status"), str) and website["status"] in SAFE_WEBSITE_STATUSES:
        summary["website_status"] = website["status"]
        regression = _safe_regression_summary(website)
        if regression is not None:
            summary["regression_summary"] = regression
    if isinstance(result.get("error_code"), str) and result["error_code"] in SAFE_ERROR_CODES:
        summary["error_code"] = result["error_code"]
    if isinstance(result.get("reason_code"), str) and result["reason_code"] in INPUT_ISSUE_CODES | {"unexpected_failure"}:
        summary["reason_code"] = result["reason_code"]
    if isinstance(result.get("role"), str) and result["role"] in INPUT_ROLES:
        summary["role"] = result["role"]
    markets = result.get("markets")
    dates = {}
    if isinstance(markets, dict):
        for name in ("TW", "US"):
            market = markets.get(name)
            stamp = market.get("as_of") if isinstance(market, dict) else None
            try:
                if isinstance(stamp, str) and date.fromisoformat(stamp).isoformat() == stamp:
                    dates[name] = stamp
            except ValueError:
                pass
    if dates:
        summary["market_dates"] = dates
    if status == "complete" and (summary.get("stage") != "finished"
                                 or summary.get("website_status") not in ("published_local", "unchanged_retained")
                                 or set(dates) != {"TW", "US"}):
        raise SchedulerCommandError("invalid_result")
    return summary


def _read_source_as_of(directory: object, *filenames: str) -> str | None:
    if not isinstance(directory, (str, Path)) or not str(directory):
        return None
    base = Path(directory)
    if base.is_symlink() or not base.is_dir():
        return None
    for fname in filenames:
        candidate = base / fname
        if candidate.is_file() and not candidate.is_symlink():
            try:
                data = strict_json(candidate.read_text(encoding="utf-8"))
                stamp = data.get("as_of") if isinstance(data, dict) else None
                if isinstance(stamp, str) and date.fromisoformat(stamp).isoformat() == stamp:
                    return stamp
            except (OSError, ValueError, TypeError):
                continue
    return None


def _active_sources_ahead_of_bundle(layout: Mapping, meta: Mapping[str, str]) -> bool:
    as_of_tw = meta.get("as_of_TW")
    as_of_us = meta.get("as_of_US")
    if not (isinstance(as_of_tw, str) and isinstance(as_of_us, str)):
        return False
    state_raw = layout.get("state_dir")
    if not isinstance(state_raw, (str, Path)) or not str(state_raw):
        local_root = layout.get("local_root")
        if not isinstance(local_root, (str, Path)) or not str(local_root):
            return False
        state_dir = Path(local_root) / "daily-update-state"
    else:
        state_dir = Path(state_raw)
    pointer = state_dir / "current-sources.json"
    if pointer.is_symlink() or not pointer.is_file():
        return False
    try:
        from daily_stock_report.daily_update import _sources_fingerprint

        pointer_obj = strict_json(pointer.read_text(encoding="utf-8"))
        sources = pointer_obj.get("sources") if isinstance(pointer_obj, dict) else None
        if not isinstance(sources, dict):
            return False
        tw_src_as_of = _read_source_as_of(sources.get("tw_source_dir"), "plan.json")
        us_src_as_of = _read_source_as_of(
            sources.get("us_dir"), "daily-sync-quality.json", "identity.json", "manifest.json"
        )
        if not ((tw_src_as_of and tw_src_as_of > as_of_tw) or (us_src_as_of and us_src_as_of > as_of_us)):
            return False
        held_path = state_dir / "last-held-fingerprint.json"
        if held_path.is_file() and not held_path.is_symlink():
            held_obj = strict_json(held_path.read_text(encoding="utf-8"))
            website = held_obj.get("website") if isinstance(held_obj, dict) else None
            if (
                isinstance(held_obj, dict)
                and held_obj.get("schema") == "daily-held-fingerprint-v1"
                and held_obj.get("fingerprint") == _sources_fingerprint(sources)
                and isinstance(website, dict)
                and website.get("snapshot_id") == meta.get("snapshot_id")
            ):
                return False
        return True
    except (OSError, ValueError, TypeError):
        return False


def _published_bundle_needs_rebuild(layout) -> bool:
    """Return True when an existing published SQLite bundle lags deployed versions or ready local sources."""
    if not isinstance(layout, Mapping):
        return False
    outputs_dir = layout.get("outputs_dir")
    if not isinstance(outputs_dir, (str, Path)) or not str(outputs_dir):
        return False
    bundle_path = Path(outputs_dir) / "daily-web-bundle.sqlite3"
    if bundle_path.is_symlink() or not bundle_path.is_file():
        return False
    try:
        from daily_stock_report.market_data.sector_taxonomy import TW_TAXONOMY_VERSION, US_TAXONOMY_VERSION
        from daily_stock_report.sector_hierarchy import HIERARCHY_VERSION
        from daily_stock_report.technical_indicators import INDICATOR_VERSION
        from daily_stock_report.web_bundle import WEB_BUNDLE_VERSION

        expected = {
            "bundle_version": WEB_BUNDLE_VERSION,
            "indicator_version": INDICATOR_VERSION,
            "hierarchy_version": HIERARCHY_VERSION,
            "taxonomy_version_TW": TW_TAXONOMY_VERSION,
            "taxonomy_version_US": US_TAXONOMY_VERSION,
        }
        with sqlite3.connect(bundle_path.resolve().as_uri() + "?mode=ro", uri=True) as conn:
            meta = dict(
                conn.execute(
                    "SELECT key, value FROM meta WHERE key IN "
                    "('snapshot_id', 'as_of_TW', 'as_of_US', 'bundle_version', 'indicator_version', "
                    "'hierarchy_version', 'taxonomy_version_TW', 'taxonomy_version_US')"
                )
            )
        if any(meta.get(key) != val for key, val in expected.items()):
            return True
        return _active_sources_ahead_of_bundle(layout, meta)
    except (OSError, sqlite3.Error, ValueError):
        return False


def _scheduler_cycle(python_exe, layout, env, *, trigger, run_update, offline=False):
    phase = "configuration"
    try:
        config_path = sync_cloud_daily_config(layout["local_root"], layout)
        command = [python_exe, "-m", "daily_stock_report.daily_update", "--config", str(config_path)]
        prep_command = [*command, "--prepare-cloud-inputs"] + (["--no-refresh"] if offline else [])
        preflight_command = [*command, "--preflight"] + (["--no-refresh"] if offline else [])
        update_command = [*command, "--no-refresh", "--no-send"] if offline else command
        phase = "preparation"
        _scheduler_event("preparing", trigger)
        completed = _capture_daily_command(prep_command, env, timeout=READINESS_TIMEOUT)
        status, result = _readiness_result(completed, preparation=True)
        if status == "skipped":
            _scheduler_event("skipped", trigger, phase=phase, reason_code="already_running")
            return
        if status != "ready":
            _scheduler_event("blocked", trigger, phase=phase, reason_code="inputs_not_ready",
                             issue_codes=_safe_issue_codes(result), issues=_safe_issues(result))
            return
        _scheduler_event("ready", trigger, phase=phase, repairs=_safe_repairs(result))
        phase = "preflight"
        completed = _capture_daily_command(preflight_command, env, timeout=READINESS_TIMEOUT)
        status, result = _readiness_result(completed, preparation=False)
        if status != "ready":
            _scheduler_event("preflight_failed", trigger, reason_code="inputs_not_ready",
                             issue_codes=_safe_issue_codes(result), issues=_safe_issues(result))
            return
        _scheduler_event("ready", trigger, phase=phase)
        if run_update:
            phase = "update"
            _scheduler_event("starting", trigger)
            update_timeout = _daily_update_timeout(env)
            summary = _update_summary(_capture_daily_command(update_command, env, timeout=update_timeout))
            _scheduler_event("skipped" if summary["status"] == "skipped" else "finished", trigger, **summary)
            if summary.get("website_status") in ("published_local", "unchanged_retained") and env.get("STOCK_REPORT_SOURCE") == "verification-daily":
                try:
                    journal = [python_exe, "-m", "daily_stock_report.webapp.manage", "capture_momentum"]
                    result = _capture_daily_command(journal, env, timeout=60)
                    _scheduler_event("momentum_capture", trigger, status="complete" if result.returncode == 0 else "failed")
                except Exception:
                    _scheduler_event("momentum_capture", trigger, status="failed")
    except Exception as error:
        reason = "configuration_unavailable" if phase == "configuration" else "command_failed"
        if isinstance(error, SchedulerCommandError) and error.code in {"invalid_result", "output_limit", "command_timeout"}:
            reason = error.code
        event = "finished" if phase == "update" else "preflight_failed" if phase == "preflight" else "blocked"
        fields = {"status": "failed"} if phase == "update" else {}
        _scheduler_event(event, trigger, phase=phase, reason_code=reason, **fields)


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
    if stop_event.is_set():
        return
    needs_rebuild = _published_bundle_needs_rebuild(layout)
    _scheduler_cycle(
        python_exe,
        layout,
        env,
        trigger="startup_rebuild" if needs_rebuild else "startup",
        run_update=needs_rebuild,
        offline=needs_rebuild,
    )
    while not stop_event.is_set():
        try:
            next_run, delay = next_taipei_schedule_delay()
            _scheduler_event("waiting", "schedule", next_run=next_run.isoformat())
        except Exception:
            _scheduler_event("blocked", "schedule", reason_code="schedule_unavailable")
            if stop_event.wait(60):
                break
            continue
        if stop_event.wait(delay):
            break
        _scheduler_cycle(python_exe, layout, env, trigger="schedule", run_update=True)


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
    try:
        sync_cloud_daily_config(layout["local_root"], layout)
    except Exception:
        _scheduler_event("blocked", "startup", phase="configuration", reason_code="configuration_unavailable")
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
    shutdown_requested = {"flag": False}

    def _handle_shutdown(_signum, _frame):
        shutdown_requested["flag"] = True
        stop_event.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _handle_shutdown)
        except ValueError:
            pass  # Not running in the main thread (e.g. unit tests).

    scheduler_thread = None
    if os.environ.get("CLOUD_DISABLE_SCHEDULER", "") != "1":
        scheduler_thread = threading.Thread(
            target=_scheduler_loop,
            args=(python_exe, layout, env, stop_event),
            daemon=True,
        )
        scheduler_thread.start()
    else:
        _scheduler_event("disabled", "startup")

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
        while not stop_event.is_set():
            if gunicorn_proc.poll() is not None:
                return gunicorn_proc.returncode or 1
            if caddy_proc.poll() is not None:
                return caddy_proc.returncode or 1
            stop_event.wait(0.5)
        return 0 if shutdown_requested["flag"] else 1
    finally:
        stop_event.set()
        for proc in (caddy_proc, gunicorn_proc):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
        _terminate_active_daily_commands(grace_seconds=5.0)
        if scheduler_thread is not None and scheduler_thread.is_alive():
            scheduler_thread.join(timeout=5.0)


if __name__ == "__main__":
    raise SystemExit(main())
