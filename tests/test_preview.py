"""Compose conditions without changing rankings or hiding unresolved results."""

from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from datetime import timedelta
from fractions import Fraction
import json

import pytest

from daily_stock_report import parse_snapshot, report_to_dict, screen
from daily_stock_report.preview import SwingRule, preview
from daily_stock_report.swings import LowBar, RULE_VERSION, SwingConfigurationError


@pytest.fixture
def case_factory(payload_factory):
    def make(*, histories=(253, 253), markets=("TW",), filters=None):
        snapshot = parse_snapshot(payload_factory(histories=histories, markets=markets, filters=filters))
        rules, lows = {}, {}
        for market in snapshot.markets:
            rules[market.market] = SwingRule(f"{market.market}_INDEX", market.sessions[70].date,
                                            market.sessions[180].date, 2, 2, 3)
            series = {}
            for instrument in market.universe:
                rows = []
                for index, session in enumerate(market.sessions):
                    if session.date < instrument.listed_on:
                        continue
                    low = 100
                    if instrument.kind == "index":
                        low = {70: 70, 180: 60}.get(index, low)
                    elif instrument.symbol.endswith("S0"):
                        low = {70: 80, 180: 90}.get(index, low)
                    else:
                        low = {70: 90, 180: 80}.get(index, low)
                    rows.append(LowBar(session.date, Fraction(low), session.closed_at + timedelta(minutes=1)))
                series[instrument.symbol] = tuple(rows)
            lows[market.market] = series
        return snapshot, rules, lows
    return make


def security(result, market, symbol):
    market_result = next(item for item in result["markets"] if item["market"] == market)
    return next(item for item in market_result["securities"] if item["symbol"] == symbol)


def test_disabled_swings_preserve_base_matches_and_require_no_low_prices(case_factory):
    snapshot, _, _ = case_factory()
    base = report_to_dict(screen(snapshot))
    result = preview(snapshot)
    assert result["preview_version"] == "1"
    assert result["base_report"] == base
    assert result["low_comparisons"] == {}
    assert result["rule_versions"] == {"rs": snapshot.rule_version, "swings": RULE_VERSION}
    for field in ("snapshot_id", "is_demo", "price_basis", "cutoff", "mode", "scope", "status"):
        assert result[field] == base[field]
    for market_result, base_market in zip(result["markets"], base["markets"]):
        assert market_result["swing_enabled"] is False
        assert market_result["matched_symbols"] == base_market["matched_symbols"]
        assert all(item["swing_matches"] is None for item in market_result["securities"])
        assert [item["matches"] for item in market_result["securities"]] == [item["matches"] for item in base_market["securities"]]


def test_both_conditions_must_pass_and_excluded_assets_stay_false(case_factory):
    snapshot, rules, lows = case_factory()
    result = preview(snapshot, swing_rules=rules, lows=lows)
    assert result["status"] == "complete"
    assert result["markets"][0]["matched_symbols"] == ["TW_S0"]
    assert security(result, "TW", "TW_S0") == {
        "symbol": "TW_S0", "base_matches": True, "swing_matches": True, "matches": True,
    }
    assert security(result, "TW", "TW_S1")["base_matches"] is True
    assert security(result, "TW", "TW_S1")["swing_matches"] is False
    assert security(result, "TW", "TW_S1")["matches"] is False
    assert security(result, "TW", "TW_INDEX")["matches"] is False


def test_base_failure_cannot_be_overridden_by_a_swing_pass(case_factory):
    snapshot, rules, lows = case_factory(filters={"rs_threshold": 50, "rs_operator": ">",
                                                "sma_enabled": False, "rs_line_mode": None})
    result = preview(snapshot, swing_rules=rules, lows=lows)
    assert security(result, "TW", "TW_S0")["base_matches"] is False
    assert security(result, "TW", "TW_S0")["swing_matches"] is True
    assert security(result, "TW", "TW_S0")["matches"] is False
    assert result["markets"][0]["matched_symbols"] == []


def test_composition_keeps_original_rs_population_and_ratings(case_factory):
    snapshot, rules, lows = case_factory()
    expected = report_to_dict(screen(snapshot))
    result = preview(snapshot, swing_rules=rules, lows=lows)
    assert result["base_report"] == expected
    ranked = [item for item in result["base_report"]["markets"][0]["securities"] if item["rs"] is not None]
    assert len(ranked) == 2
    assert all(item["rs"] == 50 for item in ranked)
    assert result["markets"][0]["matched_symbols"] == ["TW_S0"]


def test_individual_unknown_base_answer_is_exposed_without_blocking_market(case_factory):
    snapshot, rules, lows = case_factory(histories=(253,), filters={
        "rs_threshold": 80, "rs_operator": ">", "sma_enabled": False, "rs_line_mode": None,
    })
    result = preview(snapshot, swing_rules=rules, lows=lows)
    market = result["markets"][0]
    assert market["status"] == "complete"
    assert market["matched_symbols"] == []
    assert market["unresolved_symbols"] == ["TW_S0"]
    assert security(result, "TW", "TW_S0")["matches"] is None


def test_known_false_swing_resolves_unknown_base_to_false(case_factory):
    snapshot, rules, lows = case_factory(histories=(253,), filters={
        "rs_threshold": 80, "rs_operator": ">", "sma_enabled": False, "rs_line_mode": None,
    })
    lows["TW"]["TW_S0"] = tuple(replace(bar, low=Fraction(100)) for bar in lows["TW"]["TW_S0"])
    result = preview(snapshot, swing_rules=rules, lows=lows)
    assert security(result, "TW", "TW_S0")["base_matches"] is None
    assert security(result, "TW", "TW_S0")["swing_matches"] is False
    assert security(result, "TW", "TW_S0")["matches"] is False
    assert result["markets"][0]["unresolved_symbols"] == []


def test_disabled_market_keeps_individual_unknown_base_answer(case_factory):
    snapshot, _, _ = case_factory(histories=(253,), filters={
        "rs_threshold": 80, "rs_operator": ">", "sma_enabled": False, "rs_line_mode": None,
    })
    result = preview(snapshot)
    assert result["markets"][0]["status"] == "complete"
    assert result["markets"][0]["unresolved_symbols"] == ["TW_S0"]
    assert security(result, "TW", "TW_S0")["matches"] is None


def test_missing_enabled_low_data_blocks_only_that_market(case_factory):
    snapshot, rules, _ = case_factory(markets=("TW", "US"))
    result = preview(snapshot, swing_rules={"US": rules["US"]})
    tw, us = result["markets"]
    assert tw["market"] == "TW" and tw["status"] == "complete"
    assert us["market"] == "US" and us["status"] == "incomplete"
    assert us["matched_symbols"] is None
    assert all(item["matches"] is None for item in us["securities"])
    assert result["status"] == "incomplete"
    assert result["base_report"]["status"] == "complete"


def test_base_data_failure_blocks_final_results_even_when_swings_pass(case_factory):
    snapshot, rules, lows = case_factory()
    market = snapshot.markets[0]
    series = tuple(replace(item, bars=item.bars[:-1]) if item.symbol == "TW_S1" else item
                   for item in market.series)
    snapshot = replace(snapshot, markets=(replace(market, series=series),))
    result = preview(snapshot, swing_rules=rules, lows=lows)
    assert result["base_report"]["status"] == "incomplete"
    assert result["low_comparisons"]["TW"]["status"] == "complete"
    assert result["markets"][0]["matched_symbols"] is None
    assert all(item["matches"] is None for item in result["markets"][0]["securities"])


def test_known_recent_ipo_exclusion_keeps_partial_rs_and_mature_matches(case_factory):
    snapshot, rules, lows = case_factory(histories=(64, 253), filters={
        "rs_threshold": 1, "rs_operator": ">=", "sma_enabled": False, "rs_line_mode": None,
    })
    sessions = snapshot.markets[0].sessions
    lows["TW"]["TW_S1"] = tuple(replace(bar, low=Fraction({sessions[70].date: 80,
                                                         sessions[180].date: 90}.get(bar.date, 100)))
                                     for bar in lows["TW"]["TW_S1"])
    result = preview(snapshot, swing_rules=rules, lows=lows)
    assert result["status"] == "complete"
    assert result["markets"][0]["matched_symbols"] == ["TW_S1"]
    assert security(result, "TW", "TW_S0")["matches"] is False
    base_stock = next(item for item in result["base_report"]["markets"][0]["securities"] if item["symbol"] == "TW_S0")
    assert base_stock["periods"] == [63]
    assert base_stock["rs"] == 1
    low_stock = next(item for item in result["low_comparisons"]["TW"]["securities"] if item["symbol"] == "TW_S0")
    assert low_stock["reason_codes"] == ["insufficient_listing_history"]


def test_disabled_nested_low_data_is_not_a_new_requirement(case_factory):
    snapshot, _, _ = case_factory()
    assert preview(snapshot, lows={"TW": "ignored while disabled"}) == preview(snapshot)


def test_research_warnings_are_visible_at_top_level(payload_factory):
    payload = payload_factory(histories=(253, 253), markets=("TW",))
    payload.update(schema_version="2", price_basis="provider-close-unverified-v1", is_demo=False)
    for market in payload["markets"]:
        for instrument in market["universe"]:
            instrument["history_start"] = None
        for series in market["series"]:
            series["price_basis"] = payload["price_basis"]
    result = preview(parse_snapshot(payload))
    assert result["mode"] == "local_research"
    assert result["research_warnings"] == result["base_report"]["research_warnings"]
    assert "provider_price_adjustments_unverified" in result["research_warnings"]


@pytest.mark.parametrize("argument,value", [
    ("swing_rules", []), ("swing_rules", {"CN": None}), ("swing_rules", {"TW": {}}),
    ("lows", []), ("lows", {"CN": {}}),
])
def test_invalid_maps_rules_and_unknown_markets_fail_safely(case_factory, argument, value):
    snapshot, _, _ = case_factory()
    with pytest.raises(SwingConfigurationError):
        preview(snapshot, **{argument: value})


def test_enabled_low_mapping_is_validated_by_comparison(case_factory):
    snapshot, rules, _ = case_factory()
    with pytest.raises(SwingConfigurationError):
        preview(snapshot, swing_rules=rules, lows={"TW": []})


def test_bad_rule_parameters_are_not_replaced_with_defaults(case_factory):
    snapshot, rules, lows = case_factory()
    rules["TW"] = replace(rules["TW"], left=True)
    with pytest.raises(SwingConfigurationError):
        preview(snapshot, swing_rules=rules, lows=lows)


def test_snapshot_type_is_validated_before_calculation():
    with pytest.raises(SwingConfigurationError):
        preview({})


def test_preview_is_deterministic_json_and_does_not_mutate_inputs(case_factory):
    snapshot, rules, lows = case_factory(markets=("US", "TW"))
    before_rules, before_lows = deepcopy(rules), deepcopy(lows)
    before_base = report_to_dict(screen(snapshot))
    first = preview(snapshot, swing_rules=rules, lows=lows)
    assert first == preview(snapshot, swing_rules=rules, lows=lows)
    assert rules == before_rules and lows == before_lows
    assert report_to_dict(screen(snapshot)) == before_base
    assert [market["market"] for market in first["markets"]] == ["TW", "US"]
    json.dumps(first, allow_nan=False)
    with pytest.raises(FrozenInstanceError):
        rules["TW"].left = 3
