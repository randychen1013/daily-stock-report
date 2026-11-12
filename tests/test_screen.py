"""Whole-market screening and deterministic report acceptance scenarios."""

from copy import deepcopy

import pytest

from daily_stock_report.screen import report_to_dict, screen
from daily_stock_report.snapshot import parse_snapshot


def report(payload):
    return report_to_dict(screen(parse_snapshot(payload)))


def rows(market):
    return {row["symbol"]: row for row in market["securities"]}


def ratings(market):
    return {symbol: row["rs"] for symbol, row in rows(market).items()}


def conditions(row):
    return {condition["name"]: condition for condition in row["conditions"]}


def test_two_markets_rank_partial_histories_in_one_pool_each(payload_factory):
    result = report(payload_factory())
    assert result["status"] == "complete"
    assert result["mode"] == "offline_validation"
    assert result["scope"] == "declared_snapshot_universe"
    for market in result["markets"]:
        name = market["market"]
        assert ratings(market) == {f"{name}_INDEX": None, f"{name}_S0": 1,
                                   f"{name}_S1": 33, f"{name}_S2": 66, f"{name}_S3": 99}
        assert market["ranking_status"] == "ranked"
        assert market["matched_symbols"] == [f"{name}_S{i}" for i in range(4)]
        assert market["counts"] == {"declared": 5, "ranking_eligible": 4, "excluded_asset": 1,
                                     "scoreable": 4, "insufficient_history": 0,
                                     "source_incomplete": 0, "ranked": 4, "matched": 4}
        assert rows(market)[f"{name}_INDEX"]["matches"] is False


def test_report_keeps_exact_periods_weights_and_snapshot_provenance(payload_factory):
    payload = payload_factory(markets=("TW",))
    original = deepcopy(payload)
    result = report(payload)
    security = rows(result["markets"][0])["TW_S1"]
    assert security["history_sessions"] == 127
    assert security["short_history"] is True
    assert security["periods"] == [63, 126]
    assert security["weights"] == [{"numerator": 2, "denominator": 3},
                                     {"numerator": 1, "denominator": 3}]
    assert security["raw"] == {"numerator": 11, "denominator": 30}
    assert security["sorting_score"] == "0.366666666667"
    for field in ("schema_version", "snapshot_id", "is_demo", "price_basis", "rule_version", "cutoff"):
        assert result[field] == payload[field]
    assert payload == original


def test_condition_changes_filter_results_without_changing_ranking_pool(payload_factory):
    payload = payload_factory()
    baseline = report(payload)
    for market in payload["markets"]:
        market["filters"] = {"rs_threshold": 85, "rs_operator": ">=", "sma_enabled": True,
                              "rs_line_mode": "at_high"}
    filtered = report(payload)
    for before, after in zip(baseline["markets"], filtered["markets"]):
        assert ratings(after) == ratings(before)
        assert after["counts"]["ranking_eligible"] == 4
        assert after["matched_symbols"] == [f"{after['market']}_S3"]


def test_change_in_us_prices_does_not_change_tw_result(payload_factory):
    payload = payload_factory()
    before = report(payload)
    payload["markets"][1]["series"][0]["bars"][-1]["close"] = "9999"
    after = report(payload)
    assert after["markets"][0] == before["markets"][0]
    assert ratings(after["markets"][1]) != ratings(before["markets"][1])


@pytest.mark.parametrize("missing_symbol", ["TW_S0", "TW_INDEX"])
def test_missing_expected_stock_or_selected_benchmark_blocks_only_that_market(payload_factory, missing_symbol):
    payload = payload_factory(filters={"rs_threshold": 1, "rs_operator": ">=",
                                       "sma_enabled": False, "rs_line_mode": None})
    tw = payload["markets"][0]
    tw["series"] = [series for series in tw["series"] if series["symbol"] != missing_symbol]
    result = report(payload)
    assert result["status"] == "incomplete"
    blocked, healthy = result["markets"]
    assert blocked["status"] == "incomplete"
    assert blocked["ranking_status"] == "blocked_incomplete"
    assert blocked["matched_symbols"] is None
    assert blocked["counts"]["matched"] is None
    assert blocked["counts"]["ranked"] == 0
    assert blocked["counts"]["source_incomplete"] == 1
    assert all(row["rs"] is None and row["matches"] is None for row in blocked["securities"])
    assert {"symbol": missing_symbol, "reason_code": "missing_series", "dates": []} in blocked["coverage_issues"]
    for row in blocked["securities"]:
        if row["kind"] == "common_stock":
            assert conditions(row)["rs"]["state"] == "insufficient"
            assert conditions(row)["rs"]["reason_codes"] == ["market_incomplete"]
    assert rows(blocked)["TW_S3"]["raw"] == {"numerator": 14, "denominator": 25}
    assert healthy["status"] == "complete"
    assert healthy["ranking_status"] == "ranked"
    assert healthy["matched_symbols"] == [f"US_S{i}" for i in range(4)]


def test_internal_source_gap_cannot_shorten_formula_or_silently_shrink_pool(payload_factory):
    payload = payload_factory(markets=("TW",))
    missing = payload["markets"][0]["series"][3]["bars"].pop(17)["date"]
    market = report(payload)["markets"][0]
    affected = rows(market)["TW_S3"]
    assert market["status"] == "incomplete"
    assert market["counts"]["ranking_eligible"] == 4
    assert affected["score_status"] == "source_incomplete"
    assert affected["raw"] is None
    assert affected["periods"] == [63, 126, 189, 252]
    assert any(issue["symbol"] == "TW_S3" and missing in issue["dates"]
               for issue in market["coverage_issues"])
    assert all(row["rs"] is None for row in market["securities"])


def test_zero_matches_is_a_complete_ranked_result(payload_factory):
    payload = payload_factory(markets=("TW",), filters={"rs_threshold": 99, "rs_operator": ">",
                                                       "sma_enabled": False, "rs_line_mode": None})
    market = report(payload)["markets"][0]
    assert market["status"] == "complete"
    assert market["ranking_status"] == "ranked"
    assert market["matched_symbols"] == []
    assert market["counts"]["matched"] == 0
    assert all(row["matches"] is False for row in market["securities"])


@pytest.mark.parametrize("histories", [(), (253,)])
def test_empty_or_single_stock_population_is_complete_but_unrankable(payload_factory, histories):
    payload = payload_factory(histories=histories, markets=("TW",),
                              filters={"rs_threshold": 1, "rs_operator": ">=",
                                       "sma_enabled": False, "rs_line_mode": None})
    market = report(payload)["markets"][0]
    assert market["status"] == "complete"
    assert market["ranking_status"] == "insufficient_population"
    assert market["matched_symbols"] == []
    assert market["counts"]["ranked"] == 0
    assert market["counts"]["source_incomplete"] == 0
    if histories:
        row = rows(market)["TW_S0"]
        assert row["matches"] is None
        assert conditions(row)["rs"]["reason_codes"] == ["insufficient_population"]


def test_genuine_short_history_is_not_a_source_completeness_failure(payload_factory):
    payload = payload_factory(histories=(63, 253), markets=("TW",),
                              filters={"rs_threshold": 1, "rs_operator": ">=",
                                       "sma_enabled": False, "rs_line_mode": None})
    market = report(payload)["markets"][0]
    assert market["status"] == "complete"
    assert market["counts"]["insufficient_history"] == 1
    assert market["counts"]["source_incomplete"] == 0
    row = rows(market)["TW_S0"]
    assert row["score_status"] == "insufficient_history"
    assert conditions(row)["rs"]["reason_codes"] == ["insufficient_history"]


def test_fail_dominates_insufficient_when_combining_enabled_conditions(payload_factory):
    payload = payload_factory(histories=(64, 253), markets=("TW",),
                              filters={"rs_threshold": 85, "rs_operator": ">=",
                                       "sma_enabled": True, "rs_line_mode": "at_high"})
    market = report(payload)["markets"][0]
    row = rows(market)["TW_S0"]
    assert conditions(row)["rs"]["state"] == "fail"
    assert conditions(row)["sma"]["state"] == "insufficient"
    assert conditions(row)["rs_line"]["state"] == "insufficient"
    assert row["matches"] is False


def test_insufficient_without_failure_remains_unknown_match(payload_factory):
    payload = payload_factory(histories=(64, 253), markets=("TW",),
                              filters={"rs_threshold": 1, "rs_operator": ">=",
                                       "sma_enabled": True, "rs_line_mode": None})
    market = report(payload)["markets"][0]
    assert conditions(rows(market)["TW_S0"])["rs"]["state"] == "pass"
    assert rows(market)["TW_S0"]["matches"] is None
    assert market["matched_symbols"] == ["TW_S1"]


def test_disabled_long_conditions_do_not_create_coverage_failures(payload_factory):
    payload = payload_factory(histories=(252,), markets=("TW",))
    item = payload["markets"][0]
    item["series"][0]["bars"] = item["series"][0]["bars"][-190:]
    item["series"][1]["bars"] = item["series"][1]["bars"][-1:]
    market = report(payload)["markets"][0]
    assert market["status"] == "complete"
    assert market["coverage_issues"] == []
    assert market["matched_symbols"] == ["TW_S0"]


def test_active_line_gap_in_benchmark_blocks_market_but_disabling_line_restores_complete(payload_factory):
    payload = payload_factory(histories=(252,), markets=("TW",),
                              filters={"rs_threshold": None, "rs_operator": ">=",
                                       "sma_enabled": False, "rs_line_mode": "at_high"})
    payload["markets"][0]["series"][1]["bars"].pop(1)
    blocked = report(payload)["markets"][0]
    assert blocked["status"] == "incomplete"
    assert blocked["matched_symbols"] is None
    assert blocked["counts"]["source_incomplete"] == 1
    payload["markets"][0]["filters"]["rs_line_mode"] = None
    assert report(payload)["markets"][0]["status"] == "complete"


def test_input_order_and_repeated_execution_do_not_change_report(payload_factory):
    payload = payload_factory()
    expected = report(payload)
    assert report(payload) == expected
    payload["markets"].reverse()
    for market in payload["markets"]:
        market["universe"].reverse()
        market["series"].reverse()
    assert report(payload) == expected


@pytest.mark.parametrize("kind", ["index", "etf"])
def test_excluded_assets_never_match_when_all_filters_are_disabled(payload_factory, kind):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["universe"][-1]["kind"] = kind
    row = rows(report(payload)["markets"][0])["TW_INDEX"]
    assert row["score_status"] == "excluded_asset"
    assert row["matches"] is False
    assert all(result["state"] == "excluded" for result in row["conditions"])
