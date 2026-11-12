"""Daily lows enter the swing engine through the same acquisition integrity gate."""

from fractions import Fraction

import pytest

from daily_stock_report.market_data.fetch import DataSourceError
from daily_stock_report.market_data.importer import build_research_low_input
from .test_market_import import acquisition, rewrite_raw


@pytest.fixture
def low_acquisition(acquisition):
    directory, manifest, dates = acquisition()
    for number, record in enumerate(manifest["records"]):
        if record["symbol"] is None:
            continue
        us = record["dataset"] == "USStockPrice"
        def insert(payload, us=us):
            for row in payload["data"]:
                row["Low" if us else "min"] = row["Close" if us else "close"] - 1
        rewrite_raw(directory, manifest, number, insert)
    return directory, manifest, dates


def test_lows_are_distinct_from_closes_and_use_original_retrieval_time(low_acquisition):
    directory, manifest, _ = low_acquisition
    imported = build_research_low_input(directory, "US")
    assert imported.market.market == "US"
    assert imported.market.prices("QQQ")[imported.lows["QQQ"][0].date] == 100
    assert imported.lows["QQQ"][0].low == Fraction(99)
    assert all(bar.available_at == imported.market.series[0].bars[0].available_at
               for bar in imported.lows[imported.market.series[0].symbol])
    assert imported.snapshot_id.startswith("finmind-research-")
    assert imported.quality["price_basis"] == "provider-close-unverified-v1"


@pytest.mark.parametrize("value", [-1, True, "NaN", 101, None])
def test_invalid_low_or_low_above_close_is_rejected(low_acquisition, value):
    directory, manifest, _ = low_acquisition
    rewrite_raw(directory, manifest, 8, lambda payload: payload["data"][-1].update(Low=value))
    with pytest.raises(DataSourceError):
        build_research_low_input(directory, "US")


def test_zero_low_is_missing_not_a_fabricated_pivot(low_acquisition):
    directory, manifest, dates = low_acquisition
    rewrite_raw(directory, manifest, 8, lambda payload: payload["data"][-1].update(Low=0))
    imported = build_research_low_input(directory, "US")
    assert imported.lows["QQQ"][-1].date.isoformat() == dates[-2]
    assert imported.market.as_of.isoformat() == dates[-1]


def test_unknown_market_is_rejected_before_loading(tmp_path):
    with pytest.raises(DataSourceError):
        build_research_low_input(tmp_path / "missing", "INVALID")
