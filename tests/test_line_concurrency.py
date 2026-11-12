"""Run actual SQLite connection races in an isolated temporary child database."""

import json
import os
from pathlib import Path
import subprocess
import sys


def test_line_sqlite_concurrency_gate_preserves_all_fifteen_race_invariants():
    repository = Path(__file__).resolve().parents[1]
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith(("DJANGO_", "STOCK_REPORT_")) and key != "APP_BUILD_REF"}
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    process = subprocess.run([sys.executable, "scripts/check_line_concurrency.py"], cwd=repository,
                             env=environment, capture_output=True, text=True, timeout=90, check=False)
    assert process.returncode == 0, process.stderr
    # json.loads also rejects trailing logs or a second JSON document on stdout.
    summary = json.loads(process.stdout)
    assert summary["status"] == "passed"
    assert summary["case_runs"] == 15 and summary["all_invariants_passed"] is True
    assert summary["journal_mode"] == "delete" and summary["database"] == "temporary_file"
    assert summary["timeout_seconds"] == 2 and summary["temporary_directory_cleanup"] == "completed"
    assert isinstance(summary["sqlite_version"], str) and summary["sqlite_version"]
    assert "test-settings" in summary["hashing"] and "MD5" in summary["hashing"]

    rows = summary["representative_results"]
    assert len(rows) == 3
    cases = {row["case"]: row for row in rows}
    assert set(cases) == {"correct_same_intent", "wrong_first_failure", "wrong_fifth_failure"}
    for row in rows:
        assert row["passed"] is True and row["separate_connections"] is True
        assert row["password_checks_reached"] == 2 and row["receipts"] == 1
        assert 1 <= row["repeat"] <= 5
    correct = cases["correct_same_intent"]
    assert correct["outcomes"] == {"line_concurrent_update": 1, "success": 1}
    assert correct["connections"] == correct["verified_identities"] == 1
    assert correct["intent_state"] == "confirmed" and correct["failed_attempts"] == 0
    assert correct["locked"] is False
    for name, expected_error, expected_failures, locked in (
            ("wrong_first_failure", "line_password_invalid", 1, False),
            ("wrong_fifth_failure", "line_reauth_limited", 5, True)):
        row = cases[name]
        assert row["outcomes"] == {expected_error: 1, "line_concurrent_update": 1}
        assert row["connections"] == row["verified_identities"] == 0
        assert row["intent_state"] == "claimed" and row["failed_attempts"] == expected_failures
        assert row["locked"] is locked

    # The child reports aggregate evidence rather than identifiers or local paths.
    private_fields = {"username", "password", "owner_id", "intent_id", "event_id", "connection_id",
                      "line_user_id", "actor_id", "target_id", "binding_code", "code", "message",
                      "body", "signature", "channel_secret", "secret", "database_path", "temp_path"}
    pending = [summary]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            assert not private_fields & set(value)
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str):
            assert not Path(value).is_absolute()
    for synthetic_private_value in ("Synthetic-concurrency-only!2048", "isolated-synthetic-channel-only-2026",
                                    "synthetic-wrong-value", "synthetic_", "isolated_"):
        assert synthetic_private_value not in process.stdout
