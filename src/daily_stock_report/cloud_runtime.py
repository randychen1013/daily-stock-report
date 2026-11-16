"""Mac-independent private cloud bootstrap, directory hardening, and Taipei schedule timing."""

from __future__ import annotations

from datetime import datetime, time as dt_time, timedelta, timezone
import os
from pathlib import Path
import secrets
from typing import Mapping, Sequence
from zoneinfo import ZoneInfo

from .market_data.acquisition_io import save_private_json

TAIPEI = ZoneInfo("Asia/Taipei")
DEFAULT_TAIPEI_SLOTS: tuple[tuple[int, int], ...] = ((8, 30), (15, 30), (17, 30))


def _private_dir(path: str | Path) -> Path:
    target = Path(path)
    if target.is_symlink():
        raise ValueError("Cloud directory path must not be a symlink")
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(target, 0o700)
    except OSError:
        pass
    if not target.is_dir() or target.stat().st_uid != os.getuid() or (target.stat().st_mode & 0o077):
        raise ValueError("Cloud directory must remain user-private")
    return target.resolve()


def _ensure_persistent_secret(secret_path: Path) -> str:
    if secret_path.is_symlink():
        raise ValueError("Django secret path must not be a symlink")
    if not secret_path.exists():
        fd = os.open(secret_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(secrets.token_urlsafe(64) + "\n")
    secret = secret_path.read_text(encoding="utf-8").strip()
    if len(secret) < 50:
        raise ValueError("Persisted Django secret does not meet minimum length")
    return secret


def ensure_cloud_layout(volume_root: str | Path) -> dict[str, str]:
    """Create and validate 0700 persistent volume directories and 0600 secret key."""
    data_root = _private_dir(volume_root)
    local_root = _private_dir(data_root / "local")
    state_dir = _private_dir(local_root / "daily-update-state")
    sync_root = _private_dir(local_root / "daily-sources")
    outputs_dir = _private_dir(local_root / "outputs")
    web_dir = _private_dir(local_root / "web")
    creds_dir = _private_dir(local_root / "market-data-credentials")
    static_dir = _private_dir(data_root / "staticfiles")
    secret_file = web_dir / "django-secret"
    _ensure_persistent_secret(secret_file)

    return {
        "data_root": str(data_root),
        "local_root": str(local_root),
        "state_dir": str(state_dir),
        "sync_root": str(sync_root),
        "outputs_dir": str(outputs_dir),
        "web_dir": str(web_dir),
        "creds_dir": str(creds_dir),
        "static_root": str(static_dir),
        "db_path": str(web_dir / "db.sqlite3"),
        "django_secret_file": str(secret_file),
    }


def _discover_seed_sources(local_root: Path) -> dict[str, str]:
    candidates = {
        "tw_source_dir": local_root / "tw-verification-source-20261113-v1",
        "tw_prices_dir": local_root / "tw-prices-20261113-v1",
        "tw_supplement_dir": local_root / "tw-history-supplement-20261113-v1",
        "tw_events_dir": local_root / "tw-official-events-20261114",
        "tw_extras_dir": local_root / "tw-extras-20261113-v1",
        "us_dir": local_root / "us-verification-20261112-v1",
        "us_etf_dir": local_root / "us-etf-metadata",
    }
    daily_sources = local_root / "daily-sources"
    if daily_sources.is_dir() and not daily_sources.is_symlink():
        us_dirs = sorted(
            p for p in daily_sources.glob("US-*") if p.is_dir() and not p.is_symlink() and not p.name.startswith("US-ETF-")
        )
        if us_dirs:
            candidates["us_dir"] = us_dirs[-1]
    return {key: str(path.resolve()) for key, path in candidates.items()}


def write_cloud_daily_config(
    local_root: str | Path,
    layout: Mapping[str, str],
    *,
    existing_sources: Mapping[str, str] | None = None,
) -> Path:
    """Write a private 0600 web_only daily-update.json inside ``local_root``."""
    lroot = _private_dir(local_root)
    config_path = lroot / "daily-update.json"
    if config_path.is_symlink():
        raise ValueError("Daily configuration path must not be a symlink")
    sources = dict(existing_sources) if existing_sources is not None else _discover_seed_sources(lroot)
    payload = {
        "schema": "daily-update-v1",
        "delivery_mode": "web_only",
        "refresh_adjusted_history": False,
        "market_data_credentials": str(Path(layout["creds_dir"]) / "keys.json"),
        "state_dir": layout["state_dir"],
        "sync_root": layout["sync_root"],
        "output_root": layout["outputs_dir"],
        "gmail_credentials": None,
        "telegram_credentials": None,
        "line_credentials": None,
        "notion_credentials": None,
        "sources": sources,
    }
    save_private_json(config_path, payload, replace=True)
    return config_path


def next_taipei_schedule_delay(
    now: datetime | None = None,
    *,
    slots: Sequence[tuple[int, int]] = DEFAULT_TAIPEI_SLOTS,
) -> tuple[datetime, float]:
    """Return the next ``Asia/Taipei`` update timestamp and delay seconds."""
    if not slots:
        raise ValueError("At least one daily Taipei slot is required")
    ref = (now or datetime.now(timezone.utc)).astimezone(TAIPEI)
    sorted_slots = sorted({(int(h), int(m)) for h, m in slots})
    for h, m in sorted_slots:
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError("Invalid Taipei schedule slot")

    candidates: list[datetime] = []
    for day_offset in (0, 1):
        target_day = ref.date() + timedelta(days=day_offset)
        for h, m in sorted_slots:
            cand = datetime.combine(target_day, dt_time(h, m), tzinfo=TAIPEI)
            if cand > ref:
                candidates.append(cand)
    nxt = min(candidates)
    delay = max(0.0, (nxt - ref).total_seconds())
    return nxt, delay
