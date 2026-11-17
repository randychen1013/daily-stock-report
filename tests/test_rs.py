"""Independent expected values for adaptive RS scoring and shared ranking."""

from copy import deepcopy
from datetime import date
from decimal import localcontext, ROUND_DOWN
from fractions import Fraction

import pytest

from daily_stock_report.rs import rank_scores, score_security
from daily_stock_report.snapshot import parse_snapshot


@pytest.mark.parametrize("history,periods,weights,raw", [
    (63, (), (), None),
    (64, (63,), (Fraction(1),), Fraction(3, 10)),
    (126, (63,), (Fraction(1),), Fraction(3, 10)),
    (127, (63, 126), (Fraction(2, 3), Fraction(1, 3)), Fraction(11, 30)),
    (189, (63, 126), (Fraction(2, 3), Fraction(1, 3)), Fraction(11, 30)),
    (190, (63, 126, 189), (Fraction(1, 2), Fraction(1, 4), Fraction(1, 4)), Fraction(9, 20)),
    (252, (63, 126, 189), (Fraction(1, 2), Fraction(1, 4), Fraction(1, 4)), Fraction(9, 20)),
    (253, (63, 126, 189, 252), (Fraction(2, 5), Fraction(1, 5), Fraction(1, 5), Fraction(1, 5)), Fraction(14, 25)),
])
def test_history_boundaries_use_exact_available_period_weights(payload_factory, history, periods, weights, raw):
    market = parse_snapshot(payload_factory(histories=(history,), markets=("TW",))).markets[0]
    result = score_security(market, "TW_S0")

    assert result.history_sessions == history
    assert result.periods == periods
    assert result.weights == weights
    assert result.raw == raw
    assert result.score_status == ("insufficient_history" if raw is None else "computed")
    if raw is None:
        assert result.sorting_score is None
        assert "insufficient_history" in result.reason_codes
    else:
        assert sum(result.weights) == 1


def test_four_history_tiers_enter_one_pool_with_expected_rankings(payload_factory):
    market = parse_snapshot(payload_factory(markets=("TW",))).markets[0]
    scored = [score_security(market, f"TW_S{i}") for i in range(4)]
    assert [score.raw for score in scored] == [Fraction(3, 10), Fraction(11, 30), Fraction(9, 20), Fraction(14, 25)]
    rankings = rank_scores({score.symbol: score.raw for score in scored})
    assert [rankings[f"TW_S{i}"].rs for i in range(4)] == [1, 33, 66, 99]
    assert [rankings[f"TW_S{i}"].sorting_score for i in range(4)] == [
        "0.300000000000", "0.366666666667", "0.450000000000", "0.560000000000",
    ]
    assert all(result.ranking_status == "ranked" for result in rankings.values())


def test_missing_internal_required_date_does_not_reduce_periods(payload_factory):
    payload = payload_factory(histories=(253,), markets=("TW",))
    bars = payload["markets"][0]["series"][0]["bars"]
    missing_date = date.fromisoformat(bars.pop(40)["date"])
    market = parse_snapshot(payload).markets[0]
    result = score_security(market, "TW_S0")
    assert result.history_sessions == 253
    assert result.score_status == "source_incomplete"
    assert result.raw is None
    assert result.sorting_score is None
    assert result.missing_dates == (missing_date,)
    assert "missing_required_bar" in result.reason_codes


def test_long_listed_stock_with_only_one_hundred_downloaded_prices_is_incomplete(payload_factory):
    payload = payload_factory(histories=(253,), markets=("TW",))
    series = payload["markets"][0]["series"][0]
    expected_missing = tuple(date.fromisoformat(bar["date"]) for bar in series["bars"][:-100])
    series["bars"] = series["bars"][-100:]
    market = parse_snapshot(payload).markets[0]
    result = score_security(market, "TW_S0")
    assert result.history_sessions == 253
    assert result.score_status == "source_incomplete"
    assert result.raw is None
    assert result.missing_dates == expected_missing


def test_absent_series_is_source_incomplete_not_insufficient_history(payload_factory):
    payload = payload_factory(histories=(64,), markets=("TW",))
    market_payload = payload["markets"][0]
    market_payload["series"] = [series for series in market_payload["series"] if series["symbol"] != "TW_S0"]
    result = score_security(parse_snapshot(payload).markets[0], "TW_S0")
    assert result.score_status == "source_incomplete"
    assert result.raw is None
    assert result.reason_codes == ("missing_series",)
    assert result.missing_dates == ()


def test_missing_current_price_is_not_an_old_close_fallback(payload_factory):
    payload = payload_factory(histories=(64,), markets=("TW",))
    payload["markets"][0]["series"][0]["bars"].pop()
    market = parse_snapshot(payload).markets[0]
    result = score_security(market, "TW_S0")
    assert result.score_status == "source_incomplete"
    assert result.raw is None
    assert result.missing_dates == (market.as_of,)


def test_index_is_explicitly_excluded_from_stock_rs(payload_factory):
    market = parse_snapshot(payload_factory(markets=("TW",))).markets[0]
    result = score_security(market, "TW_INDEX")
    assert result.score_status == "excluded_asset"
    assert result.reason_codes == ("excluded_asset",)
    assert result.raw is None
    assert result.periods == ()


def test_unknown_symbol_is_not_silently_added_to_universe(payload_factory):
    market = parse_snapshot(payload_factory(markets=("TW",))).markets[0]
    with pytest.raises(ValueError):
        score_security(market, "UNKNOWN")


def test_empty_ranking_returns_empty_mapping():
    assert rank_scores({}) == {}


def test_single_security_has_a_sorting_score_but_no_market_rating():
    ranking = rank_scores({"ONLY": Fraction(11, 30)})["ONLY"]
    assert ranking.sorting_score == "0.366666666667"
    assert ranking.rs is None
    assert ranking.ranking_status == "insufficient_population"


def test_average_rank_ties_follow_the_declared_percentile_mapping():
    raw = {"A": Fraction(-1, 10), "B": Fraction(0), "C": Fraction(1, 10), "D": Fraction(1, 10), "E": Fraction(3, 10)}
    rankings = rank_scores(raw)
    assert [rankings[symbol].rs for symbol in "ABCDE"] == [1, 25, 62, 62, 99]


def test_all_equal_sorting_scores_get_fifty_without_arbitrary_tiebreaking():
    raw = {"A": Fraction(1, 10), "B": Fraction(1, 10) + Fraction(4, 10**13), "C": Fraction(1, 10)}
    rankings = rank_scores(raw)
    assert {item.sorting_score for item in rankings.values()} == {"0.100000000000"}
    assert {item.rs for item in rankings.values()} == {50}


@pytest.mark.parametrize("raw,expected", [
    (Fraction(1, 10) + Fraction(5, 10**13), "0.100000000001"),
    (Fraction(-1, 10) - Fraction(5, 10**13), "-0.100000000001"),
    (Fraction(1, 10) + Fraction(49, 10**14), "0.100000000000"),
    (Fraction(-1, 10) - Fraction(49, 10**14), "-0.100000000000"),
    (Fraction(1, 2 * 10**12), "0.000000000001"),
    (Fraction(-1, 2 * 10**12), "-0.000000000001"),
])
def test_sorting_uses_exact_twelve_place_half_up_for_both_signs(raw, expected):
    assert rank_scores({"S": raw})["S"].sorting_score == expected


def test_rounding_is_independent_of_callers_decimal_context():
    with localcontext() as context:
        context.prec = 6
        context.rounding = ROUND_DOWN
        value = Fraction(1, 10) + Fraction(5, 10**13)
        assert rank_scores({"S": value})["S"].sorting_score == "0.100000000001"
        assert rank_scores({"S": Fraction(11, 30)})["S"].sorting_score == "0.366666666667"


def test_ranking_is_independent_of_input_dictionary_order():
    raw = {"A": Fraction(-1, 10), "B": Fraction(1, 10), "C": Fraction(3, 10)}
    assert rank_scores(raw) == rank_scores(dict(reversed(list(raw.items()))))


def test_equal_raw_across_short_and_complete_history_is_one_tie_group(payload_factory):
    payload = payload_factory(histories=(64, 253), markets=("TW",))
    old_stock = payload["markets"][0]["series"][1]
    calendar = payload["markets"][0]["sessions"]
    anchors = {calendar[-(lag + 1)]["date"] for lag in (63, 126, 189, 252)}
    for bar in old_stock["bars"]:
        if bar["date"] in anchors:
            bar["close"] = "510"
    market = parse_snapshot(payload).markets[0]
    scores = [score_security(market, symbol) for symbol in ("TW_S0", "TW_S1")]
    assert [score.raw for score in scores] == [Fraction(3, 10), Fraction(3, 10)]
    assert [score.periods for score in scores] == [(63,), (63, 126, 189, 252)]
    rankings = rank_scores({score.symbol: score.raw for score in scores})
    assert rankings["TW_S0"].rs == rankings["TW_S1"].rs == 50


def test_next_completed_window_changes_weights_but_not_old_result(payload_factory):
    after_payload = payload_factory(histories=(127,), markets=("TW",))
    after_data = after_payload["markets"][0]
    previous_day = after_data["sessions"][-2]["date"]
    earlier_anchor = after_data["sessions"][-65]["date"]
    for bar in after_data["series"][0]["bars"]:
        if bar["date"] == previous_day:
            bar["close"] = "663"
        elif bar["date"] == earlier_anchor:
            bar["close"] = "510"
    before_payload = deepcopy(after_payload)
    before_data = before_payload["markets"][0]
    before_data["sessions"].pop()
    before_data["as_of"] = previous_day
    before_payload["cutoff"] = previous_day + "T23:00:00+00:00"
    for series in before_data["series"]:
        series["bars"].pop()

    before_market = parse_snapshot(before_payload).markets[0]
    after_market = parse_snapshot(after_payload).markets[0]
    before = score_security(before_market, "TW_S0")
    after = score_security(after_market, "TW_S0")
    assert before_market.instrument("TW_S0").listed_on == after_market.instrument("TW_S0").listed_on
    assert before_market.as_of < after_market.as_of
    assert before.history_sessions == 126
    assert after.history_sessions == 127
    assert before.raw == Fraction(3, 10)
    assert before.weights == (Fraction(1),)
    assert after.raw == Fraction(11, 30)
    assert after.weights == (Fraction(2, 3), Fraction(1, 3))
    assert before.periods == (63,)


def test_filters_do_not_change_individual_scores_or_ranking_pool(payload_factory):
    baseline = parse_snapshot(payload_factory(markets=("TW",))).markets[0]
    filters = {"rs_threshold": 99, "rs_operator": ">", "sma_enabled": True, "rs_line_mode": "breakout"}
    filtered = parse_snapshot(payload_factory(markets=("TW",), filters=filters)).markets[0]
    original = [score_security(baseline, f"TW_S{i}") for i in range(4)]
    changed = [score_security(filtered, f"TW_S{i}") for i in range(4)]
    assert changed == original
    assert rank_scores({score.symbol: score.raw for score in changed}) == rank_scores({score.symbol: score.raw for score in original})


def test_changes_in_one_market_do_not_change_other_market_scores(payload_factory):
    payload = payload_factory()
    original = parse_snapshot(payload)
    for series in payload["markets"][1]["series"]:
        if series["symbol"] != "US_INDEX":
            series["bars"][-1]["close"] = "2000"
    changed = parse_snapshot(payload)
    assert [score_security(original.markets[0], f"TW_S{i}") for i in range(4)] == [
        score_security(changed.markets[0], f"TW_S{i}") for i in range(4)
    ]


def test_compare_two_date_rs_handles_gains_boundaries_non_decline_and_missing():
    from daily_stock_report.rs import compare_two_date_rs

    # Stock outperforms (+20% vs +10% benchmark) -> RS strictly raised (+9.09%)
    matched, rs_gain, stock_gain = compare_two_date_rs(
        Fraction(100), Fraction(120), Fraction(200), Fraction(220)
    )
    assert matched is True and rs_gain == pytest.approx(9.09, abs=0.01) and stock_gain == pytest.approx(20.0)

    # Identical return (+10% vs +10%) -> default strict check fails, min_gain=0 passes
    assert compare_two_date_rs(Fraction(100), Fraction(110), Fraction(200), Fraction(220))[0] is False
    assert compare_two_date_rs(Fraction(100), Fraction(110), Fraction(200), Fraction(220), min_gain_pct=Fraction(0))[0] is True

    # Minimum outperformance threshold (+5% vs +3% -> fails 5% gate, passes 2% gate)
    assert compare_two_date_rs(Fraction(100), Fraction("109.2"), Fraction(100), Fraction(106), min_gain_pct=Fraction(5))[0] is False
    assert compare_two_date_rs(Fraction(100), Fraction("109.2"), Fraction(100), Fraction(106), min_gain_pct=Fraction(2))[0] is True

    # Bear market outperformance: benchmark -15%, stock -10% -> RS up, but stock declined
    m_bear, rs_bear, stk_bear = compare_two_date_rs(
        Fraction(100), Fraction(90), Fraction(100), Fraction(85)
    )
    assert m_bear is True and rs_bear > 0 and stk_bear == pytest.approx(-10.0)
    assert compare_two_date_rs(
        Fraction(100), Fraction(90), Fraction(100), Fraction(85), require_stock_non_decline=True
    )[0] is False
    assert compare_two_date_rs(
        Fraction(100), Fraction(100), Fraction(100), Fraction(85), require_stock_non_decline=True
    )[0] is True

    # Missing or non-positive closes stay strictly unknown (None)
    assert compare_two_date_rs(None, Fraction(110), Fraction(100), Fraction(105)) == (None, None, None)
    assert compare_two_date_rs(Fraction(100), Fraction(0), Fraction(100), Fraction(105)) == (None, None, None)
    assert compare_two_date_rs(Fraction(100), Fraction(110), None, Fraction(105)) == (None, None, None)
