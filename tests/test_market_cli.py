"""CLI boundaries delegate to modules without hidden downloads or writes."""

from datetime import date
import json
from pathlib import Path

import pytest

from daily_stock_report import cli
from daily_stock_report.market_data.fetch import DataSourceError
from daily_stock_report.market_data.importer import ResearchImport


def test_fetch_delegates_bounded_dates_and_prints_manifest(monkeypatch, capsys, tmp_path):
    calls = []
    def fetch(path, start, end):
        calls.append((path, start, end))
        return {"status": "complete", "source": "FinMind"}
    monkeypatch.setattr(cli, "fetch_sample", fetch)
    assert cli.main(["market-fetch", str(tmp_path / "new"), "--start", "2025-01-01", "--end", "2026-11-11"]) == 0
    assert calls == [(tmp_path / "new", date(2025, 1, 1), date(2026, 11, 11))]
    assert json.loads(capsys.readouterr().out)["status"] == "complete"


@pytest.mark.parametrize("quality", [False, True])
def test_import_selects_snapshot_or_quality_without_download(monkeypatch, capsys, quality):
    calls = []
    def normalize(path, filters):
        calls.append((path, filters))
        return ResearchImport({"schema_version": "2"}, {"usage": "local_noncommercial_research_only"})
    monkeypatch.setattr(cli, "build_research_snapshot", normalize)
    def forbidden(*args, **kwargs):
        raise AssertionError("Import must not download")
    monkeypatch.setattr(cli, "fetch_sample", forbidden)
    args = ["market-import", "local-data"] + (["--quality"] if quality else [])
    assert cli.main(args) == 0
    assert calls == [(Path("local-data"), {"rs_threshold": 80, "rs_operator": ">", "sma_enabled": True, "rs_line_mode": None})]
    assert json.loads(capsys.readouterr().out) == (
        {"usage": "local_noncommercial_research_only"} if quality else {"schema_version": "2"})


def test_import_applies_explicit_filter_overrides(monkeypatch, capsys):
    captured = []
    def normalize(path, filters):
        captured.append(filters)
        return ResearchImport({}, {})
    monkeypatch.setattr(cli, "build_research_snapshot", normalize)
    assert cli.main(["market-import", "local", "--rs-threshold", "90", "--rs-operator", ">=",
                     "--no-sma", "--rs-line", "breakout"]) == 0
    assert captured == [{"rs_threshold": 90, "rs_operator": ">=", "sma_enabled": False, "rs_line_mode": "breakout"}]


@pytest.mark.parametrize("command", ["market-fetch", "market-import"])
def test_source_and_import_errors_are_structured(monkeypatch, capsys, command):
    def fail(*args, **kwargs):
        raise DataSourceError("provider_error", "The source rejected the request.")
    monkeypatch.setattr(cli, "fetch_sample", fail)
    monkeypatch.setattr(cli, "build_research_snapshot", fail)
    args = [command, "local"] + (["--start", "2025-01-01", "--end", "2026-11-11"] if command.endswith("fetch") else [])
    assert cli.main(args) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err) == {"error": "market_data_error", "code": "provider_error",
                                      "message": "The source rejected the request."}


@pytest.mark.parametrize("option,value", [("--start", "20250101"), ("--end", "bad-date")])
def test_fetch_rejects_noncanonical_dates_before_network(capsys, option, value):
    args = ["market-fetch", "local", "--start", "2025-01-01", "--end", "2026-11-11", option, value]
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2


@pytest.mark.parametrize("args", [["--rs-threshold", "0"], ["--rs-threshold", "100"],
                                  ["--rs-threshold", "1.5"], ["--rs-line", "wrong"]])
def test_import_rejects_invalid_settings_before_reading(args):
    with pytest.raises(SystemExit) as error:
        cli.main(["market-import", "local", *args])
    assert error.value.code == 2
