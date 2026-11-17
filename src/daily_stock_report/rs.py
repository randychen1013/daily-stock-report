"""Exact partial-history scores and independent market percentile ranking."""

from collections.abc import Mapping
from collections.abc import Collection
from fractions import Fraction
from itertools import groupby

from .models import Market, RankResult, ScoreResult

HORIZONS = (63, 126, 189, 252)
BASE_WEIGHTS = (Fraction(2, 5), Fraction(1, 5), Fraction(1, 5), Fraction(1, 5))
SCALE = 10**12


def _quantized(value: Fraction) -> int:
    """Exact ROUND_HALF_UP to twelve decimal places, without Decimal context."""
    numerator = value.numerator * SCALE
    integer, remainder = divmod(abs(numerator), value.denominator)
    if remainder * 2 >= value.denominator:
        integer += 1
    return -integer if numerator < 0 else integer


def sorting_score(value: Fraction) -> str:
    integer = _quantized(value)
    sign = "-" if integer < 0 else ""
    magnitude = abs(integer)
    return f"{sign}{magnitude // SCALE}.{magnitude % SCALE:012d}"


DEFAULT_EXCLUDED_KINDS: tuple[str, ...] = ("etf", "index")
MIXED_EXCLUDED_KINDS: tuple[str, ...] = ("index",)


def score_security(
    market: Market,
    symbol: str,
    *,
    excluded_kinds: Collection[str] = DEFAULT_EXCLUDED_KINDS,
) -> ScoreResult:
    instrument = market.instrument(symbol)
    history = market.history(symbol)
    if instrument.kind in excluded_kinds:
        return ScoreResult(symbol, history, (), (), None, None, "excluded_asset", ("excluded_asset",))
    if market.history_is_lower_bound(symbol) and history < 253:
        # Missing old quotes or an unknown IPO must not become a young-stock
        # partial score. Full-return scoring needs at least 253 observed dates.
        reason = ('unverified_listing_history' if instrument.listed_on is None
                  else 'insufficient_observed_history')
        return ScoreResult(symbol, history, (), (), None, None,
                           'source_incomplete', (reason,))
    periods = tuple(k for k in HORIZONS if k < history)
    selected = BASE_WEIGHTS[:len(periods)]
    total = sum(selected, Fraction(0))
    weights = tuple(weight / total for weight in selected)
    prices = market.prices(symbol)
    if prices is None:
        return ScoreResult(symbol, history, periods, weights, None, None,
                           "source_incomplete", ("missing_series",))
    required = market.sessions[-(max(periods) + 1):] if periods else market.sessions[-1:]
    missing = tuple(session.date for session in required if session.date not in prices)
    if missing:
        return ScoreResult(symbol, history, periods, weights, None, None,
                           "source_incomplete", ("missing_required_bar",), missing)
    if not periods:
        return ScoreResult(symbol, history, (), (), None, None,
                           "insufficient_history", ("insufficient_history",))
    current = prices[market.as_of]
    raw = sum((weight * (current / prices[market.sessions[-k - 1].date] - 1)
               for k, weight in zip(periods, weights)), Fraction(0))
    return ScoreResult(symbol, history, periods, weights, raw, sorting_score(raw), "computed")


def rank_scores(scores: Mapping[str, Fraction]) -> Mapping[str, RankResult]:
    ordered = sorted((_quantized(raw), symbol, raw) for symbol, raw in scores.items())
    count = len(ordered)
    result = {}
    lower = 0
    for _, grouped in groupby(ordered, key=lambda item: item[0]):
        group = list(grouped)
        equal = len(group)
        rating = None if count < 2 else max(1, min(99, 50 * (2 * lower + equal - 1) // (count - 1)))
        for _, symbol, raw in group:
            result[symbol] = RankResult(sorting_score(raw), rating,
                                        "ranked" if rating is not None else "insufficient_population")
        lower += equal
    return {symbol: result[symbol] for symbol in sorted(result)}


def compare_two_date_rs(
    stock_close_1: Fraction | None,
    stock_close_2: Fraction | None,
    bench_close_1: Fraction | None,
    bench_close_2: Fraction | None,
    *,
    min_gain_pct: Fraction | None = None,
    require_stock_non_decline: bool = False,
) -> tuple[bool | None, float | None, float | None]:
    """Compare relative strength ratio (stock / benchmark) between two ordered sessions.

    Returns ``(matched, rs_change_pct, stock_change_pct)`` with ``None`` when any
    required positive close is missing; never fabricates values for zero-trade sessions.
    """
    if min_gain_pct is not None:
        if not isinstance(min_gain_pct, Fraction) or not (Fraction(-100) <= min_gain_pct <= Fraction(10000)):
            raise ValueError("min_gain_pct must be a bounded Fraction between -100 and 10000")
    closes = (stock_close_1, stock_close_2, bench_close_1, bench_close_2)
    if any(not isinstance(val, Fraction) or val <= 0 for val in closes):
        return (None, None, None)

    rs_ratio = (stock_close_2 * bench_close_1) / (stock_close_1 * bench_close_2)
    rs_gain_pct_frac = (rs_ratio - 1) * 100
    stock_gain_pct_frac = ((stock_close_2 / stock_close_1) - 1) * 100
    rs_pass = (rs_ratio > 1) if min_gain_pct is None else (rs_gain_pct_frac >= min_gain_pct)
    price_pass = (stock_close_2 >= stock_close_1) if require_stock_non_decline else True
    return (
        bool(rs_pass and price_pass),
        round(float(rs_gain_pct_frac), 2),
        round(float(stock_gain_pct_frac), 2),
    )
