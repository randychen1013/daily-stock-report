"""Deterministic daily-close indicators with explicit unknown values.

Prices use the snapshot's adjusted-price convention. Volume ratios require a
stable price-adjustment factor across their window: a price factor alone cannot
establish the share-unit change of cash reductions or rights issues. Turnover is
a raw-close-times-volume estimate, not exact executed amount. Missing OHLC is
never synthesized.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from fractions import Fraction
import math

from .momentum import close_spans

INDICATOR_VERSION = "daily-technical-v7"


def _number(value):
    if value is None:
        return None
    result = float(value)
    return round(result, 10) if math.isfinite(result) else None


def _sma(values, period):
    return sum(values[-period:], Fraction(0)) / period if len(values) >= period and all(v is not None for v in values[-period:]) else None


def _ema(values, period):
    """SMA-seeded EMA; missing observations reset the seed."""
    result, seed, previous = [], [], None
    alpha = 2 / (period + 1)
    for value in values:
        if value is None:
            seed, previous = [], None
            result.append(None)
            continue
        value = float(value)
        if previous is None:
            seed.append(value)
            if len(seed) == period:
                previous = sum(seed) / period
        else:
            previous = alpha * value + (1 - alpha) * previous
        result.append(previous)
    return result


def _wilder(values, period):
    previous, seed = None, []
    for value in values:
        if value is None:
            previous, seed = None, []
        elif previous is None:
            seed.append(float(value))
            if len(seed) == period:
                previous = sum(seed) / period
        else:
            previous = (previous * (period - 1) + float(value)) / period
    return previous


def compute_daily_indicators(
    sessions: Sequence[date],
    prices: Mapping[date, Fraction],
    raw_ohlcv: Mapping[str, tuple[float, float, float, float, float | None]],
    *,
    benchmark_prices: Mapping[date, Fraction] | None = None,
    market_cap: object = None,
    listed_on: date | None = None,
) -> dict[str, object]:
    """Compute latest-session values; unavailable inputs yield None, never false.

    Breakouts use a window including today. MA slopes are the percentage change
    since the previous session; crosses require previous <= and current >.
    RSI/ATR use Wilder smoothing (14); MACD uses SMA-seeded EMA(12,26,9).
    """
    values = [prices.get(day) if prices.get(day) is not None and prices[day] > 0 else None for day in sessions]
    current = values[-1] if values else None
    out: dict[str, object] = {}
    reasons: dict[str, str] = {}
    averages, previous = {}, {}
    for period in (50, 150, 200):
        avg = averages[period] = _sma(values, period)
        prev = previous[period] = _sma(values[:-1], period)
        out[f"price_above_sma{period}"] = None if current is None or avg is None else current > avg
        out[f"distance_sma{period}"] = _number((current / avg - 1) * 100) if current is not None and avg else None
        out[f"sma{period}_slope"] = _number((avg / prev - 1) * 100) if avg is not None and prev else None
    for left, right in ((50, 150), (50, 200), (150, 200)):
        a, b, pa, pb = averages[left], averages[right], previous[left], previous[right]
        out[f"sma{left}_above_sma{right}"] = None if a is None or b is None else a > b
        out[f"sma{left}_cross_sma{right}"] = None if any(v is None for v in (a, b, pa, pb)) else pa <= pb and a > b
    sma200_win = values[-220:]
    if len(sma200_win) == 220 and all(v is not None for v in sma200_win):
        first_sma200 = sum(sma200_win[:200], Fraction(0)) / 200
        last_sma200 = sum(sma200_win[20:], Fraction(0)) / 200
        out["sma200_rising_1m"] = all(sma200_win[200 + step] > sma200_win[step] for step in range(20))
        out["sma200_change_1m"] = _number((last_sma200 / first_sma200 - 1) * 100) if first_sma200 > 0 else None
    else:
        out["sma200_rising_1m"] = None
        out["sma200_change_1m"] = None
    chain = [out["price_above_sma50"], out["sma50_above_sma150"], out["sma150_above_sma200"]]
    out["aligned"] = False if False in chain else True if all(v is True for v in chain) else None
    for period in (1, 5, 20, 60):
        window = values[-period - 1:]
        out[f"return_{period}"] = _number((current / window[0] - 1) * 100) if len(window) == period + 1 and all(v is not None and v > 0 for v in window) else None
    valid, high = close_spans(sessions, prices, raw_ohlcv, listed_on)
    out["close_valid_span"], out["close_high_span"] = valid, high
    for period in (20, 60, 252):
        out[f"breakout_{period}"] = high >= period if valid >= period else None
        prior_high = max(values[-period:-1]) if valid >= period else None
        out[f"close_prior_high_{period}"] = _number(prior_high)
        out[f"close_vs_prior_high_pct_{period}"] = _number((current / prior_high - 1) * 100) if prior_high else None

    gains, losses = [], []
    for index, value in enumerate(values):
        if index == 0 or value is None or values[index - 1] is None:
            gains.append(None)
            losses.append(None)
        else:
            change = value - values[index - 1]
            gains.append(max(change, 0))
            losses.append(max(-change, 0))
    gain, loss = _wilder(gains, 14), _wilder(losses, 14)
    out["rsi14"] = None if gain is None or loss is None else 50.0 if gain == loss == 0 else 100.0 if loss == 0 else _number(100 - 100 / (1 + gain / loss))
    fast, slow = _ema(values, 12), _ema(values, 26)
    macd_values = [None if a is None or b is None else a - b for a, b in zip(fast, slow)]
    signals = _ema(macd_values, 9)
    out["macd"] = _number(macd_values[-1]) if macd_values else None
    out["macd_signal"] = _number(signals[-1]) if signals else None
    out["macd_histogram"] = _number(macd_values[-1] - signals[-1]) if macd_values and macd_values[-1] is not None and signals[-1] is not None else None

    volumes, turnovers, true_ranges, adjustment_scales = [], [], [], []
    adj_highs: list[Fraction | None] = []
    adj_lows: list[Fraction | None] = []
    previous_close = None
    for day, adjusted in zip(sessions, values):
        raw = raw_ohlcv.get(day.isoformat())
        valid = raw is not None and len(raw) == 5 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in raw[:4])
        valid = valid and adjusted is not None and min(raw[:4]) > 0 and raw[2] <= min(raw[0], raw[3]) <= max(raw[0], raw[3]) <= raw[1]
        if not valid:
            volumes.append(None)
            turnovers.append(None)
            true_ranges.append(None)
            adjustment_scales.append(None)
            adj_highs.append(None)
            adj_lows.append(None)
            previous_close = None
            continue
        raw_c_frac = Fraction(str(raw[3]))
        adj_highs.append(adjusted * Fraction(str(raw[1])) / raw_c_frac)
        adj_lows.append(adjusted * Fraction(str(raw[2])) / raw_c_frac)
        scale = float(adjusted) / raw[3]
        adjustment_scales.append(scale)
        high, low = raw[1] * scale, raw[2] * scale
        volume_valid = isinstance(raw[4], (int, float)) and not isinstance(raw[4], bool) and math.isfinite(raw[4]) and raw[4] >= 0
        volumes.append(raw[4] if volume_valid else None)
        turnovers.append(raw[3] * raw[4] if volume_valid else None)
        true_ranges.append(None if previous_close is None else max(high - low, abs(high - previous_close), abs(low - previous_close)))
        previous_close = float(adjusted)
    highs_52w, lows_52w = adj_highs[-252:], adj_lows[-252:]
    if current is not None and len(highs_52w) == 252 and all(v is not None for v in highs_52w) and all(v is not None for v in lows_52w):
        high_52w = max(highs_52w)
        low_52w = min(lows_52w)
        out["above_52w_low_25pct"] = (current * 4 >= low_52w * 5) if low_52w > 0 else None
        out["pct_above_52w_low"] = _number((current / low_52w - 1) * 100) if low_52w > 0 else None
        out["within_52w_high_25pct"] = (current * 4 >= high_52w * 3) if high_52w > 0 else None
        out["pct_below_52w_high"] = _number((1 - current / high_52w) * 100) if high_52w > 0 else None
    else:
        out["above_52w_low_25pct"] = None
        out["pct_above_52w_low"] = None
        out["within_52w_high_25pct"] = None
        out["pct_below_52w_high"] = None
    baseline = volumes[-21:-1]
    scales = adjustment_scales[-21:]
    stable_volume_units = len(scales) == 21 and scales[-1] is not None and all(scale is not None and math.isclose(scale, scales[-1], rel_tol=1e-9, abs_tol=1e-12) for scale in scales)
    out["volume_ratio20"] = _number(volumes[-1] / (sum(baseline) / 20)) if stable_volume_units and len(baseline) == 20 and all(v is not None for v in baseline) and volumes[-1] is not None and sum(baseline) > 0 else None
    out["avg_turnover20"] = _number(sum(turnovers[-20:]) / 20) if len(turnovers) >= 20 and all(v is not None for v in turnovers[-20:]) else None
    out["turnover126"] = _number(sum(turnovers[-126:])) if len(turnovers) >= 126 and all(v is not None for v in turnovers[-126:]) else None
    out["atr14"] = _number(_wilder(true_ranges, 14))
    out["atr14_pct"] = (
        _number((out["atr14"] / float(current)) * 100)
        if out["atr14"] is not None and current is not None and current > 0
        else None
    )
    try:
        cap = float(market_cap) if not isinstance(market_cap, bool) else float("nan")
        out["market_cap"] = cap if math.isfinite(cap) and cap > 0 else None
    except (TypeError, ValueError):
        out["market_cap"] = None
    ratios = [None if prices.get(day) is None or not benchmark_prices or benchmark_prices.get(day) is None or benchmark_prices[day] <= 0 else prices[day] / benchmark_prices[day] for day in sessions[-252:]]
    if len(ratios) == 252 and all(v is not None for v in ratios):
        out["rs_today_at_high"] = ratios[-1] >= max(ratios[:-1])
        out["rs_today_breakout"] = ratios[-1] > max(ratios[:-1])
    else:
        out["rs_today_at_high"] = out["rs_today_breakout"] = None
    out["swing_match"] = None
    for key, value in out.items():
        if value is None:
            reasons[key] = "missing_or_insufficient_history"
    if out["market_cap"] is None:
        reasons["market_cap"] = "market_cap_source_unavailable"
    if len(scales) == 21 and all(scale is not None for scale in scales) and not stable_volume_units:
        reasons["volume_ratio20"] = "corporate_action_volume_units_unverified"
    reasons["swing_match"] = "swing_dates_not_configured"
    out["unavailable_reasons"] = reasons
    return out
