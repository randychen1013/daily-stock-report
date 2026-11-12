"""Exercise the installed package through real subprocess CLI boundaries."""

import json
import subprocess
import sys

import pytest


def invoke(*arguments, cwd):
    return subprocess.run([sys.executable, "-m", "daily_stock_report.cli", *map(str, arguments)],
                          cwd=cwd, capture_output=True, text=True, timeout=15, check=False)


def save_snapshot(tmp_path, payload):
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_demo_is_reproducible_json_with_honest_scope_and_expected_results(tmp_path):
    first = invoke("demo", cwd=tmp_path)
    second = invoke("demo", cwd=tmp_path)
    assert first.returncode == second.returncode == 0
    assert first.stderr == second.stderr == ""
    assert first.stdout == second.stdout
    assert first.stdout.endswith("\n")
    result = json.loads(first.stdout)
    assert result["is_demo"] is True
    assert result["mode"] == "offline_validation"
    assert result["scope"] == "declared_snapshot_universe"
    assert result["status"] == "complete"
    assert [market["market"] for market in result["markets"]] == ["TW", "US"]
    for market in result["markets"]:
        prefix = market["market"]
        by_symbol = {row["symbol"]: row for row in market["securities"]}
        assert [by_symbol[f"{prefix}_S{i}"]["rs"] for i in range(4)] == [1, 33, 66, 99]
        assert market["matched_symbols"] == [f"{prefix}_S3"]
        assert market["counts"]["matched"] == 1


def test_demo_snapshot_can_be_saved_and_screened_through_same_path(tmp_path):
    snapshot = invoke("demo", "--snapshot", cwd=tmp_path)
    assert snapshot.returncode == 0
    assert snapshot.stderr == ""
    payload = json.loads(snapshot.stdout)
    assert payload["schema_version"] == "1"
    assert payload["is_demo"] is True
    assert payload["snapshot_id"] == "synthetic-demo-v1"
    path = tmp_path / "exported-demo.json"
    path.write_text(snapshot.stdout, encoding="utf-8")
    screened = invoke("screen", path, cwd=tmp_path)
    demo = invoke("demo", cwd=tmp_path)
    assert screened.returncode == 0
    assert screened.stderr == ""
    assert screened.stdout == demo.stdout


def test_screen_does_not_mutate_input_or_create_files(payload_factory, tmp_path):
    path = save_snapshot(tmp_path, payload_factory())
    before = path.read_bytes()
    before_files = set(tmp_path.iterdir())
    result = invoke("screen", path, cwd=tmp_path)
    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout)["status"] == "complete"
    assert path.read_bytes() == before
    assert set(tmp_path.iterdir()) == before_files


def test_incomplete_market_has_report_on_stdout_and_exit_one(payload_factory, tmp_path):
    payload = payload_factory()
    payload["markets"][0]["series"].pop(0)
    result = invoke("screen", save_snapshot(tmp_path, payload), cwd=tmp_path)
    assert result.returncode == 1
    assert result.stderr == ""
    report = json.loads(result.stdout)
    assert report["status"] == "incomplete"
    blocked, healthy = report["markets"]
    assert blocked["matched_symbols"] is None
    assert all(row["rs"] is None and row["matches"] is None for row in blocked["securities"])
    assert healthy["status"] == "complete"
    assert healthy["counts"]["ranked"] == 4


@pytest.mark.parametrize("histories,threshold,operator,ranking_status", [
    ((64, 127, 190, 253), 99, ">", "ranked"),
    ((253,), 1, ">=", "insufficient_population"),
])
def test_complete_zero_or_unrankable_results_still_exit_zero(
    payload_factory, tmp_path, histories, threshold, operator, ranking_status
):
    payload = payload_factory(histories=histories, markets=("TW",),
                              filters={"rs_threshold": threshold, "rs_operator": operator,
                                       "sma_enabled": False, "rs_line_mode": None})
    result = invoke("screen", save_snapshot(tmp_path, payload), cwd=tmp_path)
    assert result.returncode == 0
    assert result.stderr == ""
    market = json.loads(result.stdout)["markets"][0]
    assert market["status"] == "complete"
    assert market["ranking_status"] == ranking_status
    assert market["matched_symbols"] == []


@pytest.mark.parametrize("case", ["malformed_json", "unknown_filter", "unsupported_version", "missing_file"])
def test_invalid_snapshot_returns_machine_readable_stderr_and_exit_two(payload_factory, tmp_path, case):
    path = tmp_path / "snapshot.json"
    if case == "malformed_json":
        path.write_text('{"schema_version":', encoding="utf-8")
    elif case != "missing_file":
        payload = payload_factory()
        if case == "unknown_filter":
            payload["markets"][0]["filters"]["swing_low"] = True
        else:
            payload["schema_version"] = "future-version"
        save_snapshot(tmp_path, payload)
    result = invoke("screen", path, cwd=tmp_path)
    assert result.returncode == 2
    assert result.stdout == ""
    error = json.loads(result.stderr)
    assert error["error"] == "invalid_snapshot"
    assert error["issues"]
    assert all(set(issue) == {"code", "path", "message"} for issue in error["issues"])
    assert "Traceback" not in result.stderr
    assert str(tmp_path) not in result.stderr


def test_help_is_readable_and_missing_cli_argument_is_exit_two(tmp_path):
    help_result = invoke("--help", cwd=tmp_path)
    assert help_result.returncode == 0
    assert "demo" in help_result.stdout and "screen" in help_result.stdout
    assert help_result.stderr == ""
    missing = invoke("screen", cwd=tmp_path)
    assert missing.returncode == 2
    assert missing.stdout == ""
    assert missing.stderr
    assert "Traceback" not in missing.stderr
