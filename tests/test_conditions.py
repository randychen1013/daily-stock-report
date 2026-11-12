"""Public condition behavior against independent synthetic daily prices."""

import pytest

from daily_stock_report.conditions import evaluate_conditions
from daily_stock_report.rs import score_security
from daily_stock_report.snapshot import parse_snapshot


def filters(**changes):
    return {"rs_threshold": None, "rs_operator": ">=", "sma_enabled": False,
            "rs_line_mode": None, **changes}


def evaluate(payload, rating=99, symbol="TW_S0"):
    market = parse_snapshot(payload).markets[0]
    score = score_security(market, symbol)
    return {result.name: result for result in evaluate_conditions(market, symbol, score, rating)}


@pytest.mark.parametrize("threshold,operator,rating,expected", [
    (80, ">", 80, "fail"), (80, ">", 81, "pass"),
    (85, ">=", 85, "pass"), (85, ">=", 84, "fail"),
    (90, ">=", 90, "pass"), (90, ">=", 89, "fail"),
])
def test_rs_compares_integer_rating_with_selected_operator(
    payload_factory, threshold, operator, rating, expected
):
    payload = payload_factory(histories=(253,), markets=("TW",),
                              filters=filters(rs_threshold=threshold, rs_operator=operator))
    result = evaluate(payload, rating)["rs"]
    assert result.state == expected
    assert result.reason_codes == (("rs_below_threshold",) if expected == "fail" else ())


@pytest.mark.parametrize("history,reason", [(63, "insufficient_history"),
                                           (253, "insufficient_population")])
def test_unrated_stock_is_insufficient_instead_of_threshold_failure(payload_factory, history, reason):
    payload = payload_factory(histories=(history,), markets=("TW",), filters=filters(rs_threshold=1))
    result = evaluate(payload, rating=None)["rs"]
    assert result.state == "insufficient"
    assert result.reason_codes == (reason,)


def test_rs_source_failure_retains_source_reason(payload_factory):
    payload = payload_factory(histories=(253,), markets=("TW",), filters=filters(rs_threshold=1))
    del payload["markets"][0]["series"][0]["bars"][10]
    result = evaluate(payload, rating=None)["rs"]
    assert result.state == "insufficient"
    assert "missing_required_bar" in result.reason_codes
    assert "rs_below_threshold" not in result.reason_codes


def test_sma_strict_order_passes_for_increasing_prices(payload_factory):
    payload = payload_factory(histories=(253,), markets=("TW",), filters=filters(sma_enabled=True))
    for number, bar in enumerate(payload["markets"][0]["series"][0]["bars"], start=1):
        bar["close"] = str(number)
    assert evaluate(payload)["sma"].state == "pass"


def test_sma_equality_does_not_pass(payload_factory):
    payload = payload_factory(histories=(253,), markets=("TW",), filters=filters(sma_enabled=True))
    for bar in payload["markets"][0]["series"][0]["bars"]:
        bar["close"] = "100"
    result = evaluate(payload)["sma"]
    assert result.state == "fail"
    assert result.reason_codes == ("sma_order_failed",)


@pytest.mark.parametrize("history,expected", [(199, "insufficient"), (200, "pass")])
def test_sma_requires_200_market_sessions(payload_factory, history, expected):
    payload = payload_factory(histories=(history,), markets=("TW",), filters=filters(sma_enabled=True))
    for number, bar in enumerate(payload["markets"][0]["series"][0]["bars"], start=1):
        bar["close"] = str(number)
    result = evaluate(payload)["sma"]
    assert result.state == expected
    if expected == "insufficient":
        assert result.reason_codes == ("insufficient_history",)


def test_sma_missing_early_required_session_is_source_failure(payload_factory):
    payload = payload_factory(histories=(200,), markets=("TW",), filters=filters(sma_enabled=True))
    missing = payload["markets"][0]["series"][0]["bars"].pop(0)["date"]
    result = evaluate(payload)["sma"]
    assert result.state == "insufficient"
    assert "missing_required_bar" in result.reason_codes
    assert any(issue.symbol == "TW_S0" and missing in [d.isoformat() for d in issue.dates]
               for issue in result.coverage_issues)


@pytest.mark.parametrize("mode,current,expected,reason", [
    ("at_high", "100", "pass", None),
    ("breakout", "100", "fail", "rs_line_not_breakout"),
    ("at_high", "101", "pass", None),
    ("breakout", "101", "pass", None),
    ("at_high", "99", "fail", "rs_line_below_high"),
    ("breakout", "99", "fail", "rs_line_not_breakout"),
])
def test_rs_line_distinguishes_equal_higher_and_lower_highs(
    payload_factory, mode, current, expected, reason
):
    payload = payload_factory(histories=(252,), markets=("TW",), filters=filters(rs_line_mode=mode))
    bars = payload["markets"][0]["series"][0]["bars"]
    for bar in bars:
        bar["close"] = "100"
    bars[-1]["close"] = current
    result = evaluate(payload, rating=None)["rs_line"]
    assert result.state == expected
    assert result.reason_codes == ((reason,) if reason else ())


def test_rs_line_251_sessions_are_structurally_insufficient(payload_factory):
    payload = payload_factory(histories=(251,), markets=("TW",), filters=filters(rs_line_mode="at_high"))
    result = evaluate(payload)["rs_line"]
    assert result.state == "insufficient"
    assert result.reason_codes == ("insufficient_history",)
    assert result.coverage_issues == ()


@pytest.mark.parametrize("series_index,symbol", [(0, "TW_S0"), (1, "TW_INDEX")])
def test_rs_line_missing_stock_or_benchmark_date_is_not_normal_failure(
    payload_factory, series_index, symbol
):
    payload = payload_factory(histories=(252,), markets=("TW",), filters=filters(rs_line_mode="at_high"))
    bars = payload["markets"][0]["series"][series_index]["bars"]
    # The first of the 252 stock sessions is also within the benchmark's 252-day window.
    index = 0 if series_index == 0 else 1
    missing = bars.pop(index)["date"]
    result = evaluate(payload)["rs_line"]
    assert result.state == "insufficient"
    assert "missing_required_bar" in result.reason_codes
    assert any(issue.symbol == symbol and missing in [d.isoformat() for d in issue.dates]
               for issue in result.coverage_issues)


def test_disabled_conditions_do_not_require_longer_history(payload_factory):
    payload = payload_factory(histories=(252,), markets=("TW",))
    market = payload["markets"][0]
    # RS needs only the last 190 rows for this genuine H=252 stock.
    market["series"][0]["bars"] = market["series"][0]["bars"][-190:]
    market["series"][1]["bars"] = market["series"][1]["bars"][-1:]
    results = evaluate(payload)
    assert [result.state for result in results.values()] == ["disabled"] * 3
    assert all(result.coverage_issues == () for result in results.values())


def test_benchmark_assets_never_become_matches_through_disabled_conditions(payload_factory):
    payload = payload_factory(markets=("TW",))
    results = evaluate(payload, symbol="TW_INDEX", rating=None)
    assert [result.state for result in results.values()] == ["excluded"] * 3

