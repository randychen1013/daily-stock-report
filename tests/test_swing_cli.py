"""The low-comparison command requires explicit rules and preserves uncertainty."""

from fractions import Fraction
import json

import pytest

from daily_stock_report import cli, parse_snapshot
from daily_stock_report.market_data.importer import ResearchLowInput


def arguments():
    return ["swing-research", "local", "--market", "US", "--benchmark", "US_INDEX",
            "--first", "2026-01-01", "--second", "2026-02-01", "--left", "1", "--right", "1", "--radius", "0"]


def test_command_calls_core_with_explicit_parameters_and_research_identity(monkeypatch, capsys):
    from types import SimpleNamespace
    calls = []
    source = SimpleNamespace(market="market-object", lows={"sample": ()}, snapshot_id="source-id",
                             quality={"price_basis": "provider-close-unverified-v1", "limitations": ["sample_universe_not_marketwide"]})
    monkeypatch.setattr(cli, "build_research_low_input", lambda directory, market: source)
    def compare(market, lows, benchmark, first, second, **parameters):
        calls.append((market, lows, benchmark, first.isoformat(), second.isoformat(), parameters))
        return {"status": "complete", "matched_symbols": []}
    monkeypatch.setattr(cli, "compare_swing_lows", compare)
    assert cli.main(arguments()) == 0
    assert calls == [("market-object", {"sample": ()}, "US_INDEX", "2026-01-01", "2026-02-01",
                      {"left": 1, "right": 1, "radius": 0})]
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "local_research"
    assert result["source_snapshot_id"] == "source-id"
    assert result["price_basis"] == "provider-close-unverified-v1"
    assert "sample_universe_not_marketwide" in result["research_warnings"]


def test_actual_core_runs_through_cli_and_returns_matching_symbols(payload_factory, monkeypatch, capsys):
    from daily_stock_report.swings import LowBar
    market = parse_snapshot(payload_factory(histories=(253, 253), markets=("US",))).markets[0]
    dates = [session.date for session in market.sessions]
    lows = {}
    for instrument in market.universe:
        values = [100] * len(dates)
        values[50], values[100] = (10, 5) if instrument.symbol == "US_INDEX" else (10, 20)
        lows[instrument.symbol] = tuple(LowBar(day, Fraction(value), market.cutoff) for day, value in zip(dates, values))
    source = ResearchLowInput(market, lows, "fixed-source", {"price_basis": "provider-close-unverified-v1", "limitations": []})
    monkeypatch.setattr(cli, "build_research_low_input", lambda directory, market: source)
    args = arguments(); args[args.index("--first") + 1] = dates[50].isoformat(); args[args.index("--second") + 1] = dates[100].isoformat()
    assert cli.main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["matched_symbols"] == ["US_S0", "US_S1"]
    args[args.index("--second") + 1] = dates[-1].isoformat()
    assert cli.main(args) == 1
    assert json.loads(capsys.readouterr().out)["matched_symbols"] is None


@pytest.mark.parametrize("flag", ["--left", "--right", "--radius", "--first", "--second", "--benchmark"])
def test_required_values_have_no_silent_defaults(flag):
    args = arguments(); index = args.index(flag); del args[index:index + 2]
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2


def test_swing_configuration_error_is_safe_json(monkeypatch, capsys):
    from types import SimpleNamespace
    from daily_stock_report.swings import SwingConfigurationError
    source = SimpleNamespace(market=None, lows={}, snapshot_id="source", quality={})
    monkeypatch.setattr(cli, "build_research_low_input", lambda directory, market: source)
    def fail(*args, **kwargs):
        raise SwingConfigurationError("invalid_parameter", "Rules are outside their bounds.")
    monkeypatch.setattr(cli, "compare_swing_lows", fail)
    assert cli.main(arguments()) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err)["error"] == "invalid_swing_request"
    assert "Traceback" not in captured.err
