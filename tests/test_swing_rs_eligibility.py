"""A new stock stays in partial-history RS while lacking an older swing pair."""

from fractions import Fraction

from daily_stock_report import parse_snapshot, report_to_dict, screen
from daily_stock_report.swings import LowBar, compare_swing_lows


def test_known_new_listing_does_not_block_mature_lows_or_leave_partial_rs_pool(payload_factory):
    snapshot = parse_snapshot(payload_factory(histories=(64, 253), markets=("US",)))
    market = snapshot.markets[0]
    dates = [session.date for session in market.sessions]
    lows = {}
    for instrument in market.universe:
        values = [100] * len(dates)
        values[50], values[100] = (10, 5) if instrument.symbol == "US_INDEX" else (10, 20)
        lows[instrument.symbol] = tuple(LowBar(day, Fraction(value), market.cutoff)
                                       for day, value in zip(dates, values) if day >= instrument.listed_on)
    rs = report_to_dict(screen(snapshot))["markets"][0]
    by_symbol = {row["symbol"]: row for row in rs["securities"]}
    assert by_symbol["US_S0"]["periods"] == [63]
    assert by_symbol["US_S0"]["rs"] is not None
    assert rs["counts"]["ranked"] == 2
    comparison = compare_swing_lows(market, lows, "US_INDEX", dates[50], dates[100], left=1, right=1, radius=0)
    assert comparison["status"] == "complete"
    assert comparison["matched_symbols"] == ["US_S1"]
    young = next(row for row in comparison["securities"] if row["symbol"] == "US_S0")
    assert young["state"] == "excluded"
    assert young["reason_codes"] == ["insufficient_listing_history"]
