"""Research imports preserve provenance limits without changing schema one."""

from copy import deepcopy
from datetime import date

import pytest

from daily_stock_report.models import SnapshotValidationError
from daily_stock_report.screen import report_to_dict, screen
from daily_stock_report.snapshot import parse_snapshot


def research_payload(payload_factory, histories=(253, 253)):
    payload = payload_factory(histories=histories, markets=("TW",))
    payload.update(schema_version="2", price_basis="provider-close-unverified-v1", is_demo=False)
    market = payload["markets"][0]
    for instrument in market["universe"]:
        instrument["history_start"] = None
    for series in market["series"]:
        series["price_basis"] = payload["price_basis"]
    return payload


def mature_unknown(payload):
    instrument = payload["markets"][0]["universe"][0]
    instrument["listed_on"] = None
    instrument["history_start"] = payload["markets"][0]["sessions"][0]["date"]
    return instrument


def assert_rejected(payload, code, path):
    with pytest.raises(SnapshotValidationError) as caught:
        parse_snapshot(payload)
    assert any(issue.code == code and path in issue.path for issue in caught.value.issues)


def test_unknown_listing_uses_mature_observation_lower_bound(payload_factory):
    payload = research_payload(payload_factory)
    instrument = mature_unknown(payload)
    before = deepcopy(payload)

    snapshot = parse_snapshot(payload)
    market = snapshot.markets[0]
    assert payload == before
    assert market.instrument("TW_S0").listed_on is None
    assert market.instrument("TW_S0").history_start == date.fromisoformat(instrument["history_start"])
    assert market.history("TW_S0") == 253
    assert market.history_is_lower_bound("TW_S0") is True

    report = report_to_dict(screen(snapshot))
    security = next(item for item in report["markets"][0]["securities"] if item["symbol"] == "TW_S0")
    assert security["listed_on"] is None
    assert security["history_start"] == instrument["history_start"]
    assert security["history_sessions_is_lower_bound"] is True
    assert security["periods"] == [63, 126, 189, 252]
    assert security["short_history"] is False
    assert security["score_status"] == "computed"
    assert report["mode"] == "local_research"
    assert report["scope"] == "declared_snapshot_universe"
    assert report["research_warnings"] == [
        "sample_universe_not_marketwide", "provider_price_adjustments_unverified",
        "calendars_not_independently_verified", "retrieval_time_not_historical_availability",
    ]
    assert report == report_to_dict(screen(snapshot))


def test_unknown_listing_with_252_observed_sessions_is_not_assumed_young(payload_factory):
    payload = research_payload(payload_factory)
    instrument = mature_unknown(payload)
    instrument["history_start"] = payload["markets"][0]["sessions"][1]["date"]
    assert_rejected(payload, "unsupported_configuration", "history_start")


def test_known_precalendar_listing_uses_lower_bound_without_rewriting_ipo(payload_factory):
    payload = research_payload(payload_factory)
    instrument = mature_unknown(payload)
    instrument["listed_on"] = "1980-12-12"
    market = parse_snapshot(payload).markets[0]
    assert market.history("TW_S0") == 253
    assert market.history_is_lower_bound("TW_S0") is True
    assert market.instrument("TW_S0").listed_on == date(1980, 12, 12)


def test_verified_recent_listing_retains_partial_history_and_exact_count(payload_factory):
    payload = research_payload(payload_factory, histories=(64, 127))
    market = parse_snapshot(payload).markets[0]
    assert market.history("TW_S0") == 64
    assert market.history_is_lower_bound("TW_S0") is False
    securities = report_to_dict(screen(parse_snapshot(payload)))["markets"][0]["securities"]
    security = next(item for item in securities if item["symbol"] == "TW_S0")
    assert security["history_sessions"] == 64
    assert security["history_sessions_is_lower_bound"] is False
    assert security["periods"] == [63]


def test_later_observation_start_cannot_shorten_known_listing_history(payload_factory):
    payload = research_payload(payload_factory)
    market_payload = payload["markets"][0]
    market_payload["universe"][0]["history_start"] = market_payload["sessions"][200]["date"]
    market = parse_snapshot(payload).markets[0]
    assert market.history("TW_S0") == 253
    assert market.history_is_lower_bound("TW_S0") is False


@pytest.mark.parametrize("listed", [None, "1980-12-12"])
def test_maturity_evidence_requires_a_declared_start(payload_factory, listed):
    payload = research_payload(payload_factory)
    payload["markets"][0]["universe"][0]["listed_on"] = listed
    assert_rejected(payload, "unsupported_configuration", "history_start")


@pytest.mark.parametrize("start", ["2020-01-01", "2030-01-01"])
def test_history_start_must_be_in_calendar(payload_factory, start):
    payload = research_payload(payload_factory)
    instrument = mature_unknown(payload)
    instrument["history_start"] = start
    assert_rejected(payload, "invalid_reference", "history_start")


def test_observation_start_cannot_precede_known_listing(payload_factory):
    payload = research_payload(payload_factory, histories=(64, 127))
    payload["markets"][0]["universe"][0]["history_start"] = payload["markets"][0]["sessions"][0]["date"]
    assert_rejected(payload, "invalid_reference", "history_start")


def test_known_listing_inside_calendar_range_must_be_a_session(payload_factory):
    payload = research_payload(payload_factory)
    instrument = payload["markets"][0]["universe"][0]
    instrument["listed_on"] = "2026-11-08"
    assert_rejected(payload, "invalid_reference", "listed_on")


def test_gap_in_required_window_blocks_research_ranking(payload_factory):
    payload = research_payload(payload_factory)
    mature_unknown(payload)
    del payload["markets"][0]["series"][0]["bars"][-20]
    report = report_to_dict(screen(parse_snapshot(payload)))
    assert report["status"] == "incomplete"
    assert report["markets"][0]["ranking_status"] == "blocked_incomplete"
    assert report["markets"][0]["matched_symbols"] is None
    assert all(item["rs"] is None for item in report["markets"][0]["securities"])


def test_bars_cannot_precede_maturity_observation_start(payload_factory):
    payload = research_payload(payload_factory, histories=(254, 254))
    instrument = mature_unknown(payload)
    instrument["history_start"] = payload["markets"][0]["sessions"][1]["date"]
    assert_rejected(payload, "invalid_reference", "bars[0].date")


def test_schema_one_serialization_and_listing_contract_remain_unchanged(payload_factory):
    payload = payload_factory(markets=("TW",))
    report = report_to_dict(screen(parse_snapshot(payload)))
    assert report["mode"] == "offline_validation"
    assert "research_warnings" not in report
    assert all("history_start" not in item and "history_sessions_is_lower_bound" not in item
               for item in report["markets"][0]["securities"])
    payload["markets"][0]["universe"][0]["listed_on"] = None
    assert_rejected(payload, "invalid_type", "listed_on")


@pytest.mark.parametrize("schema,basis", [("1", "provider-close-unverified-v1"), ("2", "split-adjusted-price-v1")])
def test_price_basis_cannot_cross_schema_boundaries(payload_factory, schema, basis):
    payload = research_payload(payload_factory)
    payload.update(schema_version=schema, price_basis=basis)
    assert_rejected(payload, "unsupported_version", "$")


def test_history_start_is_a_required_explicit_nullable_field(payload_factory):
    payload = research_payload(payload_factory)
    del payload["markets"][0]["universe"][0]["history_start"]
    assert_rejected(payload, "invalid_value", "history_start")
