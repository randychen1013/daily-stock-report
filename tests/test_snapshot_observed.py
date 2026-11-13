"""Validated-price observations preserve listing evidence and missing bars."""

from copy import deepcopy
from datetime import date
from fractions import Fraction

import pytest

from daily_stock_report.models import SnapshotValidationError
from daily_stock_report.rs import score_security
from daily_stock_report.screen import report_to_dict, screen
from daily_stock_report.snapshot import load_snapshot, parse_snapshot
from daily_stock_report.verification import build_verification_export, verification_to_dict


def observed_payload(payload_factory, histories=(314, 314)):
    payload = payload_factory(histories=histories, markets=("US",))
    payload["schema_version"] = "3"
    for instrument in payload["markets"][0]["universe"]:
        instrument["history_start"] = None
    return payload


def observed_listing(payload, listed):
    market = payload["markets"][0]
    instrument = market["universe"][0]
    instrument["listed_on"] = listed
    instrument["history_start"] = market["sessions"][0]["date"]
    return instrument


def assert_rejected(payload, code, path):
    with pytest.raises(SnapshotValidationError) as caught:
        parse_snapshot(payload)
    assert any(issue.code == code and path in issue.path for issue in caught.value.issues)


@pytest.mark.parametrize("listed", [None, "1980-12-12"])
def test_observation_lower_bound_does_not_invent_or_rewrite_listing(payload_factory, listed):
    payload = observed_payload(payload_factory)
    instrument = observed_listing(payload, listed)
    before = deepcopy(payload)

    snapshot = parse_snapshot(payload)
    market = snapshot.markets[0]
    assert payload == before
    assert snapshot.schema_version == "3"
    assert snapshot.price_basis == "split-adjusted-price-v1"
    assert market.instrument("US_S0").listed_on == (None if listed is None else date.fromisoformat(listed))
    assert market.instrument("US_S0").history_start == date.fromisoformat(instrument["history_start"])
    assert market.history("US_S0") == 314
    assert market.history_is_lower_bound("US_S0") is True

    score = score_security(market, "US_S0")
    assert score.score_status == "computed"
    assert score.periods == (63, 126, 189, 252)
    assert score.weights == (Fraction(2, 5), Fraction(1, 5), Fraction(1, 5), Fraction(1, 5))
    export = verification_to_dict(build_verification_export(snapshot))
    assert export["schema_version"] == "3"
    assert export["price_basis"] == "split-adjusted-price-v1"
    assert export["scope"] == "declared_snapshot_universe"
    assert "full_market_verified" not in export
    assert export["markets"][0]["ranking_status"] == "ranked"
    row = export["markets"][0]["rows"][0]
    assert row["rs_line_checked_sessions"] == 63


@pytest.mark.parametrize("listed", [None, "1980-12-12"])
@pytest.mark.parametrize("history,accepted", [(252, False), (253, True)])
def test_unknown_or_precalendar_listing_needs_a_full_year_lower_bound(
    payload_factory, listed, history, accepted,
):
    payload = observed_payload(payload_factory, (253, 253))
    instrument = observed_listing(payload, listed)
    market_payload = payload["markets"][0]
    instrument["history_start"] = market_payload["sessions"][-history]["date"]
    market_payload["series"][0]["bars"] = market_payload["series"][0]["bars"][-history:]
    if accepted:
        assert parse_snapshot(payload).markets[0].history("US_S0") == history
    else:
        assert_rejected(payload, "unsupported_configuration", "history_start")


@pytest.mark.parametrize("listed", [None, "1980-12-12"])
def test_lower_bound_requires_an_explicit_nonnull_observation_start(payload_factory, listed):
    payload = observed_payload(payload_factory)
    payload["markets"][0]["universe"][0]["listed_on"] = listed
    assert_rejected(payload, "unsupported_configuration", "history_start")


@pytest.mark.parametrize("start", ["2020-01-01", "2030-01-01", "2026-11-08"])
def test_observation_start_must_be_a_declared_session(payload_factory, start):
    payload = observed_payload(payload_factory)
    instrument = observed_listing(payload, None)
    instrument["history_start"] = start
    assert_rejected(payload, "invalid_reference", "history_start")


@pytest.mark.parametrize("listed", ["2026-11-08", "2030-01-01"])
def test_known_listing_within_range_or_in_future_cannot_be_assumed_a_session(payload_factory, listed):
    payload = observed_payload(payload_factory)
    payload["markets"][0]["universe"][0]["listed_on"] = listed
    assert_rejected(payload, "invalid_reference", "listed_on")


def test_bars_before_observation_start_are_rejected_for_lower_bound_history(payload_factory):
    payload = observed_payload(payload_factory)
    instrument = observed_listing(payload, "1980-12-12")
    instrument["history_start"] = payload["markets"][0]["sessions"][1]["date"]
    assert_rejected(payload, "invalid_reference", "bars[0].date")


@pytest.mark.parametrize("missing", ["series", "current", "internal"])
def test_missing_prices_are_not_recast_as_short_listing_history(payload_factory, missing):
    payload = observed_payload(payload_factory)
    observed_listing(payload, "1980-12-12")
    market_payload = payload["markets"][0]
    if missing == "series":
        del market_payload["series"][0]
    elif missing == "current":
        market_payload["series"][0]["bars"].pop()
    else:
        market_payload["series"][0]["bars"].pop(-20)
    snapshot = parse_snapshot(payload)
    market = snapshot.markets[0]
    assert market.history("US_S0") == 314
    assert score_security(market, "US_S0").score_status == "source_incomplete"
    export = build_verification_export(snapshot)
    assert export.markets[0].ranking_status == "blocked_incomplete"
    assert all(row.pr is None for row in export.markets[0].rows)


@pytest.mark.parametrize("history,periods", [(1, ()), (63, ()), (64, (63,)), (127, (63, 126))])
def test_known_recent_listing_keeps_partial_history_ranking(payload_factory, history, periods):
    payload = observed_payload(payload_factory, (history, 314))
    market = parse_snapshot(payload).markets[0]
    assert market.history("US_S0") == history
    assert market.history_is_lower_bound("US_S0") is False
    score = score_security(market, "US_S0")
    assert score.periods == periods
    assert score.score_status == ("computed" if periods else "insufficient_history")


def test_observation_start_cannot_hide_gaps_after_known_recent_listing(payload_factory):
    payload = observed_payload(payload_factory, (127, 314))
    market_payload = payload["markets"][0]
    market_payload["universe"][0]["history_start"] = market_payload["sessions"][-64]["date"]
    market_payload["series"][0]["bars"] = market_payload["series"][0]["bars"][-64:]
    market = parse_snapshot(payload).markets[0]
    assert market.history("US_S0") == 127
    assert score_security(market, "US_S0").score_status == "source_incomplete"


def test_observation_cannot_begin_before_known_recent_listing(payload_factory):
    payload = observed_payload(payload_factory, (127, 314))
    market_payload = payload["markets"][0]
    market_payload["universe"][0]["history_start"] = market_payload["sessions"][0]["date"]
    assert_rejected(payload, "invalid_reference", "history_start")


def test_observation_field_is_required_and_explicitly_nullable(payload_factory):
    payload = observed_payload(payload_factory)
    del payload["markets"][0]["universe"][0]["history_start"]
    assert_rejected(payload, "invalid_value", "history_start")


@pytest.mark.parametrize("basis", ["provider-close-unverified-v1", "total-return-v1"])
def test_observed_schema_cannot_silently_upgrade_an_unverified_or_total_return_basis(payload_factory, basis):
    payload = observed_payload(payload_factory)
    payload["price_basis"] = basis
    assert_rejected(payload, "unsupported_version", "price_basis")


def test_observed_schema_does_not_relax_individual_series_basis(payload_factory):
    payload = observed_payload(payload_factory)
    payload["markets"][0]["series"][0]["price_basis"] = "provider-close-unverified-v1"
    assert_rejected(payload, "unsupported_configuration", "price_basis")


def test_observed_snapshot_roundtrips_through_json_loader(payload_factory, tmp_path):
    import json

    payload = observed_payload(payload_factory)
    observed_listing(payload, "1980-12-12")
    destination = tmp_path / "observed.json"
    destination.write_text(json.dumps(payload))
    assert load_snapshot(destination) == parse_snapshot(payload)


@pytest.mark.parametrize("listed", [None, "1980-12-12"])
def test_screen_serialization_preserves_observation_evidence_without_research_labels(payload_factory, listed):
    payload = observed_payload(payload_factory)
    instrument = observed_listing(payload, listed)
    report = report_to_dict(screen(parse_snapshot(payload)))
    assert report["schema_version"] == "3"
    assert report["mode"] == "offline_validation"
    assert report["scope"] == "declared_snapshot_universe"
    assert report["price_basis"] == "split-adjusted-price-v1"
    assert "research_warnings" not in report
    assert "full_market_verified" not in report
    securities = {row["symbol"]: row for row in report["markets"][0]["securities"]}
    observed = securities["US_S0"]
    assert observed["listed_on"] == listed
    assert observed["history_start"] == instrument["history_start"]
    assert observed["history_sessions_is_lower_bound"] is True
    assert observed["history_sessions"] == 314
    assert observed["periods"] == [63, 126, 189, 252]
    assert observed["score_status"] == "computed"
    known = securities["US_S1"]
    assert known["history_start"] is None
    assert known["history_sessions_is_lower_bound"] is False
