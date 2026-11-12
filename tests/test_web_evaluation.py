"""The web source boundary reports availability without inventing live data."""

from copy import deepcopy
from types import SimpleNamespace

from daily_stock_report.strategy_config import default_settings
from daily_stock_report.webapp.evaluation import evaluate_settings


def test_demo_is_explicit_and_does_not_mutate_saved_parameters(monkeypatch):
    from daily_stock_report.webapp import evaluation
    def forbidden(*args, **kwargs):
        raise AssertionError("Demo must not read external data")
    monkeypatch.setattr(evaluation, "build_research_snapshot", forbidden)
    config = default_settings(); before = deepcopy(config)
    result = evaluate_settings(config)
    assert result["status"] == "complete" and result["is_demo"] is True
    assert "合成" in result["source_name"]
    assert config == before


def test_unknown_benchmark_is_unavailable_instead_of_zero_matches():
    config = default_settings(); config["markets"]["US"]["benchmark"] = "QQQ"
    result = evaluate_settings(config)
    assert result["status"] == "data_unavailable"
    assert result["reason_codes"] == ["benchmark_not_available"]
    assert "matched_symbols" not in result


def test_future_low_dates_are_not_a_confirmed_empty_list():
    config = default_settings()
    config["markets"]["US"]["swing"] = {"benchmark": "US_INDEX", "first": "2027-07-01", "second": "2027-11-01", "left": 2, "right": 2, "radius": 3}
    result = evaluate_settings(config)
    assert result["status"] == "data_unavailable"
    assert result["reason_codes"] == ["selected_dates_not_available"]


def test_research_source_cannot_be_enabled_in_deployment(settings, monkeypatch):
    from daily_stock_report.webapp import evaluation
    settings.DEBUG = False; settings.STOCK_REPORT_SOURCE = "finmind-local"
    settings.STOCK_REPORT_SAMPLE_DIR = "unused"
    def forbidden(*args, **kwargs):
        raise AssertionError("Unlicensed deployment must not load local research")
    monkeypatch.setattr(evaluation, "build_research_snapshot", forbidden)
    assert evaluate_settings(default_settings())["status"] == "data_unavailable"


def test_source_changes_and_upstream_failures_are_safe(settings, monkeypatch, payload_factory):
    from daily_stock_report.webapp import evaluation
    from daily_stock_report.market_data import DataSourceError
    settings.DEBUG = True; settings.STOCK_REPORT_SOURCE = "finmind-local"; settings.STOCK_REPORT_SAMPLE_DIR = "unused"
    monkeypatch.setattr(evaluation, "build_research_snapshot", lambda *args: SimpleNamespace(snapshot=payload_factory(), quality={"manifest_sha256": "old"}))
    monkeypatch.setattr(evaluation, "build_research_low_input", lambda *args: SimpleNamespace(quality={"manifest_sha256": "changed"}))
    assert evaluate_settings(default_settings())["status"] == "data_unavailable"
    def unavailable(*args):
        raise DataSourceError("transport_error", "private upstream details")
    monkeypatch.setattr(evaluation, "build_research_snapshot", unavailable)
    result = evaluate_settings(default_settings())
    assert "private upstream" not in str(result)
    assert result["status"] == "data_unavailable"
