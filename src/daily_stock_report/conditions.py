"""Independent condition checks; disabled checks add no coverage requirements."""

from fractions import Fraction

from .models import ConditionResult, CoverageIssue, Market, ScoreResult


def required_coverage(market: Market, symbol: str, dates) -> tuple[CoverageIssue, ...]:
    prices = market.prices(symbol)
    if prices is None:
        return (CoverageIssue(symbol, "missing_series"),)
    missing = tuple(day for day in dates if day not in prices)
    return (CoverageIssue(symbol, "missing_required_bar", missing),) if missing else ()


def _insufficient(name, issues=()):
    reasons = tuple(sorted({issue.reason_code for issue in issues})) if issues else ("insufficient_history",)
    return ConditionResult(name, "insufficient", reasons, issues)


def evaluate_conditions(market: Market, symbol: str, score: ScoreResult,
                        rating: int | None) -> tuple[ConditionResult, ...]:
    if market.instrument(symbol).kind in ("etf", "index"):
        return tuple(ConditionResult(name, "excluded", ("excluded_asset",))
                     for name in ("rs", "sma", "rs_line"))
    filters = market.filters
    if filters.rs_threshold is None:
        rs = ConditionResult("rs", "disabled")
    elif rating is None:
        reasons = score.reason_codes or ("insufficient_population",)
        rs = ConditionResult("rs", "insufficient", reasons)
    else:
        passed = rating > filters.rs_threshold if filters.rs_operator == ">" else rating >= filters.rs_threshold
        rs = ConditionResult("rs", "pass" if passed else "fail", () if passed else ("rs_below_threshold",))

    if not filters.sma_enabled:
        sma = ConditionResult("sma", "disabled")
    elif market.history(symbol) < 200:
        sma = _insufficient("sma")
    else:
        dates = tuple(session.date for session in market.sessions[-200:])
        issues = required_coverage(market, symbol, dates)
        if issues:
            sma = _insufficient("sma", issues)
        else:
            prices = market.prices(symbol)
            values = [prices[day] for day in dates]
            ma50 = sum(values[-50:], Fraction(0)) / 50
            ma150 = sum(values[-150:], Fraction(0)) / 150
            ma200 = sum(values, Fraction(0)) / 200
            passed = values[-1] > ma50 > ma150 > ma200
            sma = ConditionResult("sma", "pass" if passed else "fail", () if passed else ("sma_order_failed",))

    if filters.rs_line_mode is None:
        line = ConditionResult("rs_line", "disabled")
    elif market.history(symbol) < 252 or market.history(market.benchmark) < 252:
        line = _insufficient("rs_line")
    else:
        dates = tuple(session.date for session in market.sessions[-252:])
        issues = (required_coverage(market, symbol, dates)
                  + required_coverage(market, market.benchmark, dates))
        if issues:
            line = _insufficient("rs_line", issues)
        else:
            stock = market.prices(symbol)
            benchmark = market.prices(market.benchmark)
            ratios = [stock[day] / benchmark[day] for day in dates]
            old_high = max(ratios[:-1])
            if filters.rs_line_mode == "at_high":
                passed = ratios[-1] >= old_high
                reason = "rs_line_below_high"
            else:
                passed = ratios[-1] > old_high
                reason = "rs_line_not_breakout"
            line = ConditionResult("rs_line", "pass" if passed else "fail", () if passed else (reason,))
    return rs, sma, line
