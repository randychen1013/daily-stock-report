from datetime import date, timedelta
from fractions import Fraction

import pytest

from daily_stock_report.technical_indicators import compute_daily_indicators


def sample(count=320):
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(count)]
    prices = {day: Fraction(100 + i) for i, day in enumerate(days)}
    raw = {day.isoformat(): (100.0 + i, 101.0 + i, 99.0 + i, 100.0 + i, 1000.0) for i, day in enumerate(days)}
    return days, prices, raw


def test_trending_close_indicators_and_exact_predicates():
    days, prices, raw = sample()
    result = compute_daily_indicators(days, prices, raw, benchmark_prices={d: Fraction(100) for d in days})
    assert result["price_above_sma50"] is True
    assert result["sma50_above_sma150"] is True
    assert result["sma50_cross_sma150"] is False
    assert result["return_1"] == pytest.approx((419 / 418 - 1) * 100)
    assert result["return_5"] == pytest.approx((419 / 414 - 1) * 100)
    assert result["breakout_252"] is True
    assert result["rsi14"] == 100
    assert result["macd"] == pytest.approx(7)
    assert result["macd_signal"] == pytest.approx(7)
    assert result["macd_histogram"] == pytest.approx(0)
    assert result["atr14"] == 2
    assert result["atr14_pct"] == pytest.approx((2 / 419) * 100)
    assert result["volume_ratio20"] == 1
    assert result["rs_today_breakout"] is True


def test_flat_prices_are_not_strictly_above_and_rsi_is_neutral():
    days, _, raw = sample()
    prices = {day: Fraction(100) for day in days}
    raw = {day.isoformat(): (100., 100., 100., 100., 0.) for day in days}
    result = compute_daily_indicators(days, prices, raw, benchmark_prices=prices)
    assert result["price_above_sma50"] is False
    assert result["breakout_20"] is None  # known zero volume
    assert compute_daily_indicators(days, prices, {})["breakout_20"] is False
    assert result["sma50_slope"] == 0
    assert result["rsi14"] == 50
    assert result["rs_today_at_high"] is True
    assert result["rs_today_breakout"] is False
    assert result["volume_ratio20"] is None


def test_missing_raw_ohlcv_does_not_create_volume_or_atr_evidence():
    days, prices, _ = sample()
    result = compute_daily_indicators(days, prices, {})
    assert result["volume_ratio20"] is None
    assert result["avg_turnover20"] is None
    assert result["atr14"] is None
    assert result["atr14_pct"] is None
    assert result["market_cap"] is None
    assert result["unavailable_reasons"]["market_cap"] == "market_cap_source_unavailable"
    assert result["return_1"] is not None
    assert result["return_5"] is not None


def test_missing_volume_does_not_block_valid_ohlc_atr():
    days, prices, raw = sample()
    raw = {day: (*bar[:4], None) for day, bar in raw.items()}
    result = compute_daily_indicators(days, prices, raw)
    assert result["atr14"] == 2
    assert result["volume_ratio20"] is None
    assert result["avg_turnover20"] is None


def test_missing_latest_close_invalidates_current_indicators():
    days, prices, raw = sample()
    del prices[days[-1]]
    result = compute_daily_indicators(days, prices, raw)
    assert result["price_above_sma50"] is None
    assert result["return_1"] is None
    assert result["return_5"] is None
    assert result["breakout_20"] is None
    assert result["rsi14"] is None
    assert result["macd"] is None
    assert result["atr14"] is None
    assert result["atr14_pct"] is None


def test_strict_comparison_preserves_precision_before_display_rounding():
    days, _, _ = sample(50)
    prices = {day: Fraction(1) for day in days}
    prices[days[-1]] += Fraction(1, 10**12)
    assert compute_daily_indicators(days, prices, {})["price_above_sma50"] is True


def test_history_windows_and_valid_market_cap():
    days, prices, raw = sample(20)
    result = compute_daily_indicators(days, prices, raw, market_cap=12345)
    assert result["return_20"] is None
    assert result["price_above_sma50"] is None
    assert result["market_cap"] == 12345
    assert result["breakout_20"] is True
    assert result["volume_ratio20"] is None


def test_price_adjustment_factor_does_not_infer_volume_share_change():
    days, _, _ = sample(21)
    prices = {day: Fraction(100) for day in days}
    raw = {day.isoformat(): (200., 202., 198., 200., 100.) for day in days[:-1]}
    raw[days[-1].isoformat()] = (100., 101., 99., 100., 200.)
    result = compute_daily_indicators(days, prices, raw)
    assert result["volume_ratio20"] is None
    assert result["unavailable_reasons"]["volume_ratio20"] == "corporate_action_volume_units_unverified"
    assert result["avg_turnover20"] == 20000


def test_gap_in_required_window_yields_unknown_not_false():
    days, prices, raw = sample(320)
    del prices[days[-4]]
    result = compute_daily_indicators(days, prices, raw)
    assert result["breakout_20"] is None
    assert result["return_5"] is None
    assert result["volume_ratio20"] is None
    assert result["atr14"] is None


@pytest.mark.parametrize("bad", [True, -1, 0, "nan", float("inf"), None])
def test_invalid_market_cap_is_unknown(bad):
    days, prices, raw = sample(20)
    assert compute_daily_indicators(days, prices, raw, market_cap=bad)["market_cap"] is None


def test_rsi_wilder_seed_matches_hand_calculation():
    closes = ["44.34", "44.09", "44.15", "43.61", "44.33", "44.83", "45.10", "45.42", "45.84", "46.08", "45.89", "46.03", "45.61", "46.28", "46.28"]
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(len(closes))]
    result = compute_daily_indicators(days, dict(zip(days, map(Fraction, closes))), {})
    # Initial 14-session gains total 3.34; losses total 1.40.
    assert result["rsi14"] == pytest.approx(100 - 100 / (1 + 3.34 / 1.40))


def test_cross_is_a_transition_not_just_bullish_order():
    days, _, _ = sample(201)
    prices = {day: Fraction(10) for day in days}
    prices[days[-1]] = Fraction(100)
    result = compute_daily_indicators(days, prices, {})
    assert result["sma50_cross_sma150"] is True
    assert result["sma50_cross_sma200"] is True
    assert result["sma150_cross_sma200"] is True
    assert result["sma50_slope"] == pytest.approx(18)


def test_close_below_known_ma_can_set_alignment_false_with_long_ma_unknown():
    days, _, _ = sample(60)
    prices = {day: Fraction(100) for day in days}
    prices[days[-1]] = Fraction(1)
    result = compute_daily_indicators(days, prices, {})
    assert result["price_above_sma50"] is False
    assert result["price_above_sma200"] is None
    assert result["aligned"] is False


def test_macd_and_rsi_match_independent_closed_form_weight_oracle():
    """Check recurrence code against geometric-weight sums, not another loop EMA."""
    import random

    def weighted_last(numbers, period, alpha):
        seed = sum(numbers[:period]) / period
        remaining = len(numbers) - period
        return seed * (1 - alpha) ** remaining + alpha * sum(value * (1 - alpha) ** (len(numbers) - index - 1) for index, value in enumerate(numbers) if index >= period)

    generator = random.Random(8401)
    for count in (80, 180, 320):
        values = [100.0]
        for _ in range(count - 1):
            values.append(round(values[-1] + generator.uniform(-2, 2), 4))
        days = [date(2025, 1, 1) + timedelta(days=i) for i in range(count)]
        result = compute_daily_indicators(days, {day: Fraction(str(value)) for day, value in zip(days, values)}, {})
        macd_line = [weighted_last(values[:stop], 12, 2 / 13) - weighted_last(values[:stop], 26, 2 / 27) for stop in range(26, count + 1)]
        expected_signal = weighted_last(macd_line, 9, 2 / 10)
        assert result["macd"] == pytest.approx(macd_line[-1], abs=1e-8)
        assert result["macd_signal"] == pytest.approx(expected_signal, abs=1e-8)
        assert result["macd_histogram"] == pytest.approx(macd_line[-1] - expected_signal, abs=1e-8)
        changes = [right - left for left, right in zip(values, values[1:])]
        gains = weighted_last([max(change, 0) for change in changes], 14, 1 / 14)
        losses = weighted_last([max(-change, 0) for change in changes], 14, 1 / 14)
        assert result["rsi14"] == pytest.approx(100 - 100 / (1 + gains / losses), abs=1e-8)


def test_sma200_rising_1m_requires_strict_monotonic_increase_across_21_values():
    # Strictly ascending 220 sessions -> SMA200 strictly rises across all 20 daily transitions.
    days, prices, _ = sample(220)
    res_up = compute_daily_indicators(days, prices, {})
    assert res_up["sma200_rising_1m"] is True
    assert res_up["sma200_change_1m"] > 0

    # Only 219 sessions -> insufficient history for a full 1-month (20-step) SMA200 comparison.
    res_short = compute_daily_indicators(days[1:], prices, {})
    assert res_short["sma200_rising_1m"] is None
    assert res_short["sma200_change_1m"] is None
    assert res_short["unavailable_reasons"]["sma200_rising_1m"] == "missing_or_insufficient_history"

    # Overall 1-month SMA200 still up, but 1 single mid-month flat step -> NOT continuous -> False.
    # For SMA200[t] == SMA200[t-1], values[t] == values[t-200].
    # Make values[-205:-200] match values[-5:] at t=-5, while latest day jumps up!
    flat_prices = {d: Fraction(100) for d in days}
    for idx in range(205, 220):
        flat_prices[days[idx]] = Fraction(200)
    # At idx 210, entering values[210]=200 vs leaving values[10]=100 raises SMA200,
    # whereas make idx 210 equal to idx 10 (100) so SMA200 stalls on day 210 even though SMA200[-1] > SMA200[-21].
    flat_prices[days[210]] = Fraction(100)
    res_stalled = compute_daily_indicators(days, flat_prices, {})
    assert res_stalled["sma200_change_1m"] > 0
    assert res_stalled["sma200_rising_1m"] is False


def test_52_week_high_low_distance_filters_and_split_adjusted_ohlc():
    days, _, _ = sample(252)
    # Use constant split factor 0.5 on first 126 days (raw double adjusted) and 1.0 afterwards.
    prices = {d: Fraction(110) for d in days}
    raw = {}
    for idx, d in enumerate(days):
        if idx < 126:
            # raw 220 -> adj 110; except on idx 10 put raw intraday low = 200 -> adj low = 100!
            raw_lo = 200.0 if idx == 10 else 218.0
            raw_hi = 400.0 if idx == 120 else 222.0  # idx 120 -> adj high = 200!
            raw[d.isoformat()] = (220.0, raw_hi, raw_lo, 220.0, 1000.0)
        else:
            raw[d.isoformat()] = (110.0, 112.0, 108.0, 110.0, 1000.0)

    # Boundary 1: close == 125 (exact +25% over adj_low=100, and 37.5% below adj_high=200)
    prices[days[-1]] = Fraction(125)
    raw[days[-1].isoformat()] = (125.0, 125.0, 124.0, 125.0, 1000.0)
    r1 = compute_daily_indicators(days, prices, raw)
    assert r1["above_52w_low_25pct"] is True
    assert r1["pct_above_52w_low"] == pytest.approx(25.0)
    assert r1["within_52w_high_25pct"] is False
    assert r1["pct_below_52w_high"] == pytest.approx(37.5)

    # Boundary 2: close == 150 (exact 25% below adj_high=200, and +50% above adj_low=100)
    prices[days[-1]] = Fraction(150)
    raw[days[-1].isoformat()] = (150.0, 150.0, 149.0, 150.0, 1000.0)
    r2 = compute_daily_indicators(days, prices, raw)
    assert r2["above_52w_low_25pct"] is True
    assert r2["within_52w_high_25pct"] is True
    assert r2["pct_below_52w_high"] == pytest.approx(25.0)

    # Just outside boundaries: 124.99 (< +25% over 100) and 149.99 (> 25% below 200)
    prices[days[-1]] = Fraction("124.99")
    raw[days[-1].isoformat()] = (124.99, 124.99, 124.0, 124.99, 1000.0)
    assert compute_daily_indicators(days, prices, raw)["above_52w_low_25pct"] is False

    prices[days[-1]] = Fraction("149.99")
    raw[days[-1].isoformat()] = (149.99, 149.99, 149.0, 149.99, 1000.0)
    assert compute_daily_indicators(days, prices, raw)["within_52w_high_25pct"] is False

    # Missing OHLC on even one day in the 252-day window -> None (never synthesize from close)
    del raw[days[10].isoformat()]
    r_missing = compute_daily_indicators(days, prices, raw)
    assert r_missing["above_52w_low_25pct"] is None
    assert r_missing["within_52w_high_25pct"] is None
    assert r_missing["pct_above_52w_low"] is None
    assert r_missing["pct_below_52w_high"] is None

    # < 252 sessions -> None
    r_short = compute_daily_indicators(days[1:], prices, raw)
    assert r_short["above_52w_low_25pct"] is None
    assert r_short["within_52w_high_25pct"] is None
