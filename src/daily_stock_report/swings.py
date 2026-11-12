"""Strict, confirmed daily-low comparisons on an explicit market calendar.

No dates, prices, defaults, network calls, or future sessions are inferred. A
fuzzy window is complete only after every candidate and its confirmation
neighborhood can be evaluated.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from fractions import Fraction

from .models import Market


RULE_VERSION = "strict-swing-v2"
_INCOMPLETE = ("source_incomplete", "pending_confirmation", "insufficient_history")


@dataclass(frozen=True)
class LowBar:
    date: date
    low: Fraction
    available_at: datetime


class SwingConfigurationError(ValueError):
    """A safe configuration or input-structure error, without external paths."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class _Window:
    state: str
    reasons: tuple[str, ...]
    pivot: LowBar | None = None


def _fail(code, message):
    raise SwingConfigurationError(code, message)


def _validate(market, lows, benchmark, first, second, left, right, radius):
    if not isinstance(market, Market) or not market.sessions:
        _fail("invalid_market", "Provide a validated nonempty market.")
    for value, minimum, maximum in ((left, 1, 20), (right, 1, 20), (radius, 0, 20)):
        if type(value) is not int or not minimum <= value <= maximum:
            _fail("invalid_parameters", "Swing parameters must be integers within the supported bounds.")
    sessions = {session.date: session for session in market.sessions}
    if type(first) is not date or type(second) is not date or first >= second:
        _fail("invalid_dates", "Choose two ordered, distinct market-session dates.")
    if first not in sessions or second not in sessions:
        _fail("invalid_dates", "Both benchmark dates must belong to the market calendar.")
    instruments = {instrument.symbol: instrument for instrument in market.universe}
    if not isinstance(benchmark, str) or benchmark not in instruments:
        _fail("invalid_benchmark", "Choose a benchmark from this market universe.")
    if not isinstance(lows, Mapping):
        _fail("invalid_low_series", "Low-price series must be a symbol mapping.")
    prices = {}
    for symbol, rows in lows.items():
        if not isinstance(symbol, str) or symbol not in instruments:
            _fail("invalid_low_series", "A low-price series is outside this market universe.")
        if not isinstance(rows, tuple):
            _fail("invalid_low_series", "Each low-price series must be an immutable tuple.")
        previous = None
        parsed = {}
        for bar in rows:
            if not isinstance(bar, LowBar) or type(bar.date) is not date:
                _fail("invalid_low_bar", "Each low-price row needs a canonical market-session date.")
            if bar.date not in sessions or (previous is not None and bar.date <= previous):
                _fail("invalid_low_bar", "Low-price dates must be unique, increasing market sessions.")
            if not isinstance(bar.low, Fraction) or bar.low <= 0:
                _fail("invalid_low_bar", "Daily lows must be positive exact fractions.")
            if (not isinstance(bar.available_at, datetime) or bar.available_at.utcoffset() is None
                    or not sessions[bar.date].closed_at <= bar.available_at <= market.cutoff):
                _fail("cutoff_violation", "Daily lows must be available between session close and cutoff.")
            listed = instruments[symbol].listed_on
            if listed is not None and bar.date < listed:
                _fail("invalid_low_bar", "Daily lows cannot precede a known listing date.")
            parsed[bar.date] = bar
            previous = bar.date
        prices[symbol] = parsed
    return sessions, prices


def _window(market, prices, symbol, center, left, right, radius):
    start = center - radius - left
    stop = center + radius + right
    # Calendar boundaries are resolved before looking at any partial candidates.
    if start < 0:
        return _Window("insufficient_history", ("insufficient_history",))
    if stop >= len(market.sessions):
        return _Window("pending_confirmation", ("pending_confirmation",))
    listed = market.instrument(symbol).listed_on
    if listed is not None and market.sessions[start].date < listed:
        return _Window("insufficient_history", ("insufficient_history",))
    if symbol not in prices:
        return _Window("source_incomplete", ("missing_low_series",))
    series = prices[symbol]
    if any(session.date not in series for session in market.sessions[start:stop + 1]):
        return _Window("source_incomplete", ("missing_required_low",))
    candidates = []
    for index in range(center - radius, center + radius + 1):
        bar = series[market.sessions[index].date]
        neighbors = (series[market.sessions[neighbor].date].low
                     for neighbor in range(index - left, index + right + 1) if neighbor != index)
        if all(bar.low < low for low in neighbors):
            candidates.append((bar.low, abs(index - center), bar.date, bar))
    if not candidates:
        return _Window("no_swing_low", ("no_swing_low",))
    return _Window("pass", (), min(candidates, key=lambda item: item[:3])[3])


def _pivot(bar):
    if bar is None:
        return None
    return {"date": bar.date.isoformat(),
            "low": {"numerator": bar.low.numerator, "denominator": bar.low.denominator}}


def _incomplete_state(windows):
    return next((state for state in _INCOMPLETE if any(window.state == state for window in windows)), None)


def _reasons(windows):
    return sorted({reason for window in windows for reason in window.reasons})


def compare_swing_lows(market: Market, lows: Mapping[str, tuple[LowBar, ...]], benchmark: str,
                       first: date, second: date, *, left: int, right: int, radius: int) -> dict:
    """Find higher stock swing lows against two strictly lower benchmark lows.

    All supplied data is structurally validated, including excluded instruments.
    A complete benchmark failure makes stock windows unnecessary. Otherwise any
    missing required evidence or unconfirmed window blocks all market matches.
    Verified listings too recent for an in-calendar stock window are excluded.
    Missing calendar warmup still blocks evaluation; ``history_start`` is
    observation metadata and never substituted for an IPO.
    """
    _, prices = _validate(market, lows, benchmark, first, second, left, right, radius)
    positions = {session.date: index for index, session in enumerate(market.sessions)}
    benchmark_windows = tuple(_window(market, prices, benchmark, positions[day], left, right, 0)
                              for day in (first, second))
    benchmark_state = _incomplete_state(benchmark_windows)
    benchmark_reasons = _reasons(benchmark_windows)
    if benchmark_state is None:
        if any(window.state != "pass" for window in benchmark_windows):
            benchmark_state = "not_swing_low"
            benchmark_reasons = ["not_swing_low"]
        elif benchmark_windows[1].pivot.low >= benchmark_windows[0].pivot.low:
            benchmark_state = "benchmark_not_lower"
            benchmark_reasons = ["benchmark_not_lower"]
        else:
            benchmark_state = "pass"
    complete_benchmark_failure = benchmark_state in ("not_swing_low", "benchmark_not_lower")
    earliest_stock_session = positions[first] - radius - left
    securities = []
    for instrument in sorted(market.universe, key=lambda item: item.symbol):
        item = {"symbol": instrument.symbol, "state": "excluded", "reason_codes": [],
                "first_pivot": None, "second_pivot": None, "matches": False}
        if instrument.symbol == benchmark:
            item["reason_codes"] = ["selected_benchmark"]
        elif instrument.kind not in ("common_stock", "adr", "reit"):
            item["reason_codes"] = ["excluded_asset"]
        elif complete_benchmark_failure:
            item.update(state="fail", reason_codes=["benchmark_not_lower" if benchmark_state == "benchmark_not_lower"
                                                   else "benchmark_not_swing_low"])
        elif (instrument.listed_on is not None and earliest_stock_session >= 0
              and market.sessions[earliest_stock_session].date < instrument.listed_on):
            item["reason_codes"] = ["insufficient_listing_history"]
        else:
            windows = tuple(_window(market, prices, instrument.symbol, positions[day], left, right, radius)
                            for day in (first, second))
            item["first_pivot"], item["second_pivot"] = (_pivot(window.pivot) for window in windows)
            incomplete = _incomplete_state(windows)
            if incomplete is not None:
                item.update(state=incomplete, reason_codes=_reasons(windows), matches=None)
            elif any(window.state != "pass" for window in windows):
                item.update(state="fail", reason_codes=["no_swing_low"])
            elif windows[0].pivot.date >= windows[1].pivot.date:
                item.update(state="fail", reason_codes=["overlapping_pivots"])
            elif windows[1].pivot.low <= windows[0].pivot.low:
                item.update(state="fail", reason_codes=["stock_not_higher"])
            else:
                item.update(state="pass", matches=True)
        securities.append(item)
    incomplete = benchmark_state in _INCOMPLETE or any(item["state"] in _INCOMPLETE for item in securities)
    if incomplete:
        for item in securities:
            item["matches"] = None
    return {
        "rule_version": RULE_VERSION, "market": market.market, "as_of": market.as_of.isoformat(),
        "benchmark": benchmark, "first": first.isoformat(), "second": second.isoformat(),
        "parameters": {"left": left, "right": right, "radius": radius},
        "benchmark_state": benchmark_state, "benchmark_reason_codes": benchmark_reasons,
        "benchmark_pivots": {"first": _pivot(benchmark_windows[0].pivot),
                             "second": _pivot(benchmark_windows[1].pivot)},
        "status": "incomplete" if incomplete else "complete",
        "matched_symbols": None if incomplete else [item["symbol"] for item in securities if item["matches"]],
        "securities": securities,
    }
