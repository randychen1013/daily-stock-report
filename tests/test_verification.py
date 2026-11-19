"""Independent synthetic checks for the declared-universe verification view."""

from copy import deepcopy
from dataclasses import FrozenInstanceError, is_dataclass
from datetime import date
from fractions import Fraction
import json
import math

import pytest

from daily_stock_report.rs import rank_scores, score_security
from daily_stock_report.snapshot import parse_snapshot
from daily_stock_report.verification import (
    build_verification_export,
    moving_average_columns,
    rs_line_history,
    sample_rankings,
    verification_to_dict,
)


def _series(market_payload, symbol):
    return next(series for series in market_payload["series"] if series["symbol"] == symbol)


def _constant_prices(market_payload, symbol, close="1"):
    for bar in _series(market_payload, symbol)["bars"]:
        bar["close"] = close


def _flat_market(payload_factory, histories=(314,)):
    payload = payload_factory(histories=histories, markets=("TW",))
    market = payload["markets"][0]
    for series in market["series"]:
        _constant_prices(market, series["symbol"])
    return payload, market


@pytest.mark.parametrize("history", [49, 50, 149, 150, 199, 200])
def test_each_moving_average_has_its_own_exact_history_boundary(payload_factory, history):
    payload, market_payload = _flat_market(payload_factory, (history,))
    _constant_prices(market_payload, "TW_S0", "0.1")
    result = moving_average_columns(parse_snapshot(payload).markets[0], "TW_S0")

    assert (result.sma50, result.sma150, result.sma200) == tuple(
        Fraction(1, 10) if history >= period else None for period in (50, 150, 200)
    )
    assert (result.above_50_150, result.above_50_200, result.above_150_200) == (
        False if history >= 150 else None,
        False if history >= 200 else None,
        False if history >= 200 else None,
    )
    assert result.reason_codes == tuple(sorted(
        f"insufficient_sma{period}_history" for period in (50, 150, 200) if history < period
    ))


@pytest.mark.parametrize("missing_lag,missing_periods", [
    (20, (50, 150, 200)), (75, (150, 200)), (175, (200,)), (250, ()),
])
def test_missing_bar_affects_only_the_moving_averages_that_use_it(
    payload_factory, missing_lag, missing_periods,
):
    payload, market_payload = _flat_market(payload_factory)
    _series(market_payload, "TW_S0")["bars"].pop(-missing_lag - 1)
    result = moving_average_columns(parse_snapshot(payload).markets[0], "TW_S0")

    assert (result.sma50, result.sma150, result.sma200) == tuple(
        None if period in missing_periods else Fraction(1) for period in (50, 150, 200)
    )
    assert (result.above_50_150, result.above_50_200, result.above_150_200) == tuple(
        None if any(period in missing_periods for period in pair) else False
        for pair in ((50, 150), (50, 200), (150, 200))
    )
    assert result.reason_codes == tuple(sorted(
        f"missing_sma{period}_price" for period in missing_periods
    ))


@pytest.mark.parametrize("oldest,middle,recent,averages,flags", [
    ("4", "1", "3", (Fraction(3), Fraction(5, 3), Fraction(9, 4)), (True, True, False)),
    ("1", "4", "2", (Fraction(2), Fraction(10, 3), Fraction(11, 4)), (False, False, True)),
    ("4", "2", "2", (Fraction(2), Fraction(2), Fraction(5, 2)), (False, False, False)),
])
def test_three_ma_comparisons_are_independent_strict_comparisons(
    payload_factory, oldest, middle, recent, averages, flags,
):
    payload, market_payload = _flat_market(payload_factory, (200,))
    bars = _series(market_payload, "TW_S0")["bars"]
    for bar, close in zip(bars, [oldest] * 50 + [middle] * 100 + [recent] * 50):
        bar["close"] = close
    result = moving_average_columns(parse_snapshot(payload).markets[0], "TW_S0")
    assert (result.sma50, result.sma150, result.sma200) == averages
    assert (result.above_50_150, result.above_50_200, result.above_150_200) == flags
    assert result.reason_codes == ()


def test_ma_flags_do_not_require_current_close_above_sma50(payload_factory):
    payload, market_payload = _flat_market(payload_factory, (200,))
    bars = _series(market_payload, "TW_S0")["bars"]
    for bar, close in zip(bars, ["1"] * 50 + ["2"] * 100 + ["3"] * 49 + ["0.1"]):
        bar["close"] = close
    market = parse_snapshot(payload).markets[0]
    result = moving_average_columns(market, "TW_S0")
    assert market.prices("TW_S0")[market.as_of] < result.sma50
    assert (result.above_50_150, result.above_50_200, result.above_150_200) == (True, True, True)


def test_ma_uses_fraction_comparison_even_when_display_floats_tie(payload_factory):
    payload, market_payload = _flat_market(payload_factory, (200,))
    for bar in _series(market_payload, "TW_S0")["bars"][-50:]:
        bar["close"] = "1.000000000000000000000000000001"
    result = moving_average_columns(parse_snapshot(payload).markets[0], "TW_S0")
    epsilon = Fraction(1, 10**30)
    assert (result.sma50, result.sma150, result.sma200) == (
        1 + epsilon, 1 + epsilon / 3, 1 + epsilon / 4,
    )
    assert len({float(result.sma50), float(result.sma150), float(result.sma200)}) == 1
    assert (result.above_50_150, result.above_50_200, result.above_150_200) == (True, True, True)


@pytest.mark.parametrize("history,checked", [(251, 0), (252, 1), (313, 62), (314, 63), (315, 63)])
def test_rs_line_252_including_anchor_needs_314_sessions_for_all_63_checks(
    payload_factory, history, checked,
):
    payload, _ = _flat_market(payload_factory, (history,))
    result = rs_line_history(parse_snapshot(payload).markets[0], "TW_S0")
    assert result.requested_sessions == 63
    assert result.checked_sessions == checked
    assert result.window_complete is (checked == 63)
    assert result.ever_new_high is (False if checked == 63 else None)
    assert result.latest_confirmed_date is None
    assert result.reason_codes == (() if checked == 63 else ("insufficient_rs_line_history",))


@pytest.mark.parametrize("high_lag,expected", [(0, True), (20, True), (62, True), (63, False)])
def test_rs_line_searches_exactly_the_last_63_anchors(payload_factory, high_lag, expected):
    payload, market_payload = _flat_market(payload_factory)
    high_bar = _series(market_payload, "TW_S0")["bars"][-high_lag - 1]
    high_bar["close"] = "2"
    result = rs_line_history(parse_snapshot(payload).markets[0], "TW_S0")
    assert result.ever_new_high is expected
    assert result.latest_confirmed_date == (date.fromisoformat(high_bar["date"]) if expected else None)
    assert result.checked_sessions == 63
    assert result.window_complete is True
    assert result.reason_codes == ()


def test_rs_line_uses_stock_benchmark_ratio_and_latest_confirmed_witness(payload_factory):
    payload, market_payload = _flat_market(payload_factory)
    stock = _series(market_payload, "TW_S0")["bars"]
    benchmark = _series(market_payload, "TW_INDEX")["bars"]
    stock[-41]["close"] = "2"
    stock[-21]["close"] = "3"
    stock[-1]["close"] = "4"
    benchmark[-1]["close"] = "2"
    result = rs_line_history(parse_snapshot(payload).markets[0], "TW_S0")
    assert result.ever_new_high is True
    assert result.latest_confirmed_date == date.fromisoformat(stock[-21]["date"])


def test_rs_line_strict_comparison_preserves_fraction_precision(payload_factory):
    payload, market_payload = _flat_market(payload_factory)
    _series(market_payload, "TW_S0")["bars"][-1]["close"] = "1.00000000000000000001"
    market = parse_snapshot(payload).markets[0]
    result = rs_line_history(market, "TW_S0")
    assert result.ever_new_high is True
    assert result.latest_confirmed_date == market.as_of


def test_rs_line_expired_high_outside_each_252_session_window_is_ignored(payload_factory):
    payload, market_payload = _flat_market(payload_factory, (315,))
    bars = _series(market_payload, "TW_S0")["bars"]
    bars[0]["close"] = "10"
    bars[-1]["close"] = "2"
    market = parse_snapshot(payload).markets[0]
    result = rs_line_history(market, "TW_S0")
    assert result.ever_new_high is True
    assert result.latest_confirmed_date == market.as_of
    assert result.checked_sessions == 63


@pytest.mark.parametrize("has_witness", [False, True])
def test_rs_line_unknown_window_requires_evidence_to_claim_yes(payload_factory, has_witness):
    payload, market_payload = _flat_market(payload_factory)
    bars = _series(market_payload, "TW_S0")["bars"]
    bars.pop(0)  # Only the earliest anchor depends on this missing bar.
    if has_witness:
        bars[-21]["close"] = "2"
    result = rs_line_history(parse_snapshot(payload).markets[0], "TW_S0")
    assert result.ever_new_high is (True if has_witness else None)
    assert result.latest_confirmed_date == (
        date.fromisoformat(bars[-21]["date"]) if has_witness else None
    )
    assert result.checked_sessions == 62
    assert result.window_complete is False
    assert result.reason_codes == ("missing_rs_line_price",)


def test_latest_confirmed_high_remains_disclosed_when_a_later_anchor_is_unknown(payload_factory):
    payload, market_payload = _flat_market(payload_factory)
    bars = _series(market_payload, "TW_S0")["bars"]
    witness_date = date.fromisoformat(bars[-21]["date"])
    bars[-21]["close"] = "2"
    bars.pop()
    result = rs_line_history(parse_snapshot(payload).markets[0], "TW_S0")
    assert result.ever_new_high is True
    assert result.latest_confirmed_date == witness_date
    assert result.checked_sessions == 62
    assert result.window_complete is False


def test_rs_line_missing_benchmark_is_explicit_and_does_not_check_anchors(payload_factory):
    payload, market_payload = _flat_market(payload_factory)
    market_payload["benchmark"] = None
    result = rs_line_history(parse_snapshot(payload).markets[0], "TW_S0")
    assert result.ever_new_high is None
    assert result.latest_confirmed_date is None
    assert result.checked_sessions == 0
    assert result.requested_sessions == 63
    assert result.window_complete is False
    assert result.reason_codes == ("missing_benchmark",)


def test_rs_line_also_respects_benchmark_listing_history(payload_factory):
    payload, market_payload = _flat_market(payload_factory)
    benchmark = next(item for item in market_payload["universe"] if item["symbol"] == "TW_INDEX")
    benchmark["listed_on"] = market_payload["sessions"][-252]["date"]
    series = _series(market_payload, "TW_INDEX")
    series["bars"] = series["bars"][-252:]
    result = rs_line_history(parse_snapshot(payload).markets[0], "TW_S0")
    assert result.ever_new_high is None
    assert result.checked_sessions == 1
    assert result.reason_codes == ("insufficient_rs_line_history",)


def test_rs_line_reasons_distinguish_short_history_from_missing_expected_prices(payload_factory):
    payload, market_payload = _flat_market(payload_factory, (252,))
    _series(market_payload, "TW_S0")["bars"].pop()
    result = rs_line_history(parse_snapshot(payload).markets[0], "TW_S0")
    assert result.ever_new_high is None
    assert result.checked_sessions == 0
    assert result.reason_codes == ("insufficient_rs_line_history", "missing_rs_line_price")


@pytest.mark.parametrize("listed_on", [None, "2000-01-01"])
def test_rs_line_accepts_complete_validated_research_observation_history(payload_factory, listed_on):
    payload, market_payload = _flat_market(payload_factory)
    payload["schema_version"] = "2"
    payload["price_basis"] = "provider-close-unverified-v1"
    for item in market_payload["universe"]:
        item["history_start"] = None
        if item["symbol"] == "TW_S0":
            item["listed_on"] = listed_on
            item["history_start"] = market_payload["sessions"][0]["date"]
    for series in market_payload["series"]:
        series["price_basis"] = payload["price_basis"]
    result = rs_line_history(parse_snapshot(payload).markets[0], "TW_S0")
    assert result.ever_new_high is False
    assert result.checked_sessions == 63
    assert result.window_complete is True


def test_export_keeps_more_than_100_rows_nonmatches_and_short_ipos(payload_factory):
    filters = {"rs_threshold": 99, "rs_operator": ">", "sma_enabled": True, "rs_line_mode": "breakout"}
    snapshot = parse_snapshot(payload_factory(histories=(64,) * 102 + (20,), markets=("TW",), filters=filters))
    result = build_verification_export(snapshot).markets[0]
    expected_symbols = sorted(f"TW_S{number}" for number in range(103))
    assert [row.symbol for row in result.rows] == expected_symbols
    assert result.stock_count == 103
    assert result.ranked_count == 102
    assert result.ranking_status == "ranked"
    ipo = next(row for row in result.rows if row.symbol == "TW_S102")
    assert ipo.score.history_sessions == 20
    assert ipo.score.score_status == "insufficient_history"
    assert ipo.pr is None
    assert ipo.ranking_status == "insufficient_history"
    assert ipo.rs_line.ever_new_high is None


def test_export_reuses_public_partial_history_scores_and_percentiles(payload_factory):
    snapshot = parse_snapshot(payload_factory(markets=("TW",)))
    market = snapshot.markets[0]
    scores = {item.symbol: score_security(market, item.symbol) for item in market.universe if item.kind == "common_stock"}
    ranks = rank_scores({symbol: score.raw for symbol, score in scores.items()})
    result = build_verification_export(snapshot).markets[0]
    assert [row.pr for row in result.rows] == [1, 33, 66, 99]
    assert result.ranked_count == 4
    for row in result.rows:
        assert row.score == scores[row.symbol]
        assert row.pr == ranks[row.symbol].rs
        assert row.ranking_status == ranks[row.symbol].ranking_status


@pytest.mark.parametrize("histories,table_status,ranked_count", [
    ((20, 63), "insufficient_population", 0),
    ((20, 64), "insufficient_population", 0),
    ((64, 64), "ranked", 2),
])
def test_export_population_status_distinguishes_unranked_scores(payload_factory, histories, table_status, ranked_count):
    result = build_verification_export(parse_snapshot(payload_factory(histories=histories, markets=("TW",)))).markets[0]
    assert result.ranking_status == table_status
    assert result.ranked_count == ranked_count
    for row in result.rows:
        assert row.ranking_status == (
            table_status if row.score.score_status == "computed" else "insufficient_history"
        )
        assert row.pr == (50 if table_status == "ranked" else None)


def test_missing_required_stock_price_blocks_its_market_without_affecting_other_market(payload_factory):
    payload = payload_factory(histories=(253, 127, 20))
    baseline = build_verification_export(parse_snapshot(payload))
    _series(payload["markets"][0], "TW_S0")["bars"].pop(30)
    result = build_verification_export(parse_snapshot(payload))
    assert result.markets[1] == baseline.markets[1]
    market = result.markets[0]
    assert market.ranking_status == "blocked_incomplete"
    assert market.ranked_count == 0
    assert market.stock_count == 3
    assert {row.pr for row in market.rows} == {None}
    assert {row.ranking_status for row in market.rows} == {"blocked_incomplete"}
    assert [row.score.score_status for row in market.rows] == [
        "source_incomplete", "computed", "insufficient_history",
    ]


@pytest.mark.parametrize("missing", ["old_stock_bar", "benchmark_bar", "benchmark_series", "benchmark_symbol"])
def test_extra_rs_line_or_benchmark_gaps_do_not_shrink_pr_periods_or_ranking_pool(payload_factory, missing):
    payload, market_payload = _flat_market(payload_factory, (314, 314))
    baseline = build_verification_export(parse_snapshot(payload)).markets[0]
    if missing == "old_stock_bar":
        _series(market_payload, "TW_S0")["bars"].pop(0)
    elif missing == "benchmark_bar":
        _series(market_payload, "TW_INDEX")["bars"].pop()
    elif missing == "benchmark_series":
        market_payload["series"] = [series for series in market_payload["series"] if series["symbol"] != "TW_INDEX"]
    else:
        market_payload["benchmark"] = None
    result = build_verification_export(parse_snapshot(payload)).markets[0]
    assert result.ranking_status == "ranked"
    assert result.ranked_count == 2
    assert [row.score for row in result.rows] == [row.score for row in baseline.rows]
    assert [row.pr for row in result.rows] == [50, 50]
    assert all(row.score.periods == (63, 126, 189, 252) for row in result.rows)
    assert result.rows[0].rs_line.ever_new_high is None
    assert result.rows[0].rs_line.window_complete is False


def test_export_current_close_is_none_when_the_as_of_bar_is_missing(payload_factory):
    payload = payload_factory(histories=(64, 64), markets=("TW",))
    _series(payload["markets"][0], "TW_S0")["bars"].pop()
    row = build_verification_export(parse_snapshot(payload)).markets[0].rows[0]
    assert row.close is None
    assert row.ranking_status == "blocked_incomplete"
    assert row.score.score_status == "source_incomplete"


def test_missing_stock_series_stays_visible_with_independent_column_reasons(payload_factory):
    payload, market_payload = _flat_market(payload_factory, (314, 314))
    market_payload["series"] = [series for series in market_payload["series"] if series["symbol"] != "TW_S0"]
    row = build_verification_export(parse_snapshot(payload)).markets[0].rows[0]
    assert row.symbol == "TW_S0"
    assert row.close is None
    assert row.score.reason_codes == ("missing_series",)
    assert row.ranking_status == "blocked_incomplete"
    assert row.moving_averages.reason_codes == (
        "missing_sma150_price", "missing_sma200_price", "missing_sma50_price",
    )
    assert (row.moving_averages.sma50, row.moving_averages.sma150, row.moving_averages.sma200) == (None, None, None)
    assert row.rs_line.ever_new_high is None
    assert row.rs_line.checked_sessions == 0
    assert row.rs_line.reason_codes == ("missing_rs_line_price",)


def test_export_includes_mixed_tradeable_assets_excludes_indexes_and_tracks_pure_equity_pr(payload_factory):
    payload = payload_factory(histories=(253,) * 5, markets=("US",))
    market_payload = payload["markets"][0]
    kinds = ("common_stock", "adr", "reit", "etf", "index")
    for item, kind in zip(market_payload["universe"][:5], kinds):
        item["kind"] = kind
    benchmark = next(item for item in market_payload["universe"] if item["symbol"] == "US_INDEX")
    benchmark["kind"] = "index"
    result = build_verification_export(parse_snapshot(payload)).markets[0]
    assert [row.symbol for row in result.rows] == ["US_S0", "US_S1", "US_S2", "US_S3"]
    assert result.stock_count == result.ranked_count == 4
    assert [row.pr for row in result.rows] == [50, 50, 50, 50]
    assert [row.equity_pr for row in result.rows] == [50, 50, 50, None]


def test_empty_eligible_stock_universe_produces_an_empty_declared_table(payload_factory):
    payload = payload_factory(histories=(), markets=("TW",))
    result = build_verification_export(parse_snapshot(payload)).markets[0]
    assert result.rows == ()
    assert result.stock_count == result.ranked_count == 0
    assert result.ranking_status == "insufficient_population"


def test_saved_filter_changes_do_not_change_any_verification_columns(payload_factory):
    payload = payload_factory(histories=(314, 127))
    baseline = build_verification_export(parse_snapshot(payload))
    for market in payload["markets"]:
        market["filters"] = {"rs_threshold": 99, "rs_operator": ">", "sma_enabled": True, "rs_line_mode": "breakout"}
    assert build_verification_export(parse_snapshot(payload)) == baseline


def test_export_is_repeatable_and_does_not_mutate_validated_snapshot(payload_factory):
    snapshot = parse_snapshot(payload_factory(histories=(314, 127)))
    original = deepcopy(snapshot)
    first = build_verification_export(snapshot)
    assert snapshot == original
    assert build_verification_export(snapshot) == first


@pytest.mark.parametrize("object_path,field", [
    ((), "scope"), (("markets", 0), "stock_count"),
    (("markets", 0, "rows", 0), "pr"),
    (("markets", 0, "rows", 0, "moving_averages"), "sma50"),
    (("markets", 0, "rows", 0, "rs_line"), "ever_new_high"),
])
def test_verification_contracts_are_frozen_dataclasses(payload_factory, object_path, field):
    target = build_verification_export(parse_snapshot(payload_factory(markets=("TW",))))
    for component in object_path:
        target = target[component] if isinstance(component, int) else getattr(target, component)
    assert is_dataclass(target)
    with pytest.raises(FrozenInstanceError):
        setattr(target, field, None)


@pytest.mark.parametrize("is_demo", [False, True])
def test_json_export_retains_scope_and_provenance_without_claiming_full_market(payload_factory, is_demo):
    payload = payload_factory()
    payload["is_demo"] = is_demo
    payload["markets"].reverse()
    snapshot = parse_snapshot(payload)
    result = verification_to_dict(build_verification_export(snapshot))
    assert set(result) == {
        "snapshot_id", "is_demo", "schema_version", "price_basis", "cutoff", "scope", "markets",
    }
    assert result["scope"] == "declared_snapshot_universe"
    assert result["is_demo"] is is_demo
    assert result["schema_version"] == snapshot.schema_version
    assert result["snapshot_id"] == snapshot.snapshot_id
    assert result["price_basis"] == snapshot.price_basis
    assert result["cutoff"] == snapshot.cutoff.isoformat()
    assert [market["market"] for market in result["markets"]] == ["TW", "US"]
    for market, original in zip(result["markets"], snapshot.markets):
        assert set(market) == {
            "market", "as_of", "benchmark", "universe_id", "universe_version", "ranking_status",
            "stock_count", "ranked_count", "rows",
        }
        assert market["as_of"] == original.as_of.isoformat()
        assert market["benchmark"] == original.benchmark
        assert market["universe_id"] == original.universe_id
        assert market["universe_version"] == original.universe_version
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_json_rows_have_explicit_filter_columns_and_exact_pr_weight_metadata(payload_factory):
    payload = payload_factory(histories=(127, 253), markets=("TW",))
    result = verification_to_dict(build_verification_export(parse_snapshot(payload)))
    row = result["markets"][0]["rows"][0]
    assert set(row) == {
        "symbol", "kind", "close", "sma50", "sma150", "sma200", "sma50_gt150", "sma50_gt200",
        "sma150_gt200", "ma_reason_codes", "pr", "equity_pr", "pr_status", "score_status", "history_sessions",
        "short_history", "pr_periods", "pr_weights", "pr_raw", "rs_line_new_high_3m",
        "rs_line_latest_confirmed_high_date", "rs_line_checked_sessions", "rs_line_requested_sessions",
        "rs_line_window_complete", "rs_line_reason_codes",
    }
    assert row["close"] == 663.0
    assert row["history_sessions"] == 127
    assert row["short_history"] is True
    assert row["pr_periods"] == [63, 126]
    assert row["pr_weights"] == [
        {"period": 63, "numerator": 2, "denominator": 3},
        {"period": 126, "numerator": 1, "denominator": 3},
    ]
    assert row["pr_raw"] == float(Fraction(11, 30))
    assert row["pr_status"] == "ranked"
    assert row["score_status"] == "computed"
    assert row["sma50_gt150"] is None
    assert row["rs_line_new_high_3m"] is None
    assert row["rs_line_latest_confirmed_high_date"] is None
    assert row["rs_line_requested_sessions"] == 63
    assert result["markets"][0]["rows"][1]["short_history"] is False
    for field in ("close", "sma50", "pr_raw"):
        assert isinstance(row[field], float) and math.isfinite(row[field])
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_json_confirmed_rs_line_high_keeps_boolean_and_iso_date(payload_factory):
    payload, market_payload = _flat_market(payload_factory)
    bars = _series(market_payload, "TW_S0")["bars"]
    bars[-21]["close"] = "2"
    row = verification_to_dict(build_verification_export(parse_snapshot(payload)))["markets"][0]["rows"][0]
    assert row["rs_line_new_high_3m"] is True
    assert row["rs_line_latest_confirmed_high_date"] == bars[-21]["date"]
    assert row["rs_line_checked_sessions"] == row["rs_line_requested_sessions"] == 63
    assert row["rs_line_window_complete"] is True
    assert row["rs_line_reason_codes"] == []
    assert json.loads(json.dumps(row, allow_nan=False)) == row


def test_sample_ranking_does_not_change_blocked_full_market_pr(payload_factory):
    p = payload_factory(histories=(253, 253, 253), markets=("US",))
    p["markets"][0]["series"][2]["bars"].pop()
    before = deepcopy(p)
    export = build_verification_export(parse_snapshot(p))
    rankings = sample_rankings(export)
    assert all(r.pr is None for r in export.markets[0].rows)
    assert rankings == {"US": {"US_S0": 50, "US_S1": 50}}
    assert p == before


def test_single_score_never_becomes_a_fake_percentile(payload_factory):
    p = payload_factory(histories=(253, 1), markets=("US",))
    assert sample_rankings(build_verification_export(parse_snapshot(p))) == {"US": {}}
