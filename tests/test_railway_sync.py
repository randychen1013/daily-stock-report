"""Tests for Railway -> Mac synchronized daily data replication."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tarfile

import pytest

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.railway_sync import (
    compute_delta_files,
    ephemeral_railway_ssh_key,
    extract_private_tar_gz,
    rewrite_synced_metadata_source,
    sync_from_railway,
    translate_remote_path,
)


def _tar_bytes(entries: list[tuple[str, bytes, int]]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data, mtype in entries:
            info = tarfile.TarInfo(name=name)
            info.type = mtype
            if mtype == tarfile.REGTYPE:
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
            else:
                info.linkname = "/etc/passwd"
                tf.addfile(info)
    return buf.getvalue()


def test_translate_remote_path_allows_sources_and_blocks_sensitive_or_traversal(tmp_path):
    local_root = tmp_path / "data" / "local"
    local_root.mkdir(parents=True, mode=0o700)
    assert translate_remote_path("/data/local/daily-sources/US-2026-11-18", local_root) == (
        local_root / "daily-sources/US-2026-11-18"
    )
    assert translate_remote_path("/data/local/tw-prices-20261113-v1", local_root) == (
        local_root / "tw-prices-20261113-v1"
    )
    for bad in (
        "/etc/passwd",
        "/data/local/../secret",
        "/data/local/web/db.sqlite3",
        "/data/local/market-data-credentials/keys.json",
        "/data/local/outputs/daily-web-bundle.sqlite3",
    ):
        with pytest.raises(ValueError):
            translate_remote_path(bad, local_root)


def test_compute_delta_files_reuses_identical_local_files_by_basename_and_sha(tmp_path):
    local_root = tmp_path / "local"
    old_us = local_root / "daily-sources/US-2026-11-13"
    old_us.mkdir(parents=True, mode=0o700)
    day_bytes = b'{"day":"2026-11-12"}'
    (old_us / "day-2026-11-12.json").write_bytes(day_bytes)
    day_sha = hashlib.sha256(day_bytes).hexdigest()

    remote_manifest = {
        "daily-sources/US-2026-11-18/day-2026-11-12.json": day_sha,
        "daily-sources/US-2026-11-18/day-2026-11-18.json": "a" * 64,
    }
    to_download, reusable = compute_delta_files(remote_manifest, local_root)
    assert to_download == ["daily-sources/US-2026-11-18/day-2026-11-18.json"]
    assert reusable == {
        "daily-sources/US-2026-11-18/day-2026-11-12.json": old_us / "day-2026-11-12.json"
    }


def test_extract_private_tar_gz_enforces_prefixes_permissions_and_rejects_traversal_or_symlinks(tmp_path):
    dest = tmp_path / "local"
    dest.mkdir(mode=0o700)
    good = _tar_bytes([("daily-sources/US-2026-11-18/identity.json", b'{"ok":true}', tarfile.REGTYPE)])
    written = extract_private_tar_gz(good, dest, allowed_prefixes=("daily-sources/US-2026-11-18/",))
    assert written == [dest / "daily-sources/US-2026-11-18/identity.json"]
    assert (dest / "daily-sources/US-2026-11-18/identity.json").stat().st_mode & 0o777 == 0o600

    for bad_archive in (
        _tar_bytes([("daily-sources/US-2026-11-18/../../escape.json", b"x", tarfile.REGTYPE)]),
        _tar_bytes([("web/db.sqlite3", b"x", tarfile.REGTYPE)]),
        _tar_bytes([("daily-sources/US-2026-11-18/link", b"", tarfile.SYMTYPE)]),
    ):
        with pytest.raises(ValueError):
            extract_private_tar_gz(bad_archive, dest, allowed_prefixes=("daily-sources/US-2026-11-18/",))


def test_rewrite_synced_metadata_source_relocates_cloud_prefix(tmp_path):
    local_root = tmp_path / "local"
    seed = local_root / "us-verification-20261112-v1"
    seed.mkdir(parents=True, mode=0o700)
    us_dir = local_root / "daily-sources/US-2026-11-18"
    us_dir.mkdir(parents=True, mode=0o700)
    save_private_json(us_dir / "metadata-source.json", {
        "schema": "us-prior-metadata-source-v1",
        "directory": "/data/local/us-verification-20261112-v1",
        "as_of": "2026-11-12",
    })
    rewrite_synced_metadata_source(us_dir, local_root)
    rewritten = json.loads((us_dir / "metadata-source.json").read_text())
    assert rewritten["directory"] == str(seed.resolve())


def test_ephemeral_railway_ssh_key_always_revokes_and_cleans_up_on_error():
    calls = []

    def fake_runner(cmd, **kwargs):
        calls.append(cmd)
        if cmd[0] == "ssh-keygen":
            out_idx = cmd.index("-f") + 1
            key_path = Path(cmd[out_idx])
            key_path.write_text("PRIVATE")
            key_path.chmod(0o600)
            key_path.with_suffix(".pub").write_text("ssh-ed25519 AAAA label\n")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if "sshPublicKeyCreate" in " ".join(cmd):
            return subprocess.CompletedProcess(
                cmd,
                0,
                json.dumps({"data": {"sshPublicKeyCreate": {"id": "key-uuid-1", "fingerprint": "SHA256:fakefp"}}}),
                "",
            )
        if "sshPublicKeyDelete" in " ".join(cmd):
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"data": {"sshPublicKeyDelete": True}}), "")
        return subprocess.CompletedProcess(cmd, 0, "ok\n", "")

    key_dir_seen = None
    with pytest.raises(RuntimeError, match="boom"):
        with ephemeral_railway_ssh_key("/bin/railway", runner=fake_runner) as (priv_path, status):
            key_dir_seen = priv_path.parent
            assert priv_path.is_file()
            assert status["key_id"] == "key-uuid-1"
            assert status["fingerprint"] == "SHA256:fakefp"
            raise RuntimeError("boom")

    assert key_dir_seen is not None and not key_dir_seen.exists()
    delete_cmds = [c for c in calls if "sshPublicKeyDelete" in " ".join(c)]
    assert len(delete_cmds) == 1
    assert "key-uuid-1" in " ".join(delete_cmds[0])


def test_sync_from_railway_downloads_delta_rebuilds_offline_and_verifies_snapshot_match(tmp_path):
    project_dir = tmp_path / "repo"
    local_root = project_dir / "data/local"
    for rel in (
        "daily-update-state",
        "daily-sources/US-2026-11-13",
        "outputs",
        "us-verification-20261112-v1",
        "tw-prices-20261113-v1",
        "tw-extras-20261113-v1",
        "tw-official-events-20261114",
        "tw-history-supplement-20261113-v1",
        "web",
    ):
        (local_root / rel).mkdir(parents=True, mode=0o700)
    (local_root / "web/db.sqlite3").write_bytes(b"local-member-db-must-stay-untouched")

    reused_bytes = b'{"reused":true}'
    reused_path = local_root / "daily-sources/US-2026-11-13/day-2026-11-12.json"
    reused_path.write_bytes(reused_bytes)
    reused_path.chmod(0o600)
    reused_sha = hashlib.sha256(reused_bytes).hexdigest()

    new_day_bytes = b'{"day":"2026-11-18"}'
    new_day_sha = hashlib.sha256(new_day_bytes).hexdigest()
    meta_src_bytes = json.dumps({
        "schema": "us-prior-metadata-source-v1",
        "directory": "/data/local/us-verification-20261112-v1",
        "as_of": "2026-11-12",
    }).encode()
    meta_src_sha = hashlib.sha256(meta_src_bytes).hexdigest()
    tw_plan_bytes = b'{"as_of":"2026-11-19"}'
    tw_plan_sha = hashlib.sha256(tw_plan_bytes).hexdigest()

    save_private_json(local_root / "daily-update.json", {
        "schema": "daily-update-v1",
        "delivery_mode": "web_only",
        "state_dir": str(local_root / "daily-update-state"),
        "sync_root": str(local_root / "daily-sources"),
        "output_root": str(local_root / "outputs"),
        "sources": {
            "tw_source_dir": str(local_root / "daily-sources/TW-2026-11-16-fast/source"),
            "tw_prices_dir": str(local_root / "tw-prices-20261113-v1"),
            "us_dir": str(local_root / "daily-sources/US-2026-11-13"),
        },
    })

    remote_probe = {
        "locked": False,
        "snapshot_id": "daily-tw-2026-11-19-us-2026-11-18-abcd1234",
        "as_of_TW": "2026-11-19",
        "as_of_US": "2026-11-18",
        "sources": {
            "tw_source_dir": "/data/local/daily-sources/TW-2026-11-19/source",
            "tw_daily_dir": "/data/local/daily-sources/TW-2026-11-19/daily",
            "tw_prices_dir": "/data/local/tw-prices-20261113-v1",
            "tw_extras_dir": "/data/local/tw-extras-20261113-v1",
            "tw_events_dir": "/data/local/tw-official-events-20261114",
            "tw_supplement_dir": "/data/local/tw-history-supplement-20261113-v1",
            "us_dir": "/data/local/daily-sources/US-2026-11-18",
        },
        "files": {
            "daily-sources/US-2026-11-18/day-2026-11-12.json": reused_sha,
            "daily-sources/US-2026-11-18/day-2026-11-18.json": new_day_sha,
            "daily-sources/US-2026-11-18/metadata-source.json": meta_src_sha,
            "daily-sources/TW-2026-11-19/source/plan.json": tw_plan_sha,
        },
    }
    tar_payload = _tar_bytes([
        ("daily-sources/US-2026-11-18/day-2026-11-18.json", new_day_bytes, tarfile.REGTYPE),
        ("daily-sources/US-2026-11-18/metadata-source.json", meta_src_bytes, tarfile.REGTYPE),
        ("daily-sources/TW-2026-11-19/source/plan.json", tw_plan_bytes, tarfile.REGTYPE),
    ])

    def fake_probe():
        return remote_probe

    downloaded_lists = []

    def fake_fetch(paths):
        downloaded_lists.append(list(paths))
        return tar_payload

    rebuilt = []

    def fake_rebuild(config):
        rebuilt.append(config)
        db = Path(config["output_root"]) / "daily-web-bundle.sqlite3"
        with sqlite3.connect(db) as con:
            con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
            con.executemany("INSERT OR REPLACE INTO meta VALUES (?, ?)", [
                ("snapshot_id", remote_probe["snapshot_id"]),
                ("as_of_TW", "2026-11-19"),
                ("as_of_US", "2026-11-18"),
            ])
        return {
            "status": "complete",
            "snapshot_id": remote_probe["snapshot_id"],
            "markets": {"TW": {"as_of": "2026-11-19"}, "US": {"as_of": "2026-11-18"}},
            "website": {"status": "published_local", "snapshot_id": remote_probe["snapshot_id"]},
        }

    result = sync_from_railway(
        project_dir=project_dir,
        project_id="proj-1",
        service_id="svc-1",
        environment_id="env-1",
        probe_fn=fake_probe,
        fetch_archive_fn=fake_fetch,
        rebuild_fn=fake_rebuild,
    )
    assert result["status"] == "synced"
    assert result["snapshot_match"] is True
    assert result["files_reused_locally"] == 1
    assert result["files_downloaded"] == 3
    assert "daily-sources/US-2026-11-18/day-2026-11-12.json" not in downloaded_lists[0]
    assert (local_root / "daily-sources/US-2026-11-18/day-2026-11-12.json").read_bytes() == reused_bytes
    assert json.loads((local_root / "daily-sources/US-2026-11-18/metadata-source.json").read_text())["directory"] == str(
        (local_root / "us-verification-20261112-v1").resolve()
    )
    assert (local_root / "web/db.sqlite3").read_bytes() == b"local-member-db-must-stay-untouched"
    assert len(rebuilt) == 1

    # Second run detects already-synced state (even if local build cutoff produced a distinct local snapshot_id).
    with sqlite3.connect(local_root / "outputs/daily-web-bundle.sqlite3") as con:
        con.execute("INSERT OR REPLACE INTO meta VALUES ('snapshot_id', 'daily-tw-2026-11-19-us-2026-11-18-localbuild')")
    second = sync_from_railway(
        project_dir=project_dir,
        project_id="proj-1",
        service_id="svc-1",
        environment_id="env-1",
        probe_fn=fake_probe,
        fetch_archive_fn=lambda paths: pytest.fail("already synced must not download"),
        rebuild_fn=lambda cfg: pytest.fail("already synced must not rebuild"),
    )
    assert second["status"] == "already_synced"
    assert second["remote_snapshot_id"] == remote_probe["snapshot_id"]
    assert second["snapshot_id"] == "daily-tw-2026-11-19-us-2026-11-18-localbuild"


def test_ephemeral_railway_ssh_key_detects_graphql_revoke_errors():
    def fake_runner(cmd, **kwargs):
        if cmd[0] == "ssh-keygen":
            key_path = Path(cmd[cmd.index("-f") + 1])
            key_path.write_text("PRIVATE")
            key_path.chmod(0o600)
            key_path.with_suffix(".pub").write_text("ssh-ed25519 AAAA label\n")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if "sshPublicKeyCreate" in " ".join(cmd):
            return subprocess.CompletedProcess(
                cmd, 0,
                json.dumps({"data": {"sshPublicKeyCreate": {"id": "key-uuid-2", "fingerprint": "SHA256:fp"}}}),
                "",
            )
        if "sshPublicKeyDelete" in " ".join(cmd):
            return subprocess.CompletedProcess(
                cmd, 0,
                json.dumps({"data": {"sshPublicKeyDelete": None}, "errors": [{"message": "Unauthorized"}]}),
                "",
            )
        return subprocess.CompletedProcess(cmd, 0, "", "")

    with ephemeral_railway_ssh_key("/bin/railway", runner=fake_runner) as (_priv, status):
        pass
    assert status["temporary_key_revoked"] is False


def test_sync_from_railway_does_not_lock_already_synced_on_failed_rebuild_or_no_rebuild_and_handles_busy(tmp_path):
    from daily_stock_report.daily_update import DailyUpdateAlreadyRunning

    project_dir = tmp_path / "repo"
    local_root = project_dir / "data/local"
    for rel in ("daily-update-state", "daily-sources", "outputs", "tw-prices-20261113-v1"):
        (local_root / rel).mkdir(parents=True, mode=0o700)
    save_private_json(local_root / "daily-update.json", {
        "schema": "daily-update-v1",
        "delivery_mode": "web_only",
        "state_dir": str(local_root / "daily-update-state"),
        "sync_root": str(local_root / "daily-sources"),
        "output_root": str(local_root / "outputs"),
        "sources": {
            "tw_source_dir": str(local_root / "daily-sources/TW-2026-11-19/source"),
            "tw_prices_dir": str(local_root / "tw-prices-20261113-v1"),
            "us_dir": str(local_root / "daily-sources/US-2026-11-18"),
        },
    })
    # Pre-seed old local bundle so local_snap is non-None (this is what previously triggered premature already_synced!)
    with sqlite3.connect(local_root / "outputs/daily-web-bundle.sqlite3") as con:
        con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
        con.execute("INSERT INTO meta VALUES ('snapshot_id', 'old-local-snap')")

    plan_bytes = b'{"as_of":"2026-11-19"}'
    remote_probe = {
        "locked": False,
        "snapshot_id": "remote-new-snap",
        "as_of_TW": "2026-11-19",
        "as_of_US": "2026-11-18",
        "sources": {
            "tw_source_dir": "/data/local/daily-sources/TW-2026-11-19/source",
            "tw_prices_dir": "/data/local/tw-prices-20261113-v1",
            "us_dir": "/data/local/daily-sources/US-2026-11-18",
        },
        "files": {"daily-sources/TW-2026-11-19/source/plan.json": hashlib.sha256(plan_bytes).hexdigest()},
    }
    tar_payload = _tar_bytes([("daily-sources/TW-2026-11-19/source/plan.json", plan_bytes, tarfile.REGTYPE)])

    # 1. --no-rebuild downloads sources without stamping synced_from_railway_snapshot_id
    r_no_rebuild = sync_from_railway(
        project_dir=project_dir, project_id="p", service_id="s", environment_id="e",
        rebuild=False, probe_fn=lambda: remote_probe, fetch_archive_fn=lambda _: tar_payload,
    )
    assert r_no_rebuild["status"] == "synced_sources_only"
    ptr = json.loads((local_root / "daily-update-state/current-sources.json").read_text())
    assert "synced_from_railway_snapshot_id" not in ptr

    # 2. Failed/held rebuild must NOT stamp synced_from_railway_snapshot_id either
    r_failed = sync_from_railway(
        project_dir=project_dir, project_id="p", service_id="s", environment_id="e",
        probe_fn=lambda: remote_probe, fetch_archive_fn=lambda _: pytest.fail("already downloaded"),
        rebuild_fn=lambda cfg: {"status": "attention_required", "website": {"status": "held_history_regression"}},
    )
    assert r_failed["status"] == "rebuild_attention_required"
    ptr2 = json.loads((local_root / "daily-update-state/current-sources.json").read_text())
    assert "synced_from_railway_snapshot_id" not in ptr2

    # 3. Concurrent DailyUpdateAlreadyRunning during rebuild returns clean skipped status
    def busy_rebuild(_cfg):
        raise DailyUpdateAlreadyRunning("busy")

    r_busy = sync_from_railway(
        project_dir=project_dir, project_id="p", service_id="s", environment_id="e",
        probe_fn=lambda: remote_probe, fetch_archive_fn=lambda _: pytest.fail("already downloaded"),
        rebuild_fn=busy_rebuild,
    )
    assert r_busy["status"] == "skipped" and r_busy["reason_code"] == "already_running"

    # 4. Subsequent successful rebuild succeeds, stamps synced_from_railway_snapshot_id, and passes prune_old_daily_sources
    seen_cfg = {}

    def ok_rebuild(cfg):
        seen_cfg.update(cfg)
        return {"status": "complete", "snapshot_id": "remote-new-snap", "website": {"status": "published_local"}}

    r_ok = sync_from_railway(
        project_dir=project_dir, project_id="p", service_id="s", environment_id="e",
        probe_fn=lambda: remote_probe, fetch_archive_fn=lambda _: pytest.fail("already downloaded"),
        rebuild_fn=ok_rebuild,
    )
    assert r_ok["status"] == "synced"
    assert seen_cfg["prune_old_daily_sources"] is True
    assert seen_cfg["sync_root"] == str(local_root / "daily-sources")
    ptr3 = json.loads((local_root / "daily-update-state/current-sources.json").read_text())
    assert ptr3["synced_from_railway_snapshot_id"] == "remote-new-snap"
