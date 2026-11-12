"""Strict, versioned public strategy settings without credentials or code.

Calendar availability and provider adjustment semantics are checked when a
snapshot is evaluated, not inferred by this persistence contract.
"""

from collections.abc import Mapping
from datetime import date
from hashlib import sha256
import json
import re

from .models import ValidationIssue


class SettingsValidationError(ValueError):
    """Safe issues using only known schema paths, never untrusted field values."""

    def __init__(self, issues: tuple[ValidationIssue, ...]):
        self.issues = tuple(sorted(issues, key=lambda issue: (issue.path, issue.code, issue.message)))
        super().__init__("; ".join(f"{issue.path}: {issue.message}" for issue in self.issues))


def _fail(code, path, message):
    raise SettingsValidationError((ValidationIssue(code, path, message),))


def _object(value, keys, path):
    if not isinstance(value, Mapping) or any(not isinstance(key, str) for key in value):
        _fail("invalid_type", path, "Expected an object with string keys.")
    names = set(value)
    if names - set(keys):
        _fail("unknown_field", path, "Unknown fields are not allowed in saved settings.")
    for key in keys:
        if key not in names:
            _fail("invalid_value", path + "." + key, "A required setting is missing.")
    return value


def _choice(value, allowed, path, code="invalid_value"):
    if not isinstance(value, str):
        _fail("invalid_type", path, "Expected a supported string value.")
    if value not in allowed:
        _fail(code, path, "Unsupported setting value.")
    return str(value)


def _symbol(value, path):
    if not isinstance(value, str):
        _fail("invalid_type", path, "A benchmark identifier must be a string.")
    if not re.fullmatch(r"[A-Za-z0-9.^=_-]{1,32}", value):
        _fail("invalid_value", path, "Use a supported benchmark identifier of 1 to 32 characters.")
    return str(value)


def _date(value, path):
    if not isinstance(value, str):
        _fail("invalid_type", path, "A low date must be a calendar-date string.")
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except ValueError:
        _fail("invalid_value", path, "Use a valid date in YYYY-MM-DD form.")


def _integer(value, minimum, maximum, path):
    if type(value) is not int:
        _fail("invalid_type", path, "Expected an integer setting.")
    if not minimum <= value <= maximum:
        _fail("invalid_value", path, "The setting is outside its supported bounds.")
    return value


def _filters(value, path):
    obj = _object(value, ("rs_threshold", "rs_operator", "sma_enabled", "rs_line_mode"), path)
    threshold = obj["rs_threshold"]
    if threshold is not None:
        threshold = _integer(threshold, 1, 99, path + ".rs_threshold")
    operator = _choice(obj["rs_operator"], (">", ">="), path + ".rs_operator")
    if type(obj["sma_enabled"]) is not bool:
        _fail("invalid_type", path + ".sma_enabled", "The moving-average switch must be a boolean.")
    mode = obj["rs_line_mode"]
    if mode is not None:
        mode = _choice(mode, ("at_high", "breakout"), path + ".rs_line_mode")
    return {"rs_threshold": threshold, "rs_operator": operator,
            "sma_enabled": obj["sma_enabled"], "rs_line_mode": mode}


def _swing(value, path):
    if value is None:
        return None
    obj = _object(value, ("benchmark", "first", "second", "left", "right", "radius"), path)
    benchmark = _symbol(obj["benchmark"], path + ".benchmark")
    first = _date(obj["first"], path + ".first")
    second = _date(obj["second"], path + ".second")
    if first >= second:
        _fail("invalid_value", path + ".second", "The second low date must follow the first low date.")
    return {"benchmark": benchmark, "first": first.isoformat(), "second": second.isoformat(),
            "left": _integer(obj["left"], 1, 20, path + ".left"),
            "right": _integer(obj["right"], 1, 20, path + ".right"),
            "radius": _integer(obj["radius"], 0, 20, path + ".radius")}


def default_settings() -> dict:
    """Return fresh demo-ready settings; swing comparison is explicitly off."""
    return {
        "schema_version": "1",
        "markets": {
            name: {"benchmark": f"{name}_INDEX", "filters": {"rs_threshold": 80,
                   "rs_operator": ">", "sma_enabled": True, "rs_line_mode": None}, "swing": None}
            for name in ("TW", "US")
        },
    }


def validate_settings(mapping: Mapping[str, object]) -> dict:
    """Validate all fields and return a new JSON-ready configuration.

    Both markets and every setting are required. No supplied configuration is
    repaired, defaulted or allowed to carry account credentials or source URLs.
    """
    obj = _object(mapping, ("schema_version", "markets"), "$")
    version = _choice(obj["schema_version"], ("1",), "$.schema_version", "unsupported_version")
    markets = _object(obj["markets"], ("TW", "US"), "$.markets")
    normalized = {}
    for name in ("TW", "US"):
        path = "$.markets." + name
        market = _object(markets[name], ("benchmark", "filters", "swing"), path)
        normalized[name] = {
            "benchmark": _symbol(market["benchmark"], path + ".benchmark"),
            "filters": _filters(market["filters"], path + ".filters"),
            "swing": _swing(market["swing"], path + ".swing"),
        }
    return {"schema_version": version, "markets": normalized}


def settings_digest(mapping: Mapping[str, object]) -> str:
    """Fingerprint canonical validated settings, independent of key order."""
    normalized = validate_settings(mapping)
    encoded = json.dumps(normalized, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()
