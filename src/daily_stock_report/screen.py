"""Coverage-gated batch coordination; ranking always precedes filtering."""

from dataclasses import fields, is_dataclass, replace
from datetime import date, datetime
from fractions import Fraction

from .conditions import evaluate_conditions, required_coverage
from .models import (
    ConditionResult, Counts, CoverageIssue, MarketReport, Report, SecurityResult, Snapshot,
)
from .rs import rank_scores, score_security


def _merge_issues(issues):
    combined = {}
    for issue in issues:
        combined.setdefault((issue.symbol, issue.reason_code), set()).update(issue.dates)
    return tuple(CoverageIssue(symbol, reason, tuple(sorted(days)))
                 for (symbol, reason), days in sorted(combined.items()))


def _matches(conditions):
    states = {condition.state for condition in conditions}
    if "excluded" in states or "fail" in states:
        return False
    if "insufficient" in states:
        return None
    return True


def _screen_market(market):
    scores = {instrument.symbol: score_security(market, instrument.symbol)
              for instrument in market.universe}
    issues = []
    for score in scores.values():
        if score.score_status == "source_incomplete":
            issues.append(CoverageIssue(score.symbol, score.reason_codes[0], score.missing_dates))
    for instrument in market.universe:
        conditions = evaluate_conditions(market, instrument.symbol, scores[instrument.symbol], None)
        issues.extend(issue for condition in conditions for issue in condition.coverage_issues)
    if market.benchmark is not None:
        issues.extend(required_coverage(market, market.benchmark, (market.as_of,)))
    coverage = _merge_issues(issues)
    incomplete = bool(coverage)
    computed = {symbol: score.raw for symbol, score in scores.items() if score.raw is not None}
    rankings = {} if incomplete else rank_scores(computed)
    market_rank = ("blocked_incomplete" if incomplete else
                   "ranked" if len(computed) >= 2 else "insufficient_population")
    results = []
    for instrument in sorted(market.universe, key=lambda item: item.symbol):
        symbol = instrument.symbol
        score = scores[symbol]
        rating = rankings[symbol].rs if symbol in rankings else None
        conditions = evaluate_conditions(market, symbol, score, rating)
        if incomplete and score.score_status != "excluded_asset" and market.filters.rs_threshold is not None:
            conditions = tuple(replace(condition, state="insufficient", reason_codes=("market_incomplete",))
                               if condition.name == "rs" else condition for condition in conditions)
        match = None if incomplete else _matches(conditions)
        ranking_status = ("blocked_incomplete" if incomplete else
                          score.score_status if score.score_status != "computed" else market_rank)
        reasons = set(score.reason_codes)
        reasons.update(reason for condition in conditions for reason in condition.reason_codes)
        if incomplete:
            reasons.add("market_incomplete")
        elif ranking_status == "insufficient_population":
            reasons.add("insufficient_population")
        results.append(SecurityResult(
            symbol, instrument.kind, instrument.listed_on, score.history_sessions,
            score.score_status != "excluded_asset" and score.history_sessions < 253,
            score.periods, score.weights, score.raw, score.sorting_score, rating,
            score.score_status, ranking_status, tuple(sorted(reasons)), conditions, match,
            instrument.history_start, market.history_is_lower_bound(symbol),
        ))
    matched = None if incomplete else tuple(result.symbol for result in results if result.matches is True)
    counts = Counts(
        declared=len(results), ranking_eligible=sum(r.score_status != "excluded_asset" for r in results),
        excluded_asset=sum(r.score_status == "excluded_asset" for r in results), scoreable=len(computed),
        insufficient_history=sum(r.score_status == "insufficient_history" for r in results),
        source_incomplete=len({issue.symbol for issue in coverage}),
        ranked=sum(r.rs is not None for r in results), matched=None if matched is None else len(matched),
    )
    reasons = {issue.reason_code for issue in coverage}
    if incomplete:
        reasons.add("market_incomplete")
    elif market_rank == "insufficient_population":
        reasons.add("insufficient_population")
    return MarketReport(
        market.market, market.as_of, market.calendar_id, market.calendar_version,
        market.universe_id, market.universe_version, market.benchmark, market.filters,
        "incomplete" if incomplete else "complete", market_rank, counts,
        tuple(sorted(reasons)), coverage, matched, tuple(results),
    )


def screen(snapshot: Snapshot) -> Report:
    markets = tuple(_screen_market(market) for market in sorted(snapshot.markets, key=lambda m: m.market))
    return Report(
        snapshot.schema_version, snapshot.snapshot_id, snapshot.is_demo, snapshot.price_basis,
        snapshot.rule_version, snapshot.cutoff,
        "local_research" if snapshot.schema_version == "2" else "offline_validation",
        "declared_snapshot_universe",
        "incomplete" if any(market.status == "incomplete" for market in markets) else "complete", markets,
    )


def _json_value(value):
    if isinstance(value, Fraction):
        return {"numerator": value.numerator, "denominator": value.denominator}
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if is_dataclass(value):
        return {field.name: _json_value(getattr(value, field.name)) for field in fields(value)
                if not (isinstance(value, ConditionResult) and field.name == "coverage_issues")}
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    return value


def report_to_dict(report: Report) -> dict[str, object]:
    result = _json_value(report)
    if report.schema_version == "2":
        result["research_warnings"] = [
            "sample_universe_not_marketwide", "provider_price_adjustments_unverified",
            "calendars_not_independently_verified", "retrieval_time_not_historical_availability",
        ]
    elif report.schema_version == "1":
        for market in result["markets"]:
            for security in market["securities"]:
                del security["history_start"]
                del security["history_sessions_is_lower_bound"]
    return result
