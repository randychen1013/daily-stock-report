"""Chart data is authenticated, bounded and aligned to market sessions."""

import pytest
from django.contrib.auth import get_user_model

from daily_stock_report import parse_snapshot
from daily_stock_report.candles import demo_candles
from daily_stock_report.webapp.chart_source import ChartSource, chart_payload, load_chart_source


def test_shared_dates_do_not_compress_prelisting_history_or_missing_prices():
    source = load_chart_source()
    result = chart_payload(source, "US", "US_S0", "US_INDEX")
    assert len(result["sessions"]) == 253
    assert len(result["stock"]["candles"]) == 64
    assert len(result["benchmark"]["candles"]) == 253
    assert result["coverage"]["stock_missing_sessions"] == []
    assert len(result["coverage"]["stock_not_listed_sessions"]) == 189
    assert result["is_demo"] is True


def test_postlisting_gap_is_explicit_and_never_filled():
    source = load_chart_source()
    rows = source.candles["US"]["US_S3"]
    missing = rows[-10].date.isoformat()
    source.candles["US"]["US_S3"] = rows[:-10] + rows[-9:]
    result = chart_payload(source, "US", "US_S3", "US_INDEX")
    assert result["status"] == "partial"
    assert result["coverage"]["stock_missing_sessions"] == [missing]
    assert missing in result["sessions"]
    assert missing not in [row["date"] for row in result["stock"]["candles"]]


def test_payload_uses_at_most_latest_thousand_sessions(payload_factory):
    snapshot = parse_snapshot(payload_factory(histories=(1100,), markets=("US",)))
    source = ChartSource(snapshot, demo_candles(snapshot), "Synthetic", ["synthetic_data"])
    result = chart_payload(source, "US", "US_S0", "US_INDEX")
    assert len(result["sessions"]) == len(result["stock"]["candles"]) == 1000
    assert result["sessions"][-1] == snapshot.markets[0].as_of.isoformat()


@pytest.mark.django_db
def test_chart_pages_and_json_require_login_and_keep_selection_read_only(client):
    assert client.get("/charts/US/").status_code == 302
    assert client.get("/charts/US/data/").status_code == 302
    user = get_user_model().objects.create_user("chart-reader")
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    page = client.get("/charts/US/", {"symbol": "US_S3", "benchmark": "US_INDEX"})
    assert page.status_code == 200 and page.content.count(b'<canvas') == 2
    response = client.get("/charts/US/data/", {"symbol": "US_S3", "benchmark": "US_INDEX"})
    assert response.status_code == 200
    data = response.json()
    assert data["stock"]["symbol"] == "US_S3" and data["benchmark"]["symbol"] == "US_INDEX"
    assert all(isinstance(row["close"], str) for row in data["stock"]["candles"])
    assert "no-store" in response["Cache-Control"]
    from daily_stock_report.webapp.models import Strategy, SettingPreview
    assert Strategy.objects.count() == SettingPreview.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("query", [{"symbol": "outside"}, {"benchmark": "../../secret"}, {"source_id": "changed"}])
def test_invalid_selection_and_changed_source_do_not_return_chart_prices(client, query):
    user = get_user_model().objects.create_user("viewer")
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    response = client.get("/charts/US/data/", {"symbol": "US_S3", **query})
    assert response.status_code in (400, 409)
    assert "stock" not in response.json()


@pytest.mark.django_db
def test_unavailable_source_is_not_a_normal_empty_chart(client, settings):
    user = get_user_model().objects.create_user("viewer")
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    settings.STOCK_REPORT_SOURCE = "not-configured"
    response = client.get("/charts/US/data/")
    assert response.status_code == 503 and response.json()["error"] == "data_unavailable"


def test_demo_preview_and_chart_use_identical_low_observations(monkeypatch):
    from daily_stock_report.webapp import evaluation
    from daily_stock_report.strategy_config import default_settings
    captured = {}
    def record(snapshot, **kwargs):
        captured.update(kwargs["lows"])
        return {"status": "complete"}
    monkeypatch.setattr(evaluation, "preview", record)
    evaluation.evaluate_settings(default_settings())
    source = load_chart_source()
    for market, series in source.candles.items():
        for symbol, rows in series.items():
            assert [(row.date, row.low) for row in rows] == [(row.date, row.low) for row in captured[market][symbol]]
