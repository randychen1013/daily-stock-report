"""Given an offline snapshot, reject invalid structure without repairing data."""

from copy import deepcopy
from dataclasses import FrozenInstanceError
from datetime import date, datetime, timezone
from fractions import Fraction
import json

import pytest

from daily_stock_report.models import SnapshotValidationError
from daily_stock_report.snapshot import load_snapshot, parse_snapshot


def assert_rejected(payload, code, path_fragment=None):
    with pytest.raises(SnapshotValidationError) as caught:
        parse_snapshot(payload)
    matching = [issue for issue in caught.value.issues if issue.code == code]
    assert matching, caught.value.issues
    if path_fragment is not None:
        assert any(path_fragment in issue.path for issue in matching)
    return caught.value


def test_valid_snapshot_is_immutable_exact_and_does_not_change_input(payload_factory):
    payload = payload_factory()
    before = deepcopy(payload)
    snapshot = parse_snapshot(payload)

    assert payload == before
    assert snapshot.cutoff == datetime(2026, 11, 11, 23, tzinfo=timezone.utc)
    assert isinstance(snapshot.markets, tuple)
    market = snapshot.markets[0]
    assert market.market == "TW"
    assert market.as_of == date(2026, 11, 11)
    assert market.history("TW_S0") == 64
    assert market.history("TW_S3") == 253
    assert market.prices("TW_S3")[market.as_of] == Fraction(663)
    assert isinstance(market.series[0].bars, tuple)
    with pytest.raises(FrozenInstanceError):
        snapshot.snapshot_id = "changed"


def test_aware_cutoff_offsets_are_compared_as_instants(payload_factory):
    payload = payload_factory(markets=("TW",))
    payload["cutoff"] = "2026-11-12T07:00:00+08:00"
    snapshot = parse_snapshot(payload)
    assert snapshot.cutoff == datetime(2026, 11, 11, 23, tzinfo=timezone.utc)


@pytest.mark.parametrize("location", ["root", "market", "session", "instrument", "series", "bar", "filters"])
def test_unknown_keys_are_rejected_at_every_level(payload_factory, location):
    payload = payload_factory(markets=("TW",))
    market = payload["markets"][0]
    target = {
        "root": payload,
        "market": market,
        "session": market["sessions"][0],
        "instrument": market["universe"][0],
        "series": market["series"][0],
        "bar": market["series"][0]["bars"][0],
        "filters": market["filters"],
    }[location]
    target["unimplemented_feature"] = True
    assert_rejected(payload, "unknown_field", "unimplemented_feature")


@pytest.mark.parametrize("missing", ["schema_version", "snapshot_id", "is_demo", "price_basis", "rule_version", "cutoff", "markets"])
def test_required_root_fields_are_not_defaulted(payload_factory, missing):
    payload = payload_factory(markets=("TW",))
    del payload[missing]
    with pytest.raises(SnapshotValidationError) as caught:
        parse_snapshot(payload)
    assert any(missing in issue.path for issue in caught.value.issues)


@pytest.mark.parametrize("payload", [None, [], "{}", 1, True])
def test_root_must_be_an_object(payload):
    assert_rejected(payload, "invalid_type")


@pytest.mark.parametrize("field,value", [
    ("schema_version", "2"),
    ("rule_version", "official-ibd"),
    ("price_basis", "total-return-v1"),
])
def test_unknown_versions_are_not_interpreted_as_supported(payload_factory, field, value):
    payload = payload_factory(markets=("TW",))
    payload[field] = value
    assert_rejected(payload, "unsupported_version", field)


@pytest.mark.parametrize("field,value", [("schema_version", 1), ("is_demo", 1), ("is_demo", "true")])
def test_root_fields_have_strict_types(payload_factory, field, value):
    payload = payload_factory(markets=("TW",))
    payload[field] = value
    assert_rejected(payload, "invalid_type", field)


@pytest.mark.parametrize("value", ["", " leading", "trailing ", "\t"])
def test_identifiers_are_nonempty_without_surrounding_whitespace(payload_factory, value):
    payload = payload_factory(markets=("TW",))
    payload["snapshot_id"] = value
    assert_rejected(payload, "invalid_value", "snapshot_id")


@pytest.mark.parametrize("value", [True, False, 85.0, "85"])
def test_rs_threshold_is_an_integer_and_not_a_boolean(payload_factory, value):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["filters"]["rs_threshold"] = value
    assert_rejected(payload, "invalid_type", "rs_threshold")


@pytest.mark.parametrize("value", [0, 100, -1])
def test_rs_threshold_is_within_one_to_ninety_nine(payload_factory, value):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["filters"]["rs_threshold"] = value
    assert_rejected(payload, "invalid_value", "rs_threshold")


@pytest.mark.parametrize("field,value", [
    ("rs_operator", "<"), ("rs_line_mode", "near_high"), ("sma_enabled", 1),
])
def test_filter_values_are_validated_even_when_other_filters_are_disabled(payload_factory, field, value):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["filters"][field] = value
    expected = "invalid_type" if field == "sma_enabled" else "invalid_value"
    assert_rejected(payload, expected, field)


@pytest.mark.parametrize("value", [1, 1.5, True, None])
def test_prices_must_be_decimal_strings(payload_factory, value):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["series"][0]["bars"][0]["close"] = value
    assert_rejected(payload, "invalid_type", "close")


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "0", "0.00", "-1", "+1", "01", ".5", "1.", "1_000", " 1", "1 "])
def test_nonpositive_or_noncanonical_decimal_prices_are_rejected(payload_factory, value):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["series"][0]["bars"][0]["close"] = value
    assert_rejected(payload, "invalid_value", "close")


@pytest.mark.parametrize("value", ["1e1000000", "1e-1000000", "1" * 129, "1.23456789012345678901234567890123456789012345"])
def test_extreme_price_encodings_are_rejected_before_large_fraction_allocation(payload_factory, value):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["series"][0]["bars"][0]["close"] = value
    assert_rejected(payload, "invalid_value", "close")


@pytest.mark.parametrize("value,expected", [("1e2", Fraction(100)), ("1.25e-2", Fraction(1, 80)), ("0.125", Fraction(1, 8))])
def test_decimal_strings_are_parsed_without_binary_float_loss(payload_factory, value, expected):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["series"][0]["bars"][0]["close"] = value
    market = parse_snapshot(payload).markets[0]
    first_date = date.fromisoformat(payload["markets"][0]["series"][0]["bars"][0]["date"])
    assert market.prices("TW_S0")[first_date] == expected


@pytest.mark.parametrize("value", ["2026-1-01", "2026-02-30", "2026-11-11T00:00:00"])
def test_dates_use_valid_strict_iso_dates(payload_factory, value):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["as_of"] = value
    assert_rejected(payload, "invalid_value", "as_of")


def test_naive_cutoff_is_not_assumed_to_be_utc(payload_factory):
    payload = payload_factory(markets=("TW",))
    payload["cutoff"] = "2026-11-11T23:00:00"
    assert_rejected(payload, "invalid_value", "cutoff")


def test_session_close_after_cutoff_is_rejected(payload_factory):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["sessions"][-1]["closed_at"] = "2026-11-12T00:00:00Z"
    assert_rejected(payload, "cutoff_violation")


def test_price_availability_after_cutoff_is_rejected(payload_factory):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["series"][0]["bars"][-1]["available_at"] = "2026-11-12T00:00:00Z"
    assert_rejected(payload, "cutoff_violation", "available_at")


def test_price_cannot_be_available_before_its_session_closed(payload_factory):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["series"][0]["bars"][-1]["available_at"] = "2026-11-11T05:59:00Z"
    with pytest.raises(SnapshotValidationError):
        parse_snapshot(payload)


@pytest.mark.parametrize("collection", ["sessions", "universe", "series"])
def test_duplicate_dates_and_symbols_are_rejected(payload_factory, collection):
    payload = payload_factory(markets=("TW",))
    market = payload["markets"][0]
    market[collection].append(deepcopy(market[collection][-1]))
    assert_rejected(payload, "duplicate", collection)


def test_duplicate_bar_dates_are_rejected(payload_factory):
    payload = payload_factory(markets=("TW",))
    bars = payload["markets"][0]["series"][0]["bars"]
    bars.append(deepcopy(bars[-1]))
    assert_rejected(payload, "duplicate", "bars")


def test_duplicate_markets_are_rejected(payload_factory):
    payload = payload_factory(markets=("TW",))
    payload["markets"].append(deepcopy(payload["markets"][0]))
    assert_rejected(payload, "duplicate", "markets")


@pytest.mark.parametrize("collection", ["sessions", "bars"])
def test_dates_must_be_strictly_increasing(payload_factory, collection):
    payload = payload_factory(markets=("TW",))
    market = payload["markets"][0]
    items = market["sessions"] if collection == "sessions" else market["series"][0]["bars"]
    items[0], items[1] = items[1], items[0]
    assert_rejected(payload, "invalid_value")


def test_as_of_must_equal_final_declared_session(payload_factory):
    payload = payload_factory(markets=("TW",))
    market = payload["markets"][0]
    market["as_of"] = market["sessions"][-2]["date"]
    assert_rejected(payload, "invalid_value", "as_of")


def test_listing_date_must_exist_in_market_calendar(payload_factory):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["universe"][0]["listed_on"] = "2020-01-01"
    assert_rejected(payload, "invalid_reference", "listed_on")


def test_bar_date_must_exist_in_market_calendar(payload_factory):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["series"][0]["bars"][0]["date"] = "2020-01-01"
    assert_rejected(payload, "invalid_reference")


def test_bar_before_listing_is_rejected(payload_factory):
    payload = payload_factory(markets=("TW",))
    market = payload["markets"][0]
    market["series"][0]["bars"].insert(0, deepcopy(market["series"][-1]["bars"][0]))
    with pytest.raises(SnapshotValidationError):
        parse_snapshot(payload)


def test_series_must_reference_a_declared_instrument(payload_factory):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["series"][0]["symbol"] = "NOT_DECLARED"
    assert_rejected(payload, "invalid_reference", "symbol")


def test_benchmark_must_belong_to_same_market(payload_factory):
    payload = payload_factory()
    payload["markets"][0]["benchmark"] = "US_INDEX"
    assert_rejected(payload, "invalid_reference", "benchmark")


def test_enabled_rs_line_requires_explicit_benchmark(payload_factory):
    payload = payload_factory(markets=("TW",))
    market = payload["markets"][0]
    market["benchmark"] = None
    market["filters"]["rs_line_mode"] = "at_high"
    assert_rejected(payload, "unsupported_configuration", "benchmark")


def test_mismatched_series_price_basis_is_rejected(payload_factory):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["series"][0]["price_basis"] = "total-return-v1"
    with pytest.raises(SnapshotValidationError):
        parse_snapshot(payload)


@pytest.mark.parametrize("kind", ["adr", "reit"])
def test_taiwan_unsupported_asset_configuration_is_rejected(payload_factory, kind):
    payload = payload_factory(markets=("TW",))
    payload["markets"][0]["universe"][0]["kind"] = kind
    assert_rejected(payload, "unsupported_configuration", "kind")


@pytest.mark.parametrize("kind", ["adr", "reit"])
def test_us_adr_and_reit_are_supported(payload_factory, kind):
    payload = payload_factory(markets=("US",))
    payload["markets"][0]["universe"][0]["kind"] = kind
    assert parse_snapshot(payload).markets[0].instrument("US_S0").kind == kind


def test_empty_universe_is_valid_without_benchmark(payload_factory):
    payload = payload_factory(markets=("TW",))
    market = payload["markets"][0]
    market["universe"] = []
    market["series"] = []
    market["benchmark"] = None
    assert parse_snapshot(payload).markets[0].universe == ()


@pytest.mark.parametrize("missing", ["series", "current_bar", "internal_bar"])
def test_missing_required_prices_remain_structurally_valid_for_coverage_checks(payload_factory, missing):
    payload = payload_factory(markets=("TW",))
    market = payload["markets"][0]
    if missing == "series":
        market["series"] = [series for series in market["series"] if series["symbol"] != "TW_S3"]
    elif missing == "current_bar":
        market["series"][3]["bars"].pop()
    else:
        market["series"][3]["bars"].pop(50)
    parsed = parse_snapshot(payload)
    assert parsed.markets[0].history("TW_S3") == 253


def test_load_snapshot_reads_utf8_json(payload_factory, tmp_path):
    payload = payload_factory(markets=("TW",))
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    assert load_snapshot(path) == parse_snapshot(payload)


def test_duplicate_json_keys_are_rejected_before_they_can_be_overwritten(payload_factory, tmp_path):
    raw = json.dumps(payload_factory(markets=("TW",)))
    raw = raw.replace('"snapshot_id": "test-synthetic-v1"', '"snapshot_id": "first", "snapshot_id": "second"', 1)
    path = tmp_path / "duplicate.json"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(SnapshotValidationError) as caught:
        load_snapshot(path)
    assert any(issue.code == "duplicate" for issue in caught.value.issues)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_nonstandard_json_constants_are_rejected(tmp_path, constant):
    path = tmp_path / "constant.json"
    path.write_text('{"value": ' + constant + "}", encoding="utf-8")
    with pytest.raises(SnapshotValidationError) as caught:
        load_snapshot(path)
    assert any(issue.code == "invalid_json" for issue in caught.value.issues)


def test_invalid_json_is_reported_as_a_public_error(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text('{"schema_version":', encoding="utf-8")
    with pytest.raises(SnapshotValidationError) as caught:
        load_snapshot(path)
    assert any(issue.code == "invalid_json" for issue in caught.value.issues)


def test_io_error_does_not_expose_private_filesystem_path(tmp_path):
    private_path = tmp_path / "private-account-state" / "missing.json"
    with pytest.raises(SnapshotValidationError) as caught:
        load_snapshot(private_path)
    assert any(issue.code == "io_error" for issue in caught.value.issues)
    assert str(private_path) not in str(caught.value)
