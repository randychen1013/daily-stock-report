"""Synchronize daily raw sources from Railway to local Mac and rebuild deterministically.

Railway remains the single scheduled market-data API fetcher (preventing free-tier
rate-limit collisions). Local Mac pulls only missing or changed daily-sources files
over an ephemeral Railway SSH key (always revoked in ``finally``), translates cloud
source paths cleanly, and runs ``daily_update(..., refresh=False, send=False)`` so
both environments serve the exact same ``snapshot_id`` and ``.xlsx`` outputs without
ever touching local member databases or credentials.
"""

from __future__ import annotations

from argparse import ArgumentParser
import base64
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile

from .daily_update import DailyUpdateAlreadyRunning, run_daily_update
from .market_data.acquisition_io import load_private, save_private_json, strict_json


REMOTE_LOCAL_ROOT = "/data/local"
_SYNC_BEGIN = "__DAILY_STOCK_SYNC_BEGIN__"
_SYNC_END = "__DAILY_STOCK_SYNC_END__"
_ALLOWED_SEED_RE = re.compile(
    r"^(?:tw-(?:verification-source|prices|history-supplement|official-events|extras)-[A-Za-z0-9-]+"
    r"|us-verification-[A-Za-z0-9-]+|us-etf-metadata)$"
)
_ALLOWED_SOURCE_KEYS = frozenset({
    "tw_source_dir", "tw_prices_dir", "tw_supplement_dir", "tw_events_dir",
    "tw_extras_dir", "tw_daily_dir", "us_dir", "us_etf_dir",
})
_FORBIDDEN_TOP_DIRS = frozenset({
    "web", "market-data-credentials", "outputs", "daily-update-state",
})


def default_railway_bin() -> str:
    """Locate the Railway CLI binary, including ~/.railway/bin for launchd."""
    candidate = Path.home() / ".railway/bin/railway"
    if candidate.is_file():
        return str(candidate)
    found = shutil.which("railway")
    if found:
        return found
    raise FileNotFoundError("Railway CLI binary not found")


def translate_remote_path(
    remote_path: str,
    local_root: Path,
    *,
    remote_root: str = REMOTE_LOCAL_ROOT,
) -> Path:
    """Translate a validated cloud source path under ``/data/local`` to ``local_root``."""
    if not isinstance(remote_path, str) or not remote_path or "\x00" in remote_path:
        raise ValueError("Invalid remote path")
    prefix = remote_root.rstrip("/") + "/"
    if not remote_path.startswith(prefix):
        raise ValueError("Remote path is outside allowed cloud root")
    rel_str = remote_path[len(prefix):]
    rel = Path(rel_str)
    if rel.is_absolute() or not rel.parts or any(part in ("", ".", "..") for part in rel.parts):
        raise ValueError("Remote path contains traversal or empty segments")
    top = rel.parts[0]
    if top in _FORBIDDEN_TOP_DIRS:
        raise ValueError("Remote path targets a forbidden local directory")
    if top != "daily-sources" and not _ALLOWED_SEED_RE.fullmatch(top):
        raise ValueError("Remote path is not an allowed source directory")
    target = Path(local_root) / rel
    for ancestor in (target, *target.parents):
        if ancestor.is_symlink():
            raise ValueError("Local target path must not traverse a symlink")
    return target


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _index_local_files_by_name(local_root: Path, wanted_names: set[str]) -> dict[str, list[Path]]:
    index: dict[str, list[Path]] = {}
    if not wanted_names:
        return index
    scan_roots: list[Path] = []
    daily_sources = local_root / "daily-sources"
    if daily_sources.is_dir() and not daily_sources.is_symlink():
        scan_roots.append(daily_sources)
    for child in sorted(local_root.iterdir()):
        if child.is_dir() and not child.is_symlink() and _ALLOWED_SEED_RE.fullmatch(child.name):
            scan_roots.append(child)
    for root in scan_roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
            for fname in filenames:
                if fname not in wanted_names:
                    continue
                fpath = Path(dirpath) / fname
                if not fpath.is_symlink() and fpath.is_file():
                    index.setdefault(fname, []).append(fpath)
    return index


def compute_delta_files(
    remote_manifest: Mapping[str, str],
    local_root: Path,
) -> tuple[list[str], dict[str, Path]]:
    """Return ``(files_to_download, locally_reusable_map)`` for ``remote_manifest``."""
    local_root = Path(local_root)
    missing_locally: dict[str, str] = {}
    for rel_path, expected_sha in sorted(remote_manifest.items()):
        target = local_root / rel_path
        if target.is_file() and not target.is_symlink():
            try:
                if _sha256_file(target) == expected_sha:
                    continue
            except OSError:
                pass
        missing_locally[rel_path] = expected_sha

    if not missing_locally:
        return [], {}

    wanted_names = {Path(rel).name for rel in missing_locally}
    candidates_by_name = _index_local_files_by_name(local_root, wanted_names)
    hash_cache: dict[Path, str] = {}
    to_download: list[str] = []
    reusable: dict[str, Path] = {}

    for rel_path, expected_sha in sorted(missing_locally.items()):
        matched: Path | None = None
        for cand in candidates_by_name.get(Path(rel_path).name, ()):
            if cand not in hash_cache:
                try:
                    hash_cache[cand] = _sha256_file(cand)
                except OSError:
                    hash_cache[cand] = ""
            if hash_cache[cand] == expected_sha:
                matched = cand
                break
        if matched is not None:
            reusable[rel_path] = matched
        else:
            to_download.append(rel_path)

    return to_download, reusable


def _atomic_write_private_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(target.parent, 0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def extract_private_tar_gz(
    archive_bytes: bytes,
    dest_root: Path,
    *,
    allowed_prefixes: Sequence[str],
) -> list[Path]:
    """Validate and extract a private tar.gz archive strictly within ``allowed_prefixes``."""
    dest_root = Path(dest_root)
    if dest_root.is_symlink() or not dest_root.is_dir():
        raise ValueError("Destination root must be a real directory")
    prefixes = tuple(p.lstrip("./") for p in allowed_prefixes)
    if not prefixes:
        raise ValueError("At least one allowed prefix is required")

    written: list[Path] = []
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tf:
        members = tf.getmembers()
        for member in members:
            name = member.name.lstrip("./")
            if not name:
                continue
            rel = Path(name)
            if (
                rel.is_absolute()
                or any(part in ("", ".", "..") for part in rel.parts)
                or rel.parts[0] in _FORBIDDEN_TOP_DIRS
                or not any(name.startswith(prefix) for prefix in prefixes)
            ):
                raise ValueError(f"Unsafe tar member path: {member.name}")
            if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                raise ValueError(f"Unsupported tar member type: {member.name}")

        for member in members:
            name = member.name.lstrip("./")
            if not name:
                continue
            target = dest_root / name
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.chmod(target, 0o700)
                continue
            stream = tf.extractfile(member)
            if stream is None:
                raise ValueError(f"Unable to read tar member: {member.name}")
            _atomic_write_private_bytes(target, stream.read())
            written.append(target)
    return written


def rewrite_synced_metadata_source(
    us_dir: Path,
    local_root: Path,
    *,
    remote_root: str = REMOTE_LOCAL_ROOT,
) -> None:
    """Relocate ``metadata-source.json`` directory from cloud prefix to ``local_root``."""
    pointer = Path(us_dir) / "metadata-source.json"
    if not (pointer.exists() or pointer.is_symlink()):
        return
    prior = strict_json(load_private(pointer))
    if not isinstance(prior, dict) or prior.get("schema") != "us-prior-metadata-source-v1":
        raise ValueError("Invalid metadata-source.json in synced US directory")
    raw_dir = prior.get("directory")
    if isinstance(raw_dir, str) and raw_dir.startswith(remote_root.rstrip("/") + "/"):
        local_target = translate_remote_path(raw_dir, local_root, remote_root=remote_root)
        if local_target.is_symlink() or not local_target.is_dir():
            raise ValueError("Local seed metadata directory unavailable for synced US source")
        save_private_json(pointer, {**prior, "directory": str(local_target.resolve())}, replace=True)


def _extract_framed_output(stdout: str) -> str:
    start = stdout.find(_SYNC_BEGIN)
    if start == -1:
        raise ValueError("Missing sync start marker in remote output")
    start += len(_SYNC_BEGIN)
    end = stdout.find(_SYNC_END, start)
    if end == -1:
        raise ValueError("Missing sync end marker in remote output")
    return stdout[start:end].strip()


_SSH_KEY_CREATE_MUTATION = (
    "mutation($input: SshPublicKeyCreateInput!) { "
    "sshPublicKeyCreate(input: $input) { id fingerprint } }"
)
_SSH_KEY_DELETE_MUTATION = "mutation($id: String!) { sshPublicKeyDelete(id: $id) }"


@contextmanager
def ephemeral_railway_ssh_key(
    railway_bin: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    key_label: str | None = None,
):
    """Create a short-lived Ed25519 key via Railway GraphQL API and always revoke/delete in finally."""
    key_dir = Path(tempfile.mkdtemp(prefix="daily-stock-railway-key-"))
    os.chmod(key_dir, 0o700)
    priv_path = key_dir / "id_ed25519"
    pub_path = key_dir / "id_ed25519.pub"
    label = key_label or ("daily-stock-sync-" + secrets.token_hex(6))
    status = {"key_id": None, "fingerprint": None, "temporary_key_revoked": False}
    try:
        gen = runner(
            ["ssh-keygen", "-t", "ed25519", "-N", "", "-C", label, "-f", str(priv_path)],
            capture_output=True, text=True, check=False,
        )
        if gen.returncode != 0:
            raise RuntimeError("Failed to generate ephemeral SSH key")
        os.chmod(priv_path, 0o600)
        pub_text = pub_path.read_text(encoding="utf-8").strip()

        add = runner(
            [
                railway_bin,
                "api",
                _SSH_KEY_CREATE_MUTATION,
                "--variables",
                json.dumps({"input": {"name": label, "publicKey": pub_text}}),
            ],
            capture_output=True, text=True, check=False,
        )
        if add.returncode != 0:
            raise RuntimeError("Failed to register ephemeral SSH key on Railway")
        payload = strict_json(add.stdout)
        created = (payload.get("data") or {}).get("sshPublicKeyCreate") if isinstance(payload, dict) else None
        if not isinstance(created, dict) or not created.get("id"):
            raise RuntimeError("Railway SSH key registration returned no key ID")
        status["key_id"] = created["id"]
        status["fingerprint"] = created.get("fingerprint")
        yield priv_path, status
    finally:
        if status["key_id"]:
            rem = runner(
                [
                    railway_bin,
                    "api",
                    _SSH_KEY_DELETE_MUTATION,
                    "--variables",
                    json.dumps({"id": status["key_id"]}),
                ],
                capture_output=True, text=True, check=False,
            )
            revoked = False
            if rem.returncode == 0:
                try:
                    del_payload = strict_json(rem.stdout)
                    revoked = (
                        isinstance(del_payload, dict)
                        and not del_payload.get("errors")
                        and isinstance(del_payload.get("data"), dict)
                        and del_payload["data"].get("sshPublicKeyDelete") is True
                    )
                except ValueError:
                    revoked = False
            status["temporary_key_revoked"] = revoked
        shutil.rmtree(key_dir, ignore_errors=True)


_REMOTE_PROBE_SCRIPT = f"""
import fcntl, hashlib, json, os, sqlite3
from pathlib import Path

root = Path({REMOTE_LOCAL_ROOT!r})
lock_path = root / 'daily-update-state' / '.daily.lock'
locked = False
if lock_path.exists():
    with open(lock_path, 'a') as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fh, fcntl.LOCK_UN)
        except OSError:
            locked = True

result = {{'locked': locked}}
if not locked:
    db = root / 'outputs' / 'daily-web-bundle.sqlite3'
    if db.is_file():
        with sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True) as con:
            meta = dict(con.execute('SELECT key, value FROM meta'))
        result['snapshot_id'] = meta.get('snapshot_id')
        result['as_of_TW'] = meta.get('as_of_TW')
        result['as_of_US'] = meta.get('as_of_US')
    pointer = root / 'daily-update-state' / 'current-sources.json'
    if pointer.is_file():
        sources = json.loads(pointer.read_text(encoding='utf-8')).get('sources', {{}})
    else:
        sources = json.loads((root / 'daily-update.json').read_text(encoding='utf-8')).get('sources', {{}})
    result['sources'] = sources
    daily_dirs = set()
    for val in sources.values():
        if isinstance(val, str) and val.startswith('/data/local/daily-sources/'):
            rel = Path(val[len('/data/local/'):])
            if len(rel.parts) >= 2:
                daily_dirs.add(root / rel.parts[0] / rel.parts[1])
    files = {{}}
    for d in sorted(daily_dirs):
        if not d.is_dir():
            continue
        for dp, dns, fns in os.walk(d):
            dns[:] = [x for x in dns if not (Path(dp) / x).is_symlink()]
            for fn in fns:
                if fn in ('.lock', 'rate.json') or fn.endswith('.tmp'):
                    continue
                fp = Path(dp) / fn
                if fp.is_symlink() or not fp.is_file():
                    continue
                h = hashlib.sha256()
                with fp.open('rb') as stream:
                    while chunk := stream.read(1024 * 1024):
                        h.update(chunk)
                files[fp.relative_to(root).as_posix()] = h.hexdigest()
    result['files'] = files

print({_SYNC_BEGIN!r})
print(json.dumps(result, sort_keys=True))
print({_SYNC_END!r})
""".strip()


_REMOTE_FETCH_SCRIPT = f"""
import base64, io, json, sys, tarfile
from pathlib import Path

root = Path({REMOTE_LOCAL_ROOT!r})
paths = json.loads(sys.stdin.read())
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode='w:gz') as tf:
    for rel in paths:
        p = Path(rel)
        if p.is_absolute() or '..' in p.parts or not rel.startswith('daily-sources/'):
            raise ValueError('Invalid requested path')
        full = root / p
        if full.is_symlink() or not full.is_file():
            raise FileNotFoundError(rel)
        tf.add(full, arcname=rel, recursive=False)
print({_SYNC_BEGIN!r})
print(base64.b64encode(buf.getvalue()).decode('ascii'))
print({_SYNC_END!r})
""".strip()


def _local_snapshot_id(output_root: Path) -> str | None:
    db = output_root / "daily-web-bundle.sqlite3"
    if not db.is_file() or db.is_symlink():
        return None
    try:
        with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as con:
            row = con.execute("SELECT value FROM meta WHERE key = 'snapshot_id'").fetchone()
            return row[0] if row else None
    except sqlite3.Error:
        return None


def _run_remote_ssh(
    railway_bin: str,
    *,
    project_id: str,
    service_id: str,
    environment_id: str,
    priv_key_path: Path,
    python_code: str,
    stdin_text: str | None = None,
    timeout: int = 300,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> str:
    cmd = [
        railway_bin,
        "ssh",
        "-p", project_id,
        "-s", service_id,
        "-e", environment_id,
        "-i", str(priv_key_path),
        "--",
        "python3", "-c", python_code,
    ]
    proc = runner(
        cmd,
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Remote Railway SSH command failed (rc={proc.returncode})")
    return _extract_framed_output(proc.stdout)


def sync_from_railway(
    *,
    project_dir: str | Path,
    project_id: str,
    service_id: str,
    environment_id: str,
    railway_bin: str | None = None,
    config_path: str | Path | None = None,
    rebuild: bool = True,
    probe_fn: Callable[[], dict] | None = None,
    fetch_archive_fn: Callable[[Sequence[str]], bytes] | None = None,
    rebuild_fn: Callable[[dict], dict] | None = None,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> dict:
    """Sync Railway's active daily-sources delta to local Mac and rebuild deterministically."""
    root = Path(project_dir).resolve()
    local_root = root / "data/local"
    cfg_path = Path(config_path).resolve() if config_path else (local_root / "daily-update.json")
    config = strict_json(load_private(cfg_path))
    if not isinstance(config, dict) or config.get("schema") != "daily-update-v1":
        raise ValueError("Invalid local daily-update.json configuration")

    state_dir = Path(config["state_dir"])
    if not state_dir.is_absolute():
        state_dir = root / state_dir
    output_root = Path(config["output_root"])
    if not output_root.is_absolute():
        output_root = root / output_root
    state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    output_root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _save_sync_status(payload: dict) -> dict:
        save_private_json(output_root / "railway-sync-status.json", payload, replace=True)
        return payload

    now_iso = datetime.now(timezone.utc).isoformat()
    key_status = {"temporary_key_revoked": None}

    def _do_sync_under_lock():
        lock_fd = os.open(state_dir / ".daily.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(lock_fd, "a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno in (errno.EACCES, errno.EAGAIN):
                    raise DailyUpdateAlreadyRunning("Local daily update or sync is already running") from None
                raise

            if probe_fn is not None:
                remote = probe_fn()
                fetch_fn = fetch_archive_fn
                ctx = None
            else:
                rbin = railway_bin or default_railway_bin()
                ctx = ephemeral_railway_ssh_key(rbin, runner=runner)

            def _execute_with_remote(remote_data: dict, fetcher: Callable[[Sequence[str]], bytes]):
                if remote_data.get("locked"):
                    return {"status": "skipped", "reason_code": "remote_update_running"}
                remote_snapshot_id = remote_data.get("snapshot_id")
                remote_sources = remote_data.get("sources")
                remote_files = remote_data.get("files") or {}
                if not isinstance(remote_sources, dict) or not remote_sources:
                    raise ValueError("Remote Railway sources metadata is empty")

                translated_sources: dict[str, str] = {}
                allowed_prefixes: set[str] = set()
                for key, value in remote_sources.items():
                    if key not in _ALLOWED_SOURCE_KEYS or not isinstance(value, str):
                        continue
                    local_target = translate_remote_path(value, local_root)
                    translated_sources[key] = str(local_target)
                    rel = local_target.relative_to(local_root)
                    if rel.parts[0] == "daily-sources" and len(rel.parts) >= 2:
                        allowed_prefixes.add(f"daily-sources/{rel.parts[1]}/")

                to_download, reusable = compute_delta_files(remote_files, local_root)
                local_snap = _local_snapshot_id(output_root)
                pointer_path = state_dir / "current-sources.json"
                last_synced_remote_id = None
                if pointer_path.is_file() and not pointer_path.is_symlink():
                    try:
                        last_synced_remote_id = strict_json(load_private(pointer_path)).get(
                            "synced_from_railway_snapshot_id"
                        )
                    except (OSError, ValueError):
                        last_synced_remote_id = None
                non_locator_missing = [p for p in to_download if not p.endswith("/metadata-source.json")]
                non_locator_reusable = [p for p in reusable if not p.endswith("/metadata-source.json")]
                locators_present = all(
                    (local_root / p).is_file()
                    for p in remote_files
                    if p.endswith("/metadata-source.json")
                )
                if (
                    remote_snapshot_id
                    and local_snap is not None
                    and (local_snap == remote_snapshot_id or last_synced_remote_id == remote_snapshot_id)
                    and not non_locator_missing
                    and not non_locator_reusable
                    and locators_present
                ):
                    return {
                        "status": "already_synced",
                        "snapshot_id": local_snap,
                        "remote_snapshot_id": remote_snapshot_id,
                        "markets": {"TW": remote_data.get("as_of_TW"), "US": remote_data.get("as_of_US")},
                    }

                for rel_path, src_path in reusable.items():
                    target = local_root / rel_path
                    if not target.exists():
                        _atomic_write_private_bytes(target, load_private(src_path))

                if to_download:
                    archive_bytes = fetcher(to_download)
                    extract_private_tar_gz(archive_bytes, local_root, allowed_prefixes=sorted(allowed_prefixes))

                # Relocate metadata-source.json inside synced US dir and verify translated paths.
                us_dir_str = translated_sources.get("us_dir")
                if us_dir_str:
                    rewrite_synced_metadata_source(Path(us_dir_str), local_root)

                save_private_json(
                    state_dir / "current-sources.json",
                    {
                        "schema": "daily-current-sources-v1",
                        "sources": translated_sources,
                        "refreshed_at": now_iso,
                    },
                    replace=True,
                )
                return {
                    "status": "downloaded",
                    "translated_sources": translated_sources,
                    "remote_snapshot_id": remote_snapshot_id,
                    "remote_markets": {"TW": remote_data.get("as_of_TW"), "US": remote_data.get("as_of_US")},
                    "files_downloaded": len(to_download),
                    "files_reused_locally": len(reusable),
                }

            if ctx is None:
                if fetch_fn is None:
                    raise ValueError("fetch_archive_fn required when probe_fn is supplied")
                return _execute_with_remote(remote, fetch_fn)

            with ctx as (priv_path, status_dict):
                key_status.update(status_dict)
                rbin = railway_bin or default_railway_bin()
                probe_json = _run_remote_ssh(
                    rbin,
                    project_id=project_id,
                    service_id=service_id,
                    environment_id=environment_id,
                    priv_key_path=priv_path,
                    python_code=_REMOTE_PROBE_SCRIPT,
                    runner=runner,
                )
                remote = strict_json(probe_json)

                def _ssh_fetch(paths: Sequence[str]) -> bytes:
                    encoded = _run_remote_ssh(
                        rbin,
                        project_id=project_id,
                        service_id=service_id,
                        environment_id=environment_id,
                        priv_key_path=priv_path,
                        python_code=_REMOTE_FETCH_SCRIPT,
                        stdin_text=json.dumps(list(paths)),
                        timeout=600,
                        runner=runner,
                    )
                    return base64.b64decode(encoded.encode("ascii"))

                outcome = _execute_with_remote(remote, _ssh_fetch)
            key_status["temporary_key_revoked"] = status_dict["temporary_key_revoked"]
            return outcome

    try:
        stage_result = _do_sync_under_lock()
    except DailyUpdateAlreadyRunning:
        return {"schema": "railway-sync-status-v1", "status": "skipped", "reason_code": "already_running"}

    if stage_result["status"] in ("skipped", "already_synced"):
        return _save_sync_status({
            "schema": "railway-sync-status-v1",
            "synced_at": now_iso,
            **stage_result,
            **({"temporary_key_revoked": key_status["temporary_key_revoked"]}
               if key_status["temporary_key_revoked"] is not None else {}),
        })

    rebuild_cfg = {
        **config,
        "state_dir": str(state_dir),
        "sync_root": str(local_root / "daily-sources"),
        "output_root": str(output_root),
        "prune_old_run_bundles": True,
        "prune_old_daily_sources": True,
    }
    if rebuild:
        try:
            if rebuild_fn is not None:
                build_result = rebuild_fn(rebuild_cfg)
            else:
                build_result = run_daily_update(rebuild_cfg, refresh=False, send=False)
        except DailyUpdateAlreadyRunning:
            return _save_sync_status({
                "schema": "railway-sync-status-v1",
                "synced_at": now_iso,
                "status": "skipped",
                "reason_code": "already_running",
                **({"temporary_key_revoked": key_status["temporary_key_revoked"]}
                   if key_status["temporary_key_revoked"] is not None else {}),
            })
        local_snap = build_result.get("snapshot_id") or _local_snapshot_id(output_root)
        remote_snap = stage_result["remote_snapshot_id"]
        website_status = (build_result.get("website") or {}).get("status") if isinstance(build_result.get("website"), dict) else None
        ok = build_result.get("status") == "complete" and website_status in ("published_local", "unchanged_retained")
        if ok and remote_snap:
            save_private_json(
                state_dir / "current-sources.json",
                {
                    "schema": "daily-current-sources-v1",
                    "sources": stage_result["translated_sources"],
                    "refreshed_at": now_iso,
                    "synced_from_railway_snapshot_id": remote_snap,
                },
                replace=True,
            )
        summary = {
            "schema": "railway-sync-status-v1",
            "synced_at": now_iso,
            "status": "synced" if ok else "rebuild_attention_required",
            "remote_snapshot_id": remote_snap,
            "local_snapshot_id": local_snap,
            "snapshot_match": bool(remote_snap and local_snap == remote_snap),
            "markets": stage_result["remote_markets"],
            "files_downloaded": stage_result["files_downloaded"],
            "files_reused_locally": stage_result["files_reused_locally"],
            "website": build_result.get("website"),
        }
    else:
        summary = {
            "schema": "railway-sync-status-v1",
            "synced_at": now_iso,
            "status": "synced_sources_only",
            "remote_snapshot_id": stage_result["remote_snapshot_id"],
            "markets": stage_result["remote_markets"],
            "files_downloaded": stage_result["files_downloaded"],
            "files_reused_locally": stage_result["files_reused_locally"],
        }
    if key_status["temporary_key_revoked"] is not None:
        summary["temporary_key_revoked"] = key_status["temporary_key_revoked"]
    return _save_sync_status(summary)


def main(argv: Sequence[str] | None = None) -> int:
    parser = ArgumentParser(description="Synchronize Railway daily sources into local data/local and rebuild")
    parser.add_argument("--project-dir", type=Path, default=Path.cwd())
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--service-id", required=True)
    parser.add_argument("--environment-id", required=True)
    parser.add_argument("--railway-bin")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--no-rebuild", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = sync_from_railway(
            project_dir=args.project_dir,
            project_id=args.project_id,
            service_id=args.service_id,
            environment_id=args.environment_id,
            railway_bin=args.railway_bin,
            config_path=args.config,
            rebuild=not args.no_rebuild,
        )
    except Exception:
        result = {"schema": "railway-sync-status-v1", "status": "failed", "reason_code": "sync_failed"}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] in ("synced", "already_synced", "synced_sources_only", "skipped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
