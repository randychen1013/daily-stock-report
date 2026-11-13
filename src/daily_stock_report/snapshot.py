"""Strict parsing of a declared, point-in-time offline market snapshot."""

import json
import re
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

from .models import (
    Bar, Filters, Instrument, Market, PriceSeries, Session, Snapshot,
    SnapshotValidationError, ValidationIssue,
)

SCHEMA = "1"
RESEARCH_SCHEMA = "2"
# Schema 3 separates a validated price convention from listing-date evidence.
# Observation bounds never certify provider coverage or invent an IPO date.
OBSERVED_SCHEMA = "3"
# Schema 4 can retain unresolved short/empty observation histories. Scoring
# must distinguish these from a verified IPO with genuinely partial history.
UNRESOLVED_SCHEMA = "4"
RULE = "partial-rs-v1"
BASIS = "split-adjusted-price-v1"
RESEARCH_BASIS = "provider-close-unverified-v1"


def _fail(code, path, message):
    raise SnapshotValidationError((ValidationIssue(code, path, message),))


def _object(value, keys, path):
    if not isinstance(value, Mapping) or any(not isinstance(k, str) for k in value):
        _fail("invalid_type", path, "Expected an object with string keys")
    unknown = sorted(set(value) - set(keys))
    if unknown:
        _fail("unknown_field", f"{path}.{unknown[0]}", "Unknown field")
    missing = sorted(set(keys) - set(value))
    if missing:
        _fail("invalid_value", f"{path}.{missing[0]}", "Required field is missing")
    return value


def _list(value, path):
    if not isinstance(value, list):
        _fail("invalid_type", path, "Expected a list")
    return value


def _string(value, path):
    if not isinstance(value, str):
        _fail("invalid_type", path, "Expected a string")
    if not value or value.strip() != value:
        _fail("invalid_value", path, "Expected a nonempty string without outer whitespace")
    return value


def _choice(value, allowed, path, code="invalid_value"):
    _string(value, path)
    if value not in allowed:
        _fail(code, path, "Unsupported value")
    return value


def _date(value, path):
    _string(value, path)
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        _fail("invalid_value", path, "Expected an ISO calendar date")


def _timestamp(value, path):
    _string(value, path)
    try:
        result = datetime.fromisoformat(value)
        if result.tzinfo is None or result.utcoffset() is None:
            raise ValueError
        return result
    except ValueError:
        _fail("invalid_value", path, "Expected a timestamp with UTC offset")


def _price(value, path):
    if not isinstance(value, str):
        _fail("invalid_type", path, "Price must be a decimal string")
    if len(value) > 128 or not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", value):
        _fail("invalid_value", path, "Expected a finite positive decimal price")
    try:
        number = Decimal(value)
        if not number.is_finite() or number <= 0:
            raise ValueError
        if len(number.as_tuple().digits) > 40 or not -100 <= number.adjusted() <= 100:
            _fail("invalid_value", path, "Price exceeds supported precision or magnitude")
        return Fraction(number)
    except (InvalidOperation, ValueError, OverflowError):
        _fail("invalid_value", path, "Expected a finite positive decimal price")


def _filters(value, path):
    obj = _object(value, ("rs_threshold", "rs_operator", "sma_enabled", "rs_line_mode"), path)
    threshold = obj["rs_threshold"]
    if threshold is not None:
        if type(threshold) is not int:
            _fail("invalid_type", path + ".rs_threshold", "Threshold must be an integer or null")
        if not 1 <= threshold <= 99:
            _fail("invalid_value", path + ".rs_threshold", "Threshold must be between 1 and 99")
    operator = _choice(obj["rs_operator"], (">", ">="), path + ".rs_operator")
    if type(obj["sma_enabled"]) is not bool:
        _fail("invalid_type", path + ".sma_enabled", "Expected a boolean")
    mode = obj["rs_line_mode"]
    if mode is not None:
        _choice(mode, ("at_high", "breakout"), path + ".rs_line_mode")
    return Filters(threshold, operator, obj["sma_enabled"], mode)


def _market(value, path, cutoff, basis, rule, schema):
    obj = _object(value, ("market", "as_of", "calendar_id", "calendar_version", "universe_id",
                         "universe_version", "sessions", "universe", "series", "benchmark", "filters"), path)
    name = _choice(obj["market"], ("TW", "US"), path + ".market", "unsupported_configuration")
    as_of = _date(obj["as_of"], path + ".as_of")
    identifiers = {key: _string(obj[key], path + "." + key)
                   for key in ("calendar_id", "calendar_version", "universe_id", "universe_version")}
    sessions = []
    for i, item in enumerate(_list(obj["sessions"], path + ".sessions")):
        p = f"{path}.sessions[{i}]"
        row = _object(item, ("date", "closed_at"), p)
        day = _date(row["date"], p + ".date")
        closed = _timestamp(row["closed_at"], p + ".closed_at")
        if sessions and day <= sessions[-1].date:
            _fail("duplicate" if day == sessions[-1].date else "invalid_value", p + ".date", "Sessions must be unique and increasing")
        if closed > cutoff:
            _fail("cutoff_violation", p + ".closed_at", "Session is not closed at cutoff")
        sessions.append(Session(day, closed))
    if not sessions or sessions[-1].date != as_of:
        _fail("invalid_value", path + ".as_of", "As-of must equal the final declared session")
    calendar = {s.date: s for s in sessions}
    universe = {}
    for i, item in enumerate(_list(obj["universe"], path + ".universe")):
        p = f"{path}.universe[{i}]"
        keys = ("symbol", "kind", "listed_on")
        observed = schema in (RESEARCH_SCHEMA, OBSERVED_SCHEMA, UNRESOLVED_SCHEMA)
        row = _object(item, keys + (("history_start",) if observed else ()), p)
        symbol = _string(row["symbol"], p + ".symbol")
        kind = _choice(row["kind"], ("common_stock", "adr", "reit", "etf", "index"), p + ".kind", "unsupported_configuration")
        listed = (None if observed and row["listed_on"] is None
                  else _date(row["listed_on"], p + ".listed_on"))
        history_start = (None if row.get("history_start") is None
                         else _date(row["history_start"], p + ".history_start"))
        if symbol in universe:
            _fail("duplicate", p + ".symbol", "Duplicate instrument")
        if name == "TW" and kind in ("adr", "reit"):
            _fail("unsupported_configuration", p + ".kind", "Asset type is not supported in this market")
        if history_start is not None:
            if history_start not in calendar or (listed is not None and history_start < listed):
                _fail("invalid_reference", p + ".history_start", "Observation start must be a declared post-listing session")
        lower_bound = observed and (listed is None or listed < sessions[0].date)
        if lower_bound:
            if schema != UNRESOLVED_SCHEMA and (
                    history_start is None or sum(s.date >= history_start for s in sessions) < 253):
                _fail("unsupported_configuration", p + ".history_start",
                      "Unknown or pre-calendar listing requires at least 253 observed market sessions")
        elif listed not in calendar:
            _fail("invalid_reference", p + ".listed_on", "Listing date must be a declared market session")
        universe[symbol] = Instrument(symbol, kind, listed, history_start)
    benchmark = obj["benchmark"]
    if benchmark is not None:
        _string(benchmark, path + ".benchmark")
        if benchmark not in universe:
            _fail("invalid_reference", path + ".benchmark", "Benchmark must be in this market universe")
    filters = _filters(obj["filters"], path + ".filters")
    if filters.rs_line_mode is not None and benchmark is None:
        _fail("unsupported_configuration", path + ".benchmark", "RS line needs an explicit benchmark")
    series = {}
    for i, item in enumerate(_list(obj["series"], path + ".series")):
        p = f"{path}.series[{i}]"
        row = _object(item, ("symbol", "price_basis", "bars"), p)
        symbol = _string(row["symbol"], p + ".symbol")
        if symbol not in universe:
            _fail("invalid_reference", p + ".symbol", "Series is outside declared universe")
        if symbol in series:
            _fail("duplicate", p + ".symbol", "Duplicate price series")
        series_basis = _choice(row["price_basis"], (basis,), p + ".price_basis", "unsupported_configuration")
        bars = []
        for j, raw_bar in enumerate(_list(row["bars"], p + ".bars")):
            b = f"{p}.bars[{j}]"
            bar = _object(raw_bar, ("date", "close", "available_at"), b)
            day = _date(bar["date"], b + ".date")
            available = _timestamp(bar["available_at"], b + ".available_at")
            close = _price(bar["close"], b + ".close")
            instrument = universe[symbol]
            start = (instrument.history_start if instrument.listed_on is None
                     or instrument.listed_on < sessions[0].date else instrument.listed_on)
            if day not in calendar or start is None or day < start:
                _fail("invalid_reference", b + ".date", "Price must belong to a post-listing market session")
            if bars and day <= bars[-1].date:
                _fail("duplicate" if day == bars[-1].date else "invalid_value", b + ".date", "Bars must be unique and increasing")
            if not calendar[day].closed_at <= available <= cutoff:
                _fail("cutoff_violation", b + ".available_at", "Price must be available between close and cutoff")
            bars.append(Bar(day, close, available))
        series[symbol] = PriceSeries(symbol, series_basis, tuple(bars))
    return Market(name, as_of, **identifiers, sessions=tuple(sessions),
                  universe=tuple(universe[k] for k in sorted(universe)),
                  series=tuple(series[k] for k in sorted(series)), benchmark=benchmark,
                  filters=filters, cutoff=cutoff, price_basis=basis, rule_version=rule)


def parse_snapshot(mapping: Mapping[str, object]) -> Snapshot:
    obj = _object(mapping, ("schema_version", "snapshot_id", "is_demo", "price_basis",
                            "rule_version", "cutoff", "markets"), "$")
    schema = _choice(obj["schema_version"], (SCHEMA, RESEARCH_SCHEMA, OBSERVED_SCHEMA, UNRESOLVED_SCHEMA),
                     "$.schema_version", "unsupported_version")
    rule = _choice(obj["rule_version"], (RULE,), "$.rule_version", "unsupported_version")
    if schema == RESEARCH_SCHEMA and obj["price_basis"] == BASIS:
        _fail("unsupported_version", "$.schema_version", "Research schema requires its explicit unverified price basis")
    basis = _choice(obj["price_basis"], (RESEARCH_BASIS if schema == RESEARCH_SCHEMA else BASIS,),
                    "$.price_basis", "unsupported_version")
    identifier = _string(obj["snapshot_id"], "$.snapshot_id")
    if type(obj["is_demo"]) is not bool:
        _fail("invalid_type", "$.is_demo", "Expected a boolean")
    cutoff = _timestamp(obj["cutoff"], "$.cutoff")
    markets = tuple(_market(value, f"markets[{i}]", cutoff, basis, rule, schema)
                    for i, value in enumerate(_list(obj["markets"], "$.markets")))
    if not 1 <= len(markets) <= 2:
        _fail("invalid_value", "$.markets", "Expected one or two markets")
    if len({m.market for m in markets}) != len(markets):
        _fail("duplicate", "$.markets", "Duplicate market")
    return Snapshot(schema, identifier, obj["is_demo"], basis, rule, cutoff,
                    tuple(sorted(markets, key=lambda m: m.market)))


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _fail("duplicate", "$", "Duplicate JSON object key")
        result[key] = value
    return result


def load_snapshot(path: str | Path) -> Snapshot:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        _fail("io_error", "$", "Cannot read snapshot file")
    except UnicodeError:
        _fail("invalid_json", "$", "Snapshot is not valid UTF-8")
    try:
        obj = json.loads(text, object_pairs_hook=_pairs,
                         parse_constant=lambda _: _fail("invalid_json", "$", "Nonstandard JSON constant"))
    except json.JSONDecodeError:
        _fail("invalid_json", "$", "Snapshot is not valid JSON")
    return parse_snapshot(obj)
