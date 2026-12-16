"""Exact daily OHLC values; synthetic generation is explicitly demo-only."""

from dataclasses import dataclass
from datetime import date, datetime
from fractions import Fraction

from .models import Snapshot


@dataclass(frozen=True)
class Candle:
    date: date
    open: Fraction
    high: Fraction
    low: Fraction
    close: Fraction
    available_at: datetime


def demo_candles(snapshot: Snapshot) -> dict:
    if not snapshot.is_demo:
        raise ValueError("Synthetic candles require an explicitly synthetic snapshot.")
    return {market.market: {series.symbol: tuple(
                Candle(bar.date, bar.close * Fraction(997 if index % 2 == 0 else 1003, 1000),
                       bar.close * Fraction(101, 100), bar.close * Fraction(99, 100), bar.close, bar.available_at)
                for index, bar in enumerate(series.bars)) for series in market.series}
            for market in snapshot.markets}


def is_zero_volume_source_bar(bar: object) -> bool:
    """Return True when a serialized candle explicitly carries provider-reported zero volume."""
    return (
        isinstance(bar, list)
        and len(bar) >= 9
        and bar[8] is True
        and isinstance(bar[5], (int, float))
        and not isinstance(bar[5], bool)
        and bar[5] == 0
    )
