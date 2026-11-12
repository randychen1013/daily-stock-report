"""Verify a local acquisition and normalize an explicitly provisional sample.

No network, corporate-action inference, IPO inference or forward filling occurs.
The manifest is an integrity record, not a signed attestation of provider truth.
"""

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal, DecimalException
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from .fetch import DataSourceError, ENDPOINT, MAX_RESPONSE_BYTES, SAMPLE_REQUESTS
from ..models import Market, SnapshotValidationError
from ..snapshot import RESEARCH_BASIS, parse_snapshot


@dataclass(frozen=True)
class ResearchImport:
    snapshot: dict
    quality: dict


@dataclass(frozen=True)
class ResearchLowInput:
    market: Market
    lows: dict
    snapshot_id: str
    quality: dict


@dataclass(frozen=True)
class ResearchCandleInput:
    market: Market
    candles: dict
    snapshot_id: str
    quality: dict


def _fail(code, message):
    raise DataSourceError(code, message)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate field")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Nonfinite number")


def _read(path, limit):
    try:
        if path.is_symlink():
            _fail("unsafe_path", "Acquisition files must not be symbolic links.")
        if not path.is_file():
            _fail("storage_error", "Acquisition inputs must be regular files.")
        with path.open("rb") as handle:
            raw = handle.read(limit + 1)
        if len(raw) > limit:
            _fail("input_too_large", "An acquisition file exceeds its size limit.")
        return raw
    except OSError:
        _fail("storage_error", "Cannot read an acquisition file.")


def _json(raw):
    try:
        return json.loads(raw, parse_float=Decimal, object_pairs_hook=_pairs,
                          parse_constant=_reject_constant)
    except (ValueError, UnicodeError, DecimalException, RecursionError):
        _fail("invalid_json", "An acquisition file contains invalid JSON.")


def _day(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except (TypeError, ValueError):
        _fail("invalid_date", "Expected a canonical calendar date.")


def _stamp(value):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.utcoffset() is None:
            raise ValueError
        return stamp
    except (TypeError, ValueError):
        _fail("invalid_timestamp", "Retrieval time must include a UTC offset.")


def _close(value):
    if isinstance(value, bool) or not isinstance(value, (int, str, Decimal)):
        _fail("invalid_price", "A close must be a finite nonnegative decimal.")
    try:
        text = str(value)
        if len(text) > 128:
            raise ValueError
        number = Decimal(text)
        if not number.is_finite() or number < 0 or len(number.as_tuple().digits) > 40:
            raise ValueError
        if number and not -100 <= number.adjusted() <= 100:
            raise ValueError
        return None if number == 0 else str(number)
    except (DecimalException, ValueError):
        _fail("invalid_price", "A close exceeds the supported decimal range.")


def _verified_records(directory):
    manifest_raw = _read(directory / "manifest.json", 1024 * 1024)
    manifest = _json(manifest_raw)
    if not isinstance(manifest, dict) or any(manifest.get(k) != v for k, v in (
        ("schema_version", "1"), ("source", "FinMind"),
        ("usage", "local_noncommercial_research_only"), ("status", "complete"),
    )):
        _fail("invalid_manifest", "A complete supported research acquisition is required.")
    start, end = _day(manifest.get("requested_start")), _day(manifest.get("requested_end"))
    if start > end:
        _fail("invalid_manifest", "The acquisition date range is reversed.")
    records = manifest.get("records")
    if not isinstance(records, list) or len(records) != len(SAMPLE_REQUESTS):
        _fail("invalid_manifest", "The acquisition must contain all eleven sample requests.")
    result = {}
    for record in records:
        if not isinstance(record, dict):
            _fail("invalid_manifest", "Acquisition entries must be objects.")
        key = (record.get("dataset"), record.get("symbol"))
        if key not in SAMPLE_REQUESTS or key in result:
            _fail("invalid_manifest", "An acquisition entry is unexpected or duplicated.")
        dataset, symbol = key
        query = {"dataset": dataset, "start_date": start.isoformat(), "end_date": end.isoformat()}
        if symbol is not None:
            query["data_id"] = symbol
        filename = f"{dataset}-{quote(symbol, safe='') if symbol else 'all'}.json"
        if record.get("file") != filename:
            _fail("unsafe_path", "Acquisition entries must use their fixed local filenames.")
        if record.get("request") != query or record.get("url") != ENDPOINT + "?" + urlencode(query):
            _fail("invalid_manifest", "An acquisition request does not match the fixed source.")
        stamp = _stamp(record.get("retrieved_at"))
        raw = _read(directory / filename, MAX_RESPONSE_BYTES)
        if record.get("sha256") != sha256(raw).hexdigest():
            _fail("integrity_mismatch", "An original response differs from its recorded fingerprint.")
        envelope = _json(raw)
        if not isinstance(envelope, dict) or type(envelope.get("status")) is not int or envelope["status"] != 200:
            _fail("provider_error", "An original response did not report success.")
        rows = envelope.get("data")
        if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
            _fail("invalid_response", "An original response must contain nonempty object rows.")
        dates = [_day(row.get("date")) for row in rows]
        if len(set(dates)) != len(dates):
            _fail("duplicate_date", "An original response contains duplicate dates.")
        if any(not start <= day <= end for day in dates):
            _fail("date_out_of_range", "An original response is outside its requested date range.")
        if symbol is not None and any(row.get("stock_id") != symbol for row in rows):
            _fail("symbol_mismatch", "An original response contains an unexpected symbol.")
        expected = {"api_status": 200, "rows": len(rows),
                    "fields": sorted({key for row in rows for key in row}),
                    "first_date": min(dates).isoformat(), "last_date": max(dates).isoformat()}
        if any(record.get(k) != v for k, v in expected.items()) or type(record.get("rows")) is not int:
            _fail("metadata_mismatch", "Original response metadata differs from the acquisition record.")
        result[key] = (rows, stamp, record)
    return manifest_raw, result


def _normalize_records(manifest_raw, records, filters):
    if filters is not None and not isinstance(filters, dict):
        _fail("invalid_filters", "Filters must be a complete filter object.")
    filters = ({"rs_threshold": 80, "rs_operator": ">", "sma_enabled": True, "rs_line_mode": None}
               if filters is None else dict(filters))
    cutoff = max(stamp for _, stamp, _ in records.values()).isoformat()
    try:
        encoded_filters = json.dumps(filters, sort_keys=True, allow_nan=False).encode()
    except (TypeError, ValueError):
        _fail("invalid_filters", "Filters must contain supported JSON values.")
    fingerprint = sha256(manifest_raw + encoded_filters).hexdigest()
    snapshot = {"schema_version": "2", "snapshot_id": "finmind-research-" + fingerprint,
                "is_demo": False, "price_basis": RESEARCH_BASIS, "rule_version": "partial-rs-v1",
                "cutoff": cutoff, "markets": []}
    quality = {"usage": "local_noncommercial_research_only", "price_basis": RESEARCH_BASIS,
               "manifest_sha256": sha256(manifest_raw).hexdigest(), "markets": [],
               "limitations": ["sample_universe_not_marketwide", "provider_price_adjustments_unverified",
                               "calendars_not_independently_verified", "retrieval_time_not_historical_availability",
                               "manifest_is_not_a_signed_provider_attestation"]}
    configurations = (
        ("TW", "TaiwanStockPrice", ("2330", "2317", "2454", "6488", "TAIEX"), "TAIEX",
         ("TaiwanStockTradingDate", None), "provider_declared", "Asia/Taipei", time(13, 30)),
        ("US", "USStockPrice", ("AAPL", "MSFT", "NVDA", "QQQ", "^GSPC"), "QQQ",
         None, "union_of_observed_sample_sessions", "America/New_York", time(16)),
    )
    for name, dataset, symbols, benchmark, calendar_key, calendar_method, zone, close_time in configurations:
        calendar = (sorted(_day(row["date"]) for row in records[calendar_key][0])
                    if calendar_key is not None else
                    sorted({_day(row["date"]) for symbol in symbols for row in records[(dataset, symbol)][0]}))
        days = set(calendar)
        market = {"market": name, "as_of": calendar[-1].isoformat(),
                  "calendar_id": f"finmind-research-{name}-{calendar_method}", "calendar_version": fingerprint,
                  "universe_id": f"research-sample-{name}", "universe_version": "1",
                  "sessions": [{"date": day.isoformat(),
                                "closed_at": datetime.combine(day, close_time, ZoneInfo(zone)).isoformat()}
                               for day in calendar], "universe": [], "series": [],
                  "benchmark": benchmark, "filters": dict(filters)}
        diagnostics = {"market": name, "calendar_method": calendar_method, "sessions": len(calendar),
                       "as_of": market["as_of"], "securities": []}
        for symbol in symbols:
            rows, stamp, provenance = records[(dataset, symbol)]
            bars, zero_dates = [], []
            for row in sorted(rows, key=lambda row: row["date"]):
                day = _day(row["date"])
                if day not in days:
                    _fail("calendar_mismatch", "An observed price is outside its declared research calendar.")
                close = _close(row.get("close" if name == "TW" else "Close"))
                if close is None:
                    zero_dates.append(day.isoformat())
                else:
                    bars.append({"date": day.isoformat(), "close": close, "available_at": stamp.isoformat()})
            if not bars:
                _fail("insufficient_history", "No positive close establishes an observation start.")
            history_start = bars[0]["date"]
            if sum(day.isoformat() >= history_start for day in calendar) < 253:
                _fail("insufficient_history", "Unknown listing date requires at least 253 observed market sessions.")
            kind = "index" if symbol in ("TAIEX", "^GSPC") else "etf" if symbol == "QQQ" else "common_stock"
            market["universe"].append({"symbol": symbol, "kind": kind, "listed_on": None,
                                       "history_start": history_start})
            market["series"].append({"symbol": symbol, "price_basis": RESEARCH_BASIS, "bars": bars})
            diagnostics["securities"].append({"symbol": symbol, "source_rows": len(rows),
                "valid_closes": len(bars), "zero_price_dates": zero_dates, "history_start": history_start,
                "retrieved_at": stamp.isoformat(), "source_sha256": provenance["sha256"]})
        snapshot["markets"].append(market)
        quality["markets"].append(diagnostics)
    try:
        parse_snapshot(snapshot)
    except SnapshotValidationError:
        _fail("invalid_snapshot", "The normalized acquisition violates the research snapshot contract.")
    return ResearchImport(snapshot, quality)


def _load_records(directory):
    directory = Path(directory)
    if directory.is_symlink():
        _fail("unsafe_path", "The acquisition directory must not be a symbolic link.")
    return _verified_records(directory)


def build_research_snapshot(directory: Path, filters: dict | None = None) -> ResearchImport:
    """Verify raw data and return a schema-2 snapshot plus quality diagnostics.

    Unknown listing dates remain unknown; observed history is a lower bound.
    Zero prices are omitted without filling gaps. This function never downloads.
    """
    manifest_raw, records = _load_records(directory)
    return _normalize_records(manifest_raw, records, filters)


def build_research_low_input(directory: Path, market: str) -> ResearchLowInput:
    """Use the same verified acquisition for a market and its daily low prices."""
    from fractions import Fraction
    from ..swings import LowBar

    if market not in ("TW", "US"):
        _fail("unsupported_market", "Select TW or US for the research comparison.")
    manifest_raw, records = _load_records(directory)
    imported = _normalize_records(manifest_raw, records, None)
    snapshot = parse_snapshot(imported.snapshot)
    selected = next(item for item in snapshot.markets if item.market == market)
    dataset, low_field, close_field = (("TaiwanStockPrice", "min", "close") if market == "TW"
                                       else ("USStockPrice", "Low", "Close"))
    lows, diagnostics = {}, []
    for instrument in selected.universe:
        rows, retrieved, _ = records[(dataset, instrument.symbol)]
        bars, missing = [], []
        for row in sorted(rows, key=lambda row: row["date"]):
            low, close = _close(row.get(low_field)), _close(row.get(close_field))
            if low is None or close is None:
                missing.append(row["date"])
                continue
            if Fraction(Decimal(low)) > Fraction(Decimal(close)):
                _fail("invalid_ohlc", "A daily low cannot exceed its source close.")
            bars.append(LowBar(_day(row["date"]), Fraction(Decimal(low)), retrieved))
        lows[instrument.symbol] = tuple(bars)
        diagnostics.append({"symbol": instrument.symbol, "valid_lows": len(bars), "missing_low_dates": missing})
    quality = {**imported.quality, "low_prices": diagnostics}
    return ResearchLowInput(selected, lows, snapshot.snapshot_id, quality)


def build_research_candle_input(directory: Path, market: str) -> ResearchCandleInput:
    """Verify original daily OHLC without filling missing exchange quotes."""
    from fractions import Fraction
    from ..candles import Candle

    if market not in ("TW", "US"):
        _fail("unsupported_market", "Select TW or US for the research chart.")
    manifest_raw, records = _load_records(directory)
    imported = _normalize_records(manifest_raw, records, None)
    snapshot = parse_snapshot(imported.snapshot)
    selected = next(item for item in snapshot.markets if item.market == market)
    dataset, fields = (("TaiwanStockPrice", ("open", "max", "min", "close")) if market == "TW"
                       else ("USStockPrice", ("Open", "High", "Low", "Close")))
    candles, diagnostics = {}, []
    for instrument in selected.universe:
        rows, retrieved, _ = records[(dataset, instrument.symbol)]
        bars, missing = [], []
        for row in sorted(rows, key=lambda row: row["date"]):
            values = [_close(row.get(field)) for field in fields]
            if any(value is None for value in values):
                missing.append(row["date"])
                continue
            opening, high, low, close = (Fraction(Decimal(value)) for value in values)
            if not low <= min(opening, close) <= max(opening, close) <= high:
                _fail("invalid_ohlc", "Daily OHLC values are inconsistent.")
            bars.append(Candle(_day(row["date"]), opening, high, low, close, retrieved))
        candles[instrument.symbol] = tuple(bars)
        diagnostics.append({"symbol": instrument.symbol, "valid_candles": len(bars), "missing_dates": missing})
    return ResearchCandleInput(selected, candles, snapshot.snapshot_id, {**imported.quality, "ohlc": diagnostics})
