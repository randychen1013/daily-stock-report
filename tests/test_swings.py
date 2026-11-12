"""Strict low pivots use full fuzzy windows and never hide incomplete evidence."""

from dataclasses import replace
from datetime import date, datetime, timedelta
from fractions import Fraction
import json

import pytest

from daily_stock_report import parse_snapshot
from daily_stock_report.models import Instrument
from daily_stock_report.swings import LowBar, SwingConfigurationError, compare_swing_lows


@pytest.fixture
def scenario(payload_factory):
    def make(*, first=70, second=180, stock_first=70, stock_second=180,
             benchmark_lows=(70, 60), stock_lows=(80, 90), market_name="TW"):
        market = parse_snapshot(payload_factory(histories=(253, 253), markets=(market_name,))).markets[0]
        symbols = (f"{market_name}_S0", f"{market_name}_S1", f"{market_name}_INDEX")
        lows = {symbol: tuple(LowBar(session.date, Fraction(100), session.closed_at + timedelta(minutes=1))
                              for session in market.sessions) for symbol in symbols}
        def set_low(symbol, index, value):
            rows = list(lows[symbol])
            rows[index] = replace(rows[index], low=Fraction(value))
            lows[symbol] = tuple(rows)
        set_low(symbols[2], first, benchmark_lows[0])
        set_low(symbols[2], second, benchmark_lows[1])
        set_low(symbols[0], stock_first, stock_lows[0])
        set_low(symbols[0], stock_second, stock_lows[1])
        set_low(symbols[1], first, 90)
        set_low(symbols[1], second, 80)
        return market, lows, market.sessions[first].date, market.sessions[second].date, symbols, set_low
    return make


def run(case, **parameters):
    market, lows, first, second, symbols, _ = case
    return compare_swing_lows(market, lows, symbols[2], first, second,
                              left=parameters.get("left", 2), right=parameters.get("right", 2),
                              radius=parameters.get("radius", 3))


def row(result, symbol):
    return next(item for item in result["securities"] if item["symbol"] == symbol)


def test_hand_computed_higher_stock_lows_against_lower_benchmark_lows(scenario):
    case = scenario()
    result = run(case)
    assert result["rule_version"] == "strict-swing-v2"
    assert result["benchmark_state"] == "pass"
    assert result["status"] == "complete"
    assert result["matched_symbols"] == ["TW_S0"]
    assert row(result, "TW_S0")["state"] == "pass"
    assert row(result, "TW_S0")["matches"] is True
    assert row(result, "TW_S1")["matches"] is False
    assert row(result, "TW_INDEX")["state"] == "excluded"
    assert row(result, "TW_S0")["first_pivot"] == {
        "date": case[2].isoformat(), "low": {"numerator": 80, "denominator": 1},
    }
    assert result == run(case)
    json.dumps(result, allow_nan=False)


def test_fuzzy_window_finds_stock_pivots_on_different_sessions(scenario):
    case = scenario(stock_first=68, stock_second=183)
    result = run(case)
    assert result["matched_symbols"] == ["TW_S0"]
    assert row(result, "TW_S0")["first_pivot"]["date"] == case[0].sessions[68].date.isoformat()
    assert row(result, "TW_S0")["second_pivot"]["date"] == case[0].sessions[183].date.isoformat()


def test_radius_zero_requires_stock_pivot_on_exact_benchmark_session(scenario):
    case = scenario(stock_first=69, stock_second=182)
    result = run(case, radius=0)
    assert result["status"] == "complete"
    assert result["matched_symbols"] == []
    assert "no_swing_low" in row(result, "TW_S0")["reason_codes"]


@pytest.mark.parametrize("offset", [-2, -1, 1, 2])
def test_equal_neighbor_disqualifies_strict_benchmark_pivot(scenario, offset):
    case = scenario()
    case[5]("TW_INDEX", 70 + offset, 70)
    result = run(case)
    assert result["benchmark_state"] == "not_swing_low"
    assert result["status"] == "complete"
    assert result["matched_symbols"] == []


def test_equal_stock_low_neighbor_is_not_a_strict_pivot(scenario):
    case = scenario()
    case[5]("TW_S0", 71, 80)
    result = run(case, radius=0)
    assert result["status"] == "complete"
    assert row(result, "TW_S0")["state"] == "fail"
    assert "no_swing_low" in row(result, "TW_S0")["reason_codes"]


@pytest.mark.parametrize("second_low", [70, 80])
def test_benchmark_must_make_strictly_lower_low(scenario, second_low):
    case = scenario(benchmark_lows=(70, second_low))
    del case[1]["TW_S0"]  # Unused stock prices are not required after a complete benchmark failure.
    result = run(case)
    assert result["benchmark_state"] == "benchmark_not_lower"
    assert result["status"] == "complete"
    assert result["matched_symbols"] == []
    assert row(result, "TW_S0")["matches"] is False
    assert "benchmark_not_lower" in row(result, "TW_S0")["reason_codes"]


def test_stock_must_make_strictly_higher_low(scenario):
    case = scenario(stock_lows=(80, 80))
    result = run(case)
    assert row(result, "TW_S0")["matches"] is False
    assert result["matched_symbols"] == []


def test_selects_lowest_pivot_before_closest_date(scenario):
    case = scenario(stock_first=70)
    case[5]("TW_S0", 67, 70)
    result = run(case, left=1, right=1)
    assert row(result, "TW_S0")["first_pivot"]["date"] == case[0].sessions[67].date.isoformat()


def test_equal_low_pivots_choose_closest_then_earlier_date(scenario):
    case = scenario(stock_first=68, stock_second=178)
    case[5]("TW_S0", 72, 80)
    case[5]("TW_S0", 183, 90)
    result = run(case, left=1, right=1)
    assert row(result, "TW_S0")["first_pivot"]["date"] == case[0].sessions[68].date.isoformat()
    assert row(result, "TW_S0")["second_pivot"]["date"] == case[0].sessions[178].date.isoformat()


def test_complete_window_with_no_pivot_is_a_normal_false_result(scenario):
    case = scenario()
    case[1]["TW_S0"] = tuple(replace(bar, low=Fraction(100)) for bar in case[1]["TW_S0"])
    result = run(case)
    assert result["status"] == "complete"
    assert result["matched_symbols"] == []
    assert row(result, "TW_S0")["state"] == "fail"
    assert "no_swing_low" in row(result, "TW_S0")["reason_codes"]


def test_missing_day_elsewhere_in_fuzzy_window_blocks_even_with_a_valid_candidate(scenario):
    case = scenario()
    case[1]["TW_S0"] = tuple(bar for i, bar in enumerate(case[1]["TW_S0"]) if i != 65)
    result = run(case)
    assert result["status"] == "incomplete"
    assert result["matched_symbols"] is None
    assert row(result, "TW_S0")["state"] == "source_incomplete"
    assert all(item["matches"] is None for item in result["securities"])


def test_missing_stock_series_is_coverage_failure(scenario):
    case = scenario()
    del case[1]["TW_S0"]
    result = run(case)
    assert result["status"] == "incomplete"
    assert row(result, "TW_S0")["state"] == "source_incomplete"


def test_missing_benchmark_series_is_coverage_failure(scenario):
    case = scenario()
    del case[1]["TW_INDEX"]
    result = run(case)
    assert result["benchmark_state"] == "source_incomplete"
    assert result["status"] == "incomplete"
    assert result["matched_symbols"] is None


def test_missing_benchmark_confirmation_day_is_not_a_failed_pivot(scenario):
    case = scenario()
    case[1]["TW_INDEX"] = tuple(bar for i, bar in enumerate(case[1]["TW_INDEX"]) if i != 182)
    result = run(case)
    assert result["benchmark_state"] == "source_incomplete"
    assert result["status"] == "incomplete"
    assert result["matched_symbols"] is None


def test_pending_full_stock_window_does_not_accept_early_candidate(scenario):
    case = scenario(second=250, stock_second=248)
    result = run(case)
    assert result["benchmark_state"] == "pass"
    assert row(result, "TW_S0")["state"] == "pending_confirmation"
    assert result["status"] == "incomplete"
    assert result["matched_symbols"] is None


def test_benchmark_right_context_is_pending_without_future_calendar(scenario):
    case = scenario(second=252, stock_second=250)
    result = run(case)
    assert result["benchmark_state"] == "pending_confirmation"
    assert result["status"] == "incomplete"


def test_whole_stock_window_needs_left_warmup(scenario):
    case = scenario(first=2, stock_first=2)
    result = run(case)
    assert result["benchmark_state"] == "pass"
    assert row(result, "TW_S0")["state"] == "insufficient_history"
    assert result["status"] == "incomplete"


def test_known_recent_listing_is_excluded_without_blocking_mature_stock_matches(scenario):
    case = scenario()
    market, lows, first, second, symbols, setter = case
    setter("TW_S1", 70, 80)
    setter("TW_S1", 180, 90)
    listing = market.sessions[69].date
    market = replace(market, universe=tuple(replace(instrument, listed_on=listing)
                                           if instrument.symbol == "TW_S0" else instrument
                                           for instrument in market.universe))
    lows["TW_S0"] = tuple(bar for bar in lows["TW_S0"] if bar.date >= listing)
    result = run((market, lows, first, second, symbols, setter))
    assert result["status"] == "complete"
    assert row(result, "TW_S0")["state"] == "excluded"
    assert row(result, "TW_S0")["reason_codes"] == ["insufficient_listing_history"]
    assert row(result, "TW_S0")["matches"] is False
    assert result["matched_symbols"] == ["TW_S1"]


def test_listing_after_first_center_inside_fuzzy_window_is_still_ineligible(scenario):
    case = scenario(stock_first=73)
    market, lows, first, second, symbols, setter = case
    setter("TW_S1", 70, 80)
    setter("TW_S1", 180, 90)
    listing = market.sessions[72].date
    market = replace(market, universe=tuple(replace(instrument, listed_on=listing)
                                           if instrument.symbol == "TW_S0" else instrument
                                           for instrument in market.universe))
    lows["TW_S0"] = tuple(bar for bar in lows["TW_S0"] if bar.date >= listing)
    result = run((market, lows, first, second, symbols, setter), left=1, right=1)
    assert row(result, "TW_S0")["state"] == "excluded"
    assert row(result, "TW_S0")["reason_codes"] == ["insufficient_listing_history"]
    assert result["status"] == "complete"
    assert result["matched_symbols"] == ["TW_S1"]


def test_known_precalendar_listing_does_not_resolve_missing_calendar_warmup(scenario):
    case = scenario(first=2, stock_first=2)
    market, lows, first, second, symbols, setter = case
    listing = market.sessions[0].date - timedelta(days=30)
    market = replace(market, universe=tuple(replace(instrument, listed_on=listing)
                                           if instrument.symbol == "TW_S0" else instrument
                                           for instrument in market.universe))
    result = run((market, lows, first, second, symbols, setter))
    assert row(result, "TW_S0")["state"] == "insufficient_history"
    assert result["status"] == "incomplete"
    assert result["matched_symbols"] is None


def test_definite_listing_disqualification_does_not_wait_for_future_stock_window(scenario):
    case = scenario(second=250, stock_second=248)
    market, lows, first, second, symbols, setter = case
    listing = market.sessions[69].date
    market = replace(market, universe=tuple(replace(instrument, listed_on=listing)
                                           if instrument.symbol == "TW_S0" else instrument
                                           for instrument in market.universe if instrument.symbol != "TW_S1"))
    del lows["TW_S1"]
    lows["TW_S0"] = tuple(bar for bar in lows["TW_S0"] if bar.date >= listing)
    result = run((market, lows, first, second, symbols, setter))
    assert result["benchmark_state"] == "pass"
    assert row(result, "TW_S0")["state"] == "excluded"
    assert result["status"] == "complete"
    assert result["matched_symbols"] == []


def test_benchmark_with_insufficient_verified_listing_history_still_blocks_market(scenario):
    case = scenario()
    market, lows, first, second, symbols, setter = case
    listing = market.sessions[69].date
    market = replace(market, universe=tuple(replace(instrument, listed_on=listing)
                                           if instrument.symbol == "TW_INDEX" else instrument
                                           for instrument in market.universe))
    lows["TW_INDEX"] = tuple(bar for bar in lows["TW_INDEX"] if bar.date >= listing)
    result = run((market, lows, first, second, symbols, setter))
    assert result["benchmark_state"] == "insufficient_history"
    assert result["status"] == "incomplete"
    assert result["matched_symbols"] is None


def test_observation_start_is_not_substituted_for_an_unknown_ipo(scenario):
    case = scenario()
    market, lows, first, second, symbols, setter = case
    observation = market.sessions[69].date
    market = replace(market, universe=tuple(replace(instrument, listed_on=None, history_start=observation)
                                           if instrument.symbol == "TW_S0" else instrument
                                           for instrument in market.universe))
    lows["TW_S0"] = tuple(bar for bar in lows["TW_S0"] if bar.date >= observation)
    result = run((market, lows, first, second, symbols, setter))
    assert row(result, "TW_S0")["state"] == "source_incomplete"
    assert result["status"] == "incomplete"
    assert result["matched_symbols"] is None


def test_benchmark_left_warmup_is_insufficient_history(scenario):
    case = scenario(first=0, stock_first=2)
    result = run(case)
    assert result["benchmark_state"] == "insufficient_history"
    assert result["status"] == "incomplete"


def test_same_selected_stock_pivot_for_both_windows_is_not_a_comparison(scenario):
    case = scenario(first=100, second=102, stock_first=101, stock_second=101, stock_lows=(80, 80))
    result = run(case, left=1, right=1, radius=2)
    assert result["status"] == "complete"
    assert row(result, "TW_S0")["matches"] is False
    assert "overlapping_pivots" in row(result, "TW_S0")["reason_codes"]


def test_adr_reit_are_candidates_and_etf_index_are_excluded(scenario):
    case = scenario(market_name="US")
    market, lows, first, second, symbols, setter = case
    extras = (Instrument("ADR", "adr", market.sessions[0].date),
              Instrument("REIT", "reit", market.sessions[0].date),
              Instrument("ETF", "etf", market.sessions[0].date))
    market = replace(market, universe=market.universe + extras)
    for instrument in extras:
        lows[instrument.symbol] = lows["US_S0"]
    result = run((market, lows, first, second, symbols, setter))
    assert result["matched_symbols"] == ["ADR", "REIT", "US_S0"]
    assert row(result, "ETF")["state"] == "excluded"


def test_selected_common_stock_benchmark_is_never_its_own_candidate(scenario):
    case = scenario()
    market, lows, first, second, _, _ = case
    result = compare_swing_lows(market, lows, "TW_S1", first, second, left=2, right=2, radius=3)
    assert result["benchmark_state"] == "pass"
    assert row(result, "TW_S1")["state"] == "excluded"
    assert "TW_S1" not in result["matched_symbols"]


@pytest.mark.parametrize("field,value", [("left", 0), ("right", 21), ("radius", -1),
                                         ("left", True), ("right", 1.5), ("radius", 21)])
def test_parameters_are_explicit_bounded_integers(scenario, field, value):
    case = scenario()
    with pytest.raises(SwingConfigurationError):
        run(case, **{field: value})


@pytest.mark.parametrize("dates", ["reversed", "equal", "outside", "datetime"])
def test_benchmark_dates_must_be_ordered_market_sessions(scenario, dates):
    case = scenario()
    market, lows, first, second, symbols, _ = case
    if dates == "reversed":
        first, second = second, first
    elif dates == "equal":
        second = first
    elif dates == "outside":
        first = date(1900, 1, 1)
    else:
        first = datetime.combine(first, datetime.min.time())
    with pytest.raises(SwingConfigurationError):
        compare_swing_lows(market, lows, symbols[2], first, second, left=2, right=2, radius=3)


@pytest.mark.parametrize("kind", ["unknown_symbol", "unknown_benchmark", "duplicate", "unsorted",
                                    "not_tuple", "bad_date", "non_fraction", "zero", "naive", "future", "before_close"])
def test_malformed_low_inputs_are_configuration_errors(scenario, kind):
    case = scenario()
    market, lows, first, second, symbols, _ = case
    benchmark = symbols[2]
    rows = list(lows["TW_S0"])
    if kind == "unknown_symbol":
        lows["UNKNOWN"] = tuple(rows)
    elif kind == "unknown_benchmark":
        benchmark = "UNKNOWN"
    elif kind == "duplicate":
        lows["TW_S0"] = tuple(rows[:5] + [rows[4]] + rows[5:])
    elif kind == "unsorted":
        lows["TW_S0"] = tuple(reversed(rows))
    elif kind == "not_tuple":
        lows["TW_S0"] = rows
    elif kind == "bad_date":
        lows["TW_S0"] = (replace(rows[0], date=date(1900, 1, 1)), *rows[1:])
    elif kind == "non_fraction":
        lows["TW_S0"] = (replace(rows[0], low=100), *rows[1:])
    elif kind == "zero":
        lows["TW_S0"] = (replace(rows[0], low=Fraction(0)), *rows[1:])
    elif kind == "naive":
        lows["TW_S0"] = (replace(rows[0], available_at=datetime(2026, 1, 1)), *rows[1:])
    elif kind == "before_close":
        lows["TW_S0"] = (replace(rows[0], available_at=market.sessions[0].closed_at - timedelta(seconds=1)), *rows[1:])
    else:
        lows["TW_S0"] = (replace(rows[0], available_at=market.cutoff + timedelta(seconds=1)), *rows[1:])
    with pytest.raises(SwingConfigurationError):
        compare_swing_lows(market, lows, benchmark, first, second, left=2, right=2, radius=3)


def test_bad_excluded_series_is_validated_even_after_benchmark_condition_fails(scenario):
    case = scenario(benchmark_lows=(70, 80))
    case[1]["TW_INDEX"] = (replace(case[1]["TW_INDEX"][0], low=Fraction(-1)), *case[1]["TW_INDEX"][1:])
    with pytest.raises(SwingConfigurationError):
        run(case)


def test_supplied_prelisting_low_is_rejected(scenario):
    case = scenario()
    market, lows, first, second, symbols, setter = case
    market = replace(market, universe=tuple(replace(instrument, listed_on=market.sessions[1].date)
                                           if instrument.symbol == "TW_S0" else instrument
                                           for instrument in market.universe))
    with pytest.raises(SwingConfigurationError):
        run((market, lows, first, second, symbols, setter))


def test_comparison_does_not_mutate_input_low_series(scenario):
    case = scenario()
    before = dict(case[1])
    run(case)
    assert case[1] == before
