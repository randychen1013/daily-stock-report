"""Synthetic OHLC is explicit; real data must not be converted to invented candles."""

from fractions import Fraction

import pytest

from daily_stock_report import parse_snapshot
from daily_stock_report.candles import demo_candles


def test_synthetic_ohlc_preserves_closes_and_daily_lows(payload_factory):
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
    payload = payload_factory()
    payload["is_demo"] = False
    with pytest.raises(ValueError):
        demo_candles(parse_snapshot(payload))
