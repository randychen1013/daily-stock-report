"""Mac-independent private cloud bootstrap, directory hardening, and Taipei schedule timing."""

from __future__ import annotations

from datetime import datetime, time as dt_time, timedelta, timezone
import os
from pathlib import Path
import re
import secrets
from typing import Mapping, Sequence
from zoneinfo import ZoneInfo

from .market_data.acquisition_io import load_private, save_private_json, strict_json

TAIPEI = ZoneInfo("Asia/Taipei")
DEFAULT_TAIPEI_SLOTS: tuple[tuple[int, int], ...] = ((9, 30), (15, 30), (17, 30))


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


def _us_dir_is_usable(path: Path) -> bool:
    manifest = path / "manifest.json"
    if manifest.is_symlink() or not manifest.is_file():
        return True
    try:
        data = strict_json(load_private(manifest))
    except Exception:
        return True
    return not (isinstance(data, dict) and data.get("status") == "incomplete")


def _resolve_complete_tw_extras(lroot: Path, sources: Mapping[str, object]) -> str | None:
    tw_source = sources.get("tw_source_dir")
    if not isinstance(tw_source, str) or not tw_source:
        return None
    src_path = Path(tw_source)
    if src_path.is_symlink() or not (src_path / "stock-info.json").is_file():
        return None
    current_extras = sources.get("tw_extras_dir")
    if isinstance(current_extras, str) and Path(current_extras).is_symlink():
        return None
    events_dir = sources.get("tw_events_dir") if isinstance(sources.get("tw_events_dir"), str) else None
    from .market_data.extras import resolve_tw_extras_dir, tw_extras_history_complete

    resolved = resolve_tw_extras_dir(src_path, current_extras if isinstance(current_extras, str) else None)
    if resolved is not None and tw_extras_history_complete(src_path, resolved, events_dir=events_dir):
        return None
    daily_sources = lroot / "daily-sources"
    choices = [lroot / "tw-extras-20261113-v1"]
    if daily_sources.is_dir() and not daily_sources.is_symlink():
        choices.extend(sorted(daily_sources.glob("TW-EXTRAS-*"), reverse=True))
    for choice in dict.fromkeys(choices):
        if choice.is_dir() and not choice.is_symlink() and tw_extras_history_complete(
            src_path, choice, events_dir=events_dir
        ):
            resolved_str = str(choice.absolute())
            return None if resolved_str == current_extras else resolved_str
    return None


def _discover_seed_sources(local_root: Path) -> dict[str, str]:
    candidates: dict[str, Path] = {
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
            p
            for p in daily_sources.glob("US-*")
            if p.is_dir()
            and not p.is_symlink()
            and not p.name.startswith("US-ETF-")
            and _us_dir_is_usable(p)
        )
        if us_dirs:
            candidates["us_dir"] = us_dirs[-1]
        us_etf_dirs = sorted(
            p for p in daily_sources.glob("US-ETF-*") if p.is_dir() and not p.is_symlink()
        )
        if us_etf_dirs:
            candidates["us_etf_dir"] = us_etf_dirs[-1]
        tw_extras_dirs = sorted(
            p for p in daily_sources.glob("TW-EXTRAS-*") if p.is_dir() and not p.is_symlink()
        )
        if tw_extras_dirs:
            candidates["tw_extras_dir"] = tw_extras_dirs[-1]
        tw_daily_dirs = sorted(
            (
                p
                for p in daily_sources.glob("TW-*")
                if p.is_dir()
                and not p.is_symlink()
                and re.fullmatch(r"TW-\d{4}-\d{2}-\d{2}(?:-fast)?", p.name)
                and (p / "source").is_dir()
                and (p / "daily").is_dir()
            ),
            key=lambda p: (p.name[:13], not p.name.endswith("-fast"), p.name),
        )
        if tw_daily_dirs:
            latest_tw = tw_daily_dirs[-1]
            candidates["tw_source_dir"] = latest_tw / "source"
            candidates["tw_daily_dir"] = latest_tw / "daily"
    resolved = {key: str(path.absolute()) for key, path in candidates.items()}
    healed_extras = _resolve_complete_tw_extras(local_root, resolved)
    if healed_extras is not None:
        resolved["tw_extras_dir"] = healed_extras
    # Keep imported aliases visible to readiness checks instead of resolving them away.
    return resolved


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
        "prune_old_run_bundles": True,
        "prune_old_daily_sources": True,
        "refresh_adjusted_history": False,
        "market_data_credentials": str(Path(layout["creds_dir"]) / "keys.json"),
        "cloud_import_root": str(lroot),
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


def _clean_hosts(raw: str, additions: Sequence[str]) -> list[str]:
    hosts: list[str] = []
    seen: set[str] = set()
    for item in [*(raw.split(",") if raw else []), *additions]:
        host = item.strip().removeprefix("https://").removeprefix("http://").split("/", 1)[0]
        if host and host not in seen:
            seen.add(host)
            hosts.append(host)
    return hosts


def resolve_cloud_runtime_env(base_env: Mapping[str, str], layout: Mapping[str, str]) -> dict[str, str]:
    """Build hardened private-cloud runtime environment variables with PaaS fallbacks."""
    env = dict(base_env)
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

    explicit_ref = env.get("APP_BUILD_REF", "").strip().lower()
    if not re.fullmatch(r"[a-f0-9]{7,40}", explicit_ref):
        git_sha = env.get("RAILWAY_GIT_COMMIT_SHA", "").strip().lower()
        explicit_ref = git_sha if re.fullmatch(r"[a-f0-9]{7,40}", git_sha) else "0000000"
    env["APP_BUILD_REF"] = explicit_ref

    dynamic_hosts = ["127.0.0.1", "localhost", "healthcheck.railway.app"]
    for key in ("RAILWAY_PUBLIC_DOMAIN", "CLOUD_PUBLIC_DOMAIN"):
        val = env.get(key, "").strip()
        if val:
            dynamic_hosts.append(val)
    env["DJANGO_ALLOWED_HOSTS"] = ",".join(_clean_hosts(env.get("DJANGO_ALLOWED_HOSTS", ""), dynamic_hosts))

    origins: list[str] = []
    seen_origins: set[str] = set()
    for raw_origin in env.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(","):
        origin = raw_origin.strip()
        if origin and origin not in seen_origins:
            seen_origins.add(origin)
            origins.append(origin)
    for host in _clean_hosts("", [env.get("RAILWAY_PUBLIC_DOMAIN", ""), env.get("CLOUD_PUBLIC_DOMAIN", "")]):
        https_origin = f"https://{host}"
        if https_origin not in seen_origins:
            seen_origins.add(https_origin)
            origins.append(https_origin)
    if origins:
        env["DJANGO_CSRF_TRUSTED_ORIGINS"] = ",".join(origins)
    return env


def sync_cloud_daily_config(local_root: str | Path, layout: Mapping[str, str]) -> Path:
    """Create or repair daily-update.json and prune stale off-host source pointers."""
    lroot = _private_dir(local_root)
    config_path = lroot / "daily-update.json"
    if config_path.is_symlink():
        raise ValueError("Daily configuration path must not be a symlink")

    pointer = Path(layout["state_dir"]) / "current-sources.json"
    if pointer.is_symlink():
        raise ValueError("Daily source pointer path must not be a symlink")
    if pointer.is_file():
        pointer_data = None
        pointer_sources = None
        try:
            pointer_data = strict_json(load_private(pointer))
            pointer_sources = pointer_data.get("sources") if isinstance(pointer_data, dict) else None
            stale_pointer = not isinstance(pointer_sources, dict) or any(
                not isinstance(v, str) or not v or not Path(v).is_dir()
                for k, v in pointer_sources.items()
                if k in ("tw_source_dir", "tw_prices_dir", "tw_daily_dir", "us_dir", "us_etf_dir", "tw_extras_dir")
            )
        except Exception:
            # Privacy/JSON failures need explicit readiness diagnostics. Do not
            # erase a current snapshot simply because its imported owner differs.
            stale_pointer = False
            pointer_data = None
            pointer_sources = None
        if stale_pointer:
            pointer.unlink()
        elif isinstance(pointer_sources, dict):
            healed_pointer = _resolve_complete_tw_extras(lroot, pointer_sources)
            if healed_pointer is not None:
                save_private_json(
                    pointer,
                    {**pointer_data, "sources": {**pointer_sources, "tw_extras_dir": healed_pointer}},
                    replace=True,
                )

    needs_write = not config_path.exists()
    existing: dict = {}
    sources = None
    if not needs_write:
        try:
            existing = strict_json(load_private(config_path))
            sources = existing.get("sources") if isinstance(existing, dict) else None
            layout_mismatch = (
                not isinstance(existing, dict)
                or existing.get("state_dir") != layout["state_dir"]
                or existing.get("sync_root") != layout["sync_root"]
                or existing.get("output_root") != layout["outputs_dir"]
                or not existing.get("prune_old_run_bundles")
            )
            missing_core = not isinstance(sources, dict) or any(
                not isinstance(sources.get(req), str) or not Path(sources[req]).is_dir()
                for req in ("tw_source_dir", "tw_prices_dir", "us_dir")
            )
            needs_write = layout_mismatch or missing_core
        except Exception:
            needs_write = True

    if needs_write:
        write_cloud_daily_config(lroot, layout)
    else:
        updated_cfg = dict(existing)
        changed = False
        if updated_cfg.get("cloud_import_root") != str(lroot):
            updated_cfg["cloud_import_root"] = str(lroot)
            changed = True
        if isinstance(sources, dict):
            healed = _resolve_complete_tw_extras(lroot, sources)
            if healed is not None:
                updated_cfg["sources"] = {**sources, "tw_extras_dir": healed}
                changed = True
        if changed:
            save_private_json(config_path, updated_cfg, replace=True)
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
