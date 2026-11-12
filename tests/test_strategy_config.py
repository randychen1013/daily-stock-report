"""Saved settings stay small, explicit, private-field-free and reproducible."""

from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from types import MappingProxyType

import pytest

from daily_stock_report.models import ValidationIssue
from daily_stock_report.strategy_config import (
    SettingsValidationError, default_settings, settings_digest, validate_settings,
)


@pytest.fixture
def config():
    return {
        "schema_version": "1",
        "markets": {
            "TW": {"benchmark": "TW_INDEX", "filters": {"rs_threshold": 80, "rs_operator": ">",
                    "sma_enabled": True, "rs_line_mode": None}, "swing": None},
            "US": {"benchmark": "US_INDEX", "filters": {"rs_threshold": 80, "rs_operator": ">",
                    "sma_enabled": True, "rs_line_mode": None}, "swing": None},
        },
    }


def full_swing():
    return {"benchmark": "QQQ", "first": "2026-07-29", "second": "2026-11-05",
            "left": 2, "right": 2, "radius": 3}


def replace_value(config, path, value):
    selected = config
    for key in path[:-1]:
        selected = selected[key]
    selected[path[-1]] = value


def test_default_settings_are_explicit_and_do_not_share_mutable_state(config):
    first, second = default_settings(), default_settings()
    assert first == config == second
    first["markets"]["TW"]["filters"]["rs_threshold"] = 90
    assert second == config


def test_validation_copies_nested_settings_without_mutating_the_input(config):
    config["markets"]["US"]["swing"] = full_swing()
    original = deepcopy(config)
    validated = validate_settings(config)
    assert validated == original
    assert config == original
    validated["markets"]["US"]["swing"]["radius"] = 2
    validated["markets"]["TW"]["filters"]["rs_threshold"] = 99
    assert config == original


def test_readonly_mappings_are_accepted_but_output_is_plain_json(config):
    config["markets"]["TW"]["filters"] = MappingProxyType(config["markets"]["TW"]["filters"])
    result = validate_settings(MappingProxyType(config))
    assert type(result) is dict
    assert type(result["markets"]["TW"]["filters"]) is dict
    assert json.loads(json.dumps(result)) == result


def test_supported_disabled_filters_and_benchmarks_remain_explicit(config):
    config["markets"]["TW"]["benchmark"] = "^TWII"
    config["markets"]["TW"]["filters"].update(rs_threshold=None, sma_enabled=False, rs_line_mode="breakout")
    config["markets"]["US"]["benchmark"] = "^GSPC"
    config["markets"]["US"]["filters"].update(rs_threshold=1, rs_operator=">=", rs_line_mode="at_high")
    assert validate_settings(config) == config


def test_explicit_swing_boundaries_and_calendar_independence(config):
    swing = full_swing()
    swing.update(first="2024-02-29", second="2030-01-01", left=1, right=20, radius=0)
    config["markets"]["US"]["swing"] = swing
    assert validate_settings(config) == config


@pytest.mark.parametrize("path,value", [
    (("schema_version",), "2"), (("schema_version",), True),
    (("markets", "TW", "filters", "rs_threshold"), True),
    (("markets", "TW", "filters", "rs_threshold"), Decimal("80")),
    (("markets", "TW", "filters", "rs_threshold"), 0),
    (("markets", "TW", "filters", "rs_threshold"), 100),
    (("markets", "TW", "filters", "rs_threshold"), 80.0),
    (("markets", "TW", "filters", "rs_threshold"), "80"),
    (("markets", "TW", "filters", "rs_operator"), "<"),
    (("markets", "TW", "filters", "rs_operator"), []),
    (("markets", "TW", "filters", "sma_enabled"), 1),
    (("markets", "TW", "filters", "sma_enabled"), None),
    (("markets", "TW", "filters", "rs_line_mode"), "high"),
    (("markets", "TW", "filters", "rs_line_mode"), True),
    (("markets", "TW", "benchmark"), " QQQ"),
    (("markets", "TW", "benchmark"), "QQQ "),
    (("markets", "TW", "benchmark"), "QQQ\n"),
    (("markets", "TW", "benchmark"), "a" * 33),
    (("markets", "TW", "benchmark"), ""),
    (("markets", "TW", "benchmark"), "QQQ;code"),
    (("markets", "TW", "benchmark"), None),
])
def test_invalid_filter_or_identity_values_are_structured_errors(config, path, value):
    replace_value(config, path, value)
    with pytest.raises(SettingsValidationError) as caught:
        validate_settings(config)
    assert caught.value.issues
    assert all(isinstance(issue, ValidationIssue) for issue in caught.value.issues)


@pytest.mark.parametrize("key,value", [
    ("first", "20260729"), ("first", "2026-02-29"), ("first", "2026-7-29"),
    ("first", "2026-11-05"), ("first", "2026-11-06"), ("first", None),
    ("second", "not-a-date"), ("left", 0), ("left", 21), ("left", True),
    ("right", 0), ("right", 21), ("right", "2"),
    ("radius", -1), ("radius", 21), ("radius", False), ("radius", 2.0),
    ("benchmark", "https://example.invalid"),
])
def test_invalid_swing_configuration_is_not_silently_defaulted(config, key, value):
    config["markets"]["US"]["swing"] = full_swing()
    config["markets"]["US"]["swing"][key] = value
    with pytest.raises(SettingsValidationError):
        validate_settings(config)


@pytest.mark.parametrize("path", [(), ("markets",), ("markets", "TW"),
                                   ("markets", "TW", "filters"), ("markets", "US", "swing")])
def test_unknown_fields_cannot_hide_credentials_or_code_and_are_not_echoed(config, path):
    config["markets"]["US"]["swing"] = full_swing()
    selected = config
    for key in path:
        selected = selected[key]
    selected["credential-SECRET-SENTINEL"] = "SECRET-SENTINEL /private/local/file"
    with pytest.raises(SettingsValidationError) as caught:
        validate_settings(config)
    assert caught.value.issues[0].code == "unknown_field"
    assert "SECRET-SENTINEL" not in str(caught.value)
    assert "/private/local/file" not in str(caught.value)


@pytest.mark.parametrize("path,key", [((), "schema_version"), (("markets",), "TW"),
    (("markets", "US"), "benchmark"), (("markets", "US", "filters"), "rs_threshold"),
    (("markets", "US", "swing"), "radius")])
def test_partial_settings_are_rejected_instead_of_filling_defaults(config, path, key):
    config["markets"]["US"]["swing"] = full_swing()
    selected = config
    for part in path:
        selected = selected[part]
    del selected[key]
    with pytest.raises(SettingsValidationError):
        validate_settings(config)


@pytest.mark.parametrize("value", [None, True, [], "settings", 1])
def test_nonobject_input_is_a_safe_validation_error(value):
    with pytest.raises(SettingsValidationError):
        validate_settings(value)


def test_nonstring_keys_do_not_escape_as_sorting_or_type_errors(config):
    config[1] = "untrusted"
    with pytest.raises(SettingsValidationError) as caught:
        validate_settings(config)
    assert caught.value.issues[0].code == "invalid_type"


def test_nested_containers_must_be_objects(config):
    config["markets"]["TW"]["filters"] = []
    with pytest.raises(SettingsValidationError):
        validate_settings(config)
    config["markets"]["TW"]["filters"] = default_settings()["markets"]["TW"]["filters"]
    config["markets"]["US"]["swing"] = "natural language code"
    with pytest.raises(SettingsValidationError):
        validate_settings(config)


def test_digest_is_canonical_for_key_order_and_changes_with_a_setting(config):
    reordered = {"markets": {name: config["markets"][name] for name in ("US", "TW")}, "schema_version": "1"}
    expected = sha256(json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    assert settings_digest(config) == settings_digest(reordered) == expected
    original = deepcopy(config)
    config["markets"]["TW"]["filters"]["rs_threshold"] = 90
    assert settings_digest(config) != settings_digest(original)
    assert validate_settings(original) == default_settings()


def test_invalid_settings_cannot_receive_a_digest(config):
    config["markets"]["US"]["filters"]["token"] = "private"
    with pytest.raises(SettingsValidationError):
        settings_digest(config)
