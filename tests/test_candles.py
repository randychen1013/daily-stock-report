"""OHLC is explicit; missing quotes must not become invented candles."""

from fractions import Fraction

import pytest

from daily_stock_report import parse_snapshot
from daily_stock_report.candles import demo_candles
from daily_stock_report.market_data import DataSourceError
from daily_stock_report.market_data.importer import build_research_candle_input
from .test_market_import import acquisition, rewrite_raw


@pytest.fixture
def ohlc_acquisition(acquisition):
    directory, manifest, dates = acquisition()
    for index, record in enumerate(manifest["records"]):
        if record["symbol"] is None:
            continue
        us = record["dataset"] == "USStockPrice"
        def add_fields(payload, us=us):
            for row in payload["data"]:
                close = row["Close" if us else "close"]
                row.update({"Open" if us else "open": close, "High" if us else "max": close + 1,
                            "Low" if us else "min": close - 1})
        rewrite_raw(directory, manifest, index, add_fields)
    return directory, manifest, dates


def test_synthetic_ohlc_preserves_closes_and_daily_lows_used_by_screening(payload_factory):
    snapshot = parse_snapshot(payload_factory())
    candles = demo_candles(snapshot)
    for market in snapshot.markets:
        for series in market.series:
            rows = candles[market.market][series.symbol]
            assert len(rows) == len(series.bars)
            for row, original in zip(rows, series.bars):
                assert row.close == original.close and row.date == original.date
                assert row.low == original.close * Fraction(99, 100)
                assert row.low <= min(row.open, row.close) <= max(row.open, row.close) <= row.high
                assert row.available_at == original.available_at


def test_real_data_cannot_be_silently_converted_to_synthetic_candles(payload_factory):
    payload = payload_factory(); payload["is_demo"] = False
    with pytest.raises(ValueError):
        demo_candles(parse_snapshot(payload))


def test_verified_source_keeps_original_ohlc_and_retrieval_time(ohlc_acquisition):
    directory, manifest, dates = ohlc_acquisition
    result = build_research_candle_input(directory, "US")
    first = result.candles["QQQ"][0]
    assert first.open == first.close == 100 and first.low == 99 and first.high == 101
    assert first.date.isoformat() == dates[0]
    assert first.available_at.isoformat() == manifest["records"][8]["retrieved_at"]
    assert result.market.market == "US"


@pytest.mark.parametrize("field,value", [("Low", 102), ("High", 99), ("Open", 102),
    ("Low", -1), ("High", True), ("Open", "NaN"), ("Low", None)])
def test_invalid_ohlc_is_rejected_instead_of_repaired(ohlc_acquisition, field, value):
    directory, manifest, _ = ohlc_acquisition
    rewrite_raw(directory, manifest, 8, lambda payload: payload["data"][-1].update({field: value}))
    with pytest.raises(DataSourceError):
        build_research_candle_input(directory, "US")


def test_zero_ohlc_keeps_a_gap_on_the_original_calendar(ohlc_acquisition):
    directory, manifest, dates = ohlc_acquisition
    rewrite_raw(directory, manifest, 8, lambda payload: payload["data"][-1].update(Open=0))
    result = build_research_candle_input(directory, "US")
    assert result.candles["QQQ"][-1].date.isoformat() == dates[-2]
    assert result.market.as_of.isoformat() == dates[-1]
    assert dates[-1] in next(item for item in result.quality["ohlc"] if item["symbol"] == "QQQ")["missing_dates"]
