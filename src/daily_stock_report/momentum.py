"""Daily momentum evidence, aligned to market sessions with no gap filling."""
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
import math

VOLATILITY_DAYS = 252
SCALE = 100_000_000  # integer units of 1e-8 percentage points
RawBars = Mapping[str, tuple[float, float, float, float, float | None]]


def _eligible(day, price, raw, listed_on):
    return (price is not None and price > 0 and (listed_on is None or day >= listed_on)
            and not (raw is not None and len(raw) == 5 and raw[4] == 0))


def close_spans(sessions, prices, raw_ohlcv, listed_on=None) -> tuple[int, int]:
    """Return the length of complete history and the longest strict high ending today."""
    valid = high = 0
    for day in reversed(sessions[-1000:]):
        price = prices.get(day)
        if not _eligible(day, price, raw_ohlcv.get(day.isoformat()), listed_on):
            break
        if high == valid and (not valid or price < prices[sessions[-1]]):
            high += 1
        valid += 1
    return valid, high


def _has_ohlc(raw):
    return (raw is not None and len(raw) == 5
            and all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in raw[:4])
            and raw[2] <= min(raw[0], raw[3]) <= max(raw[0], raw[3]) <= raw[1])


def daily_price_windows(
    sessions: Sequence[date], prices: Mapping[date, Fraction], raw_ohlcv: RawBars,
    listed_on: date | None = None,
) -> tuple[list[int | None], list[list[str] | None]]:
    """Keep exact adjusted extrema and gap-aware daily percentages aligned with the calendar."""
    true_ranges, bounds = [], []
    previous = None
    for day in sessions[-(VOLATILITY_DAYS + 1):]:
        price = prices.get(day)
        raw = raw_ohlcv.get(day.isoformat())
        if not _eligible(day, price, raw, listed_on):
            price = None
        value = pair = None
        if price is not None and _has_ohlc(raw):
            factor = price / Fraction(str(raw[3]))
            high, low = factor * Fraction(str(raw[1])), factor * Fraction(str(raw[2]))
            pair = [str(high), str(low)]
            if previous is not None:
                tr = max(high, previous) - min(low, previous)
                value = round(tr * (100 * SCALE) / price)
        bounds.append(pair)
        true_ranges.append(value)
        previous = price
    return true_ranges[-VOLATILITY_DAYS:], bounds[-VOLATILITY_DAYS:]


@dataclass(frozen=True)
class RangeLimit:
    days: int
    offset: int
    max_pct: int

    def __post_init__(self):
        if (any(type(v) is not int for v in (self.days, self.offset, self.max_pct))
                or self.days < 2 or self.offset < 0 or self.days + self.offset > VOLATILITY_DAYS
                or not 1 <= self.max_pct <= 100):
            raise ValueError("Invalid range limit")

    def _window(self, values):
        stop = len(values) - self.offset
        return values[stop - self.days:stop] if stop >= self.days else []

    def _width(self, values):
        highest = lowest = None
        for pair in values:
            if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(v, str) for v in pair):
                return None
            try:
                high, low = map(Fraction, pair)
            except (ValueError, ZeroDivisionError):
                return None
            if not 0 < low <= high:
                return None
            highest = high if highest is None else max(highest, high)
            lowest = low if lowest is None else min(lowest, low)
        return (highest / lowest - 1) * 100

    def screen(self, sessions, rows, *, include_known_symbols=False):
        dates = self._window(sessions)
        known, matches = set(), {}
        if dates:
            for symbol, values in rows:
                if len(values) != min(len(sessions), VOLATILITY_DAYS):
                    continue
                width = self._width(self._window(values))
                if width is None:
                    continue
                known.add(symbol)
                if width <= self.max_pct:
                    matches[symbol] = {"width": round(float(width), 8)}
        return {
            "matches": matches, "known_count": len(known),
            **({"known_symbols": known} if include_known_symbols else {}),
            "recent_dates": [dates[0], dates[-1]] if dates else [],
        }


def daily_volatility(
    sessions: Sequence[date], prices: Mapping[date, Fraction], raw_ohlcv: RawBars,
    listed_on: date | None = None,
) -> tuple[list[int | None], list[int | None]]:
    """Return range % and log return % in fixed point for the last 252 market dates."""
    ranges, returns = [], []
    previous = None
    for day in sessions[-(VOLATILITY_DAYS + 1):]:
        price = prices.get(day)
        raw = raw_ohlcv.get(day.isoformat())
        if not _eligible(day, price, raw, listed_on):
            price = None
        # Intraday ratios are invariant under a common adjustment factor.
        value = None
        if price is not None and _has_ohlc(raw):
            value = round((raw[1] - raw[2]) / raw[3] * 100 * SCALE)
        ranges.append(value)
        returns.append(None if price is None or previous is None else round(math.log(price / previous) * 100 * SCALE))
        previous = price
    return ranges[-VOLATILITY_DAYS:], returns[-VOLATILITY_DAYS:]


@dataclass(frozen=True)
class Contraction:
    metric: str
    recent: int
    prior: int
    gap: int
    offset: int
    min_pct: int

    def __post_init__(self):
        if (self.metric not in ("range", "true_range", "log_std")
                or any(type(v) is not int for v in (self.recent, self.prior, self.gap, self.offset, self.min_pct))
                or min(self.recent, self.prior) < 2 or min(self.gap, self.offset) < 0
                or self.recent + self.prior + self.gap + self.offset > VOLATILITY_DAYS
                or not 1 <= self.min_pct <= 100):
            raise ValueError("Invalid contraction parameters")

    def windows(self, values):
        stop = len(values) - self.offset
        start = stop - self.recent
        end_prior = start - self.gap
        if end_prior < self.prior:
            return [], []
        return values[end_prior - self.prior:end_prior], values[start:stop]

    def _measure(self, values):
        n = len(values)
        total = sum(values)
        if self.metric != "log_std":
            return total, n
        # Sample variance as a rational. Compare squared ratios before taking roots.
        return n * sum(v * v for v in values) - total * total, n * (n - 1)

    def compare(self, values: Sequence[int | None]) -> tuple[bool, float, float, float] | None:
        prior, recent = self.windows(values)
        if not prior or any(type(v) is not int or (self.metric != "log_std" and v < 0) for v in prior + recent):
            return None
        a, b = self._measure(prior)
        c, d = self._measure(recent)
        if not a:
            return None
        power = 2 if self.metric == "log_std" else 1
        match = c * b * 100**power <= a * d * (100 - self.min_pct)**power
        before = (a / b)**(1 / power) / SCALE
        after = (c / d)**(1 / power) / SCALE
        return match, before, after, round((1 - after / before) * 100, 8)

    def screen(self, sessions: Sequence[str], rows: Iterable[tuple[str, Sequence[int | None]]], *, include_known_symbols=False) -> dict:
        prior, recent = self.windows(sessions)
        known = 0
        matches = {}
        known_symbols = set()
        for symbol, values in rows:
            if len(values) != min(len(sessions), VOLATILITY_DAYS):
                continue
            result = self.compare(values)
            if result is None:
                continue
            known += 1
            if include_known_symbols:
                known_symbols.add(symbol)
            passed, before, after, reduction = result
            if passed:
                matches[symbol] = {"prior": round(before, 8), "recent": round(after, 8), "reduction": reduction}
        return {
            "matches": matches, "known_count": known,
            **({"known_symbols": known_symbols} if include_known_symbols else {}),
            "prior_dates": [prior[0], prior[-1]] if prior else [],
            "recent_dates": [recent[0], recent[-1]] if recent else [],
        }
