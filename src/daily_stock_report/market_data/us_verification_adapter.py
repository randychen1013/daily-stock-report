"""Read-only US candidate classification and quote-coverage evidence.

This module never infers an IPO from a first quote, fills missing prices, ranks a
reduced pool, or certifies a complete report. ``build_us_source_plan`` is pure;
``load_us_source_plan`` reads only the known private raw-cache files and does not
acquire a lock or perform requests. It is safe to audit a still-running job.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from urllib.parse import urlencode

from .acquisition_io import load_private, read_cached_response, strict_json
from .us_verification_fetch import (
    EXCHANGES, ORIGIN, TICKER_PATH, next_ticker_url, us_sessions,
    validate_daily, validate_tickers,
)


TYPE_URL = ORIGIN + TICKER_PATH + "/types?asset_class=stocks&locale=us"
KINDS = {"CS": "common_stock", "ADRC": "adr"}


@dataclass(frozen=True)
class CachedSource:
    """Validated response payload with its exact request/hash/retrieval evidence.

    The pure builder checks evidence shape, not a reconstruction of raw bytes.
    Callers obtain these records with ``read_cached_response``; the loader does
    so automatically. Input payloads and evidence are never modified.
    """

    payload: Mapping
    provenance: Mapping


def _iso(value):
    if not isinstance(value, str):
        raise ValueError("Invalid US acquisition date")
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except ValueError:
        raise ValueError("Invalid US acquisition date") from None


def _identity(identity):
    keys = {"schema", "as_of", "sessions", "exchanges", "adjusted", "include_otc"}
    if (not isinstance(identity, Mapping) or set(identity) != keys
            or identity["schema"] != "us-raw-verification-v1"
            or identity["exchanges"] != list(EXCHANGES)
            or identity["adjusted"] is not True or identity["include_otc"] is not False
            or not isinstance(identity["sessions"], list) or not identity["sessions"]):
        raise ValueError("Invalid US acquisition identity")
    as_of = _iso(identity["as_of"])
    sessions = tuple(_iso(value) for value in identity["sessions"])
    if sessions != us_sessions(as_of, len(sessions)):
        raise ValueError("US acquisition sessions differ from the verified calendar")
    return as_of, sessions


def _reference_url(exchange, as_of):
    return ORIGIN + TICKER_PATH + "?" + urlencode({"market": "stocks", "locale": "us",
        "exchange": exchange, "active": "true", "date": as_of.isoformat(),
        "limit": 1000, "sort": "ticker", "order": "asc"})


def _daily_url(session):
    return (ORIGIN + "/v2/aggs/grouped/locale/us/market/stocks/" + session.isoformat()
            + "?adjusted=true&include_otc=false")


def _source(record, expected_url, name):
    if not isinstance(record, CachedSource) or not isinstance(record.provenance, Mapping):
        raise ValueError("Invalid cached US source record")
    evidence = record.provenance
    try:
        if (set(evidence) != {"request_url", "sha256", "retrieved_at"}
                or evidence["request_url"] != expected_url
                or not isinstance(evidence["sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", evidence["sha256"])
                or not isinstance(evidence["retrieved_at"], str)
                or datetime.fromisoformat(evidence["retrieved_at"]).utcoffset() is None):
            raise ValueError
    except (TypeError, KeyError, ValueError):
        raise ValueError("Invalid cached US source provenance") from None
    return {"name": name, **evidence}


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and all(c.isprintable() for c in value)


def _name(value):
    # Human names can contain legitimate Unicode formatting (e.g. soft hyphen),
    # while embedded control characters must not enter spreadsheet metadata.
    return (isinstance(value, str) and bool(value.strip())
            and all(ord(c) >= 32 and not 127 <= ord(c) <= 159
                    and not 0xD800 <= ord(c) <= 0xDFFF for c in value))


def _types(record):
    payload = record.payload
    if (not isinstance(payload, dict) or payload.get("status") != "OK"
            or not isinstance(payload.get("results"), list) or not payload["results"]):
        raise ValueError("Invalid US instrument-type dictionary")
    result = {}
    for row in payload["results"]:
        if (not isinstance(row, dict) or not _text(row.get("code"))
                or row["code"] in result or not _text(row.get("description"))
                or row.get("asset_class") != "stocks" or row.get("locale") != "us"):
            raise ValueError("Invalid US instrument-type dictionary")
        result[row["code"]] = row["description"]
    if not set(KINDS) <= set(result):
        raise ValueError("US candidate instrument types are not documented")
    return result


def _coverage(symbol, acquired, positive, zero, as_of_closes):
    positive = sorted(positive)
    zero = sorted(zero)
    missing = sorted(set(acquired) - set(positive) - set(zero))
    return {"positive_sessions": len(positive),
        "first_positive_bar": positive[0].isoformat() if positive else None,
        "last_positive_bar": positive[-1].isoformat() if positive else None,
        "missing_bar_sessions": [day.isoformat() for day in missing],
        "nonpositive_bar_sessions": [day.isoformat() for day in zero],
        "as_of_close": as_of_closes.get(symbol),
        "needs_gap_review": bool(missing or zero)}


def build_us_source_plan(identity, ticker_types, reference_pages, daily_payloads):
    """Return deterministic candidate and coverage JSON, never report readiness.

    ``reference_pages`` maps each requested exchange to an ordered sequence of
    ``CachedSource`` pages; omitted exchanges or unfinished page chains are
    explicitly incomplete. ``daily_payloads`` is an iterable of ``CachedSource``
    records, in any order, and may be a generator to bound decoding memory.
    Missing acquired-day prices are unresolved evidence, never an IPO proof or
    exclusion. Unacquired dates are tracked separately from stock-level gaps.
    """
    as_of, sessions = _identity(identity)
    evidence = [_source(ticker_types, TYPE_URL, "ticker-types.json")]
    types = _types(ticker_types)
    if not isinstance(reference_pages, Mapping) or set(reference_pages) - set(EXCHANGES):
        raise ValueError("Invalid US reference exchange set")
    candidates, excluded, found, pending = {}, [], set(), []
    reference_types = Counter()
    for exchange in EXCHANGES:
        pages = reference_pages.get(exchange, ())
        expected = _reference_url(exchange, as_of)
        seen_urls = set()
        page_count = 0
        for page_count, record in enumerate(pages, 1):
            if expected is None or expected in seen_urls or page_count > 100:
                raise ValueError("US reference pagination is inconsistent")
            seen_urls.add(expected)
            evidence.append(_source(record, expected, f"tickers-{exchange}-{page_count:04d}.json"))
            validate_tickers(record.payload)
            for row in record.payload["results"]:
                symbol = row["ticker"]
                code = row.get("type")
                if (symbol in found or row.get("primary_exchange") != exchange
                        or row.get("market") != "stocks" or row.get("locale") != "us"
                        or row.get("active") is not True or not isinstance(code, str) or code not in types
                        or not _name(row.get("name"))):
                    raise ValueError("US reference metadata is inconsistent")
                found.add(symbol)
                reference_types[code] += 1
                common = {"symbol": symbol, "name": row["name"], "venue": exchange,
                          "provider_type": code}
                if code not in KINDS:
                    excluded.append({**common, "reason": "outside_common_stock_and_common_adr_scope"})
                    continue
                identifiers = {}
                for key in ("cik", "composite_figi", "share_class_figi"):
                    if key in row:
                        if not _text(row[key]):
                            raise ValueError("US reference identifier is invalid")
                        identifiers[key] = row[key]
                last_updated = row.get("last_updated_utc")
                if last_updated is not None and not _text(last_updated):
                    raise ValueError("US reference update metadata is invalid")
                candidates[symbol] = {**common, "kind": KINDS[code], "listed_on": None,
                    "history_resolution": "listing_date_not_verified", "provider_identifiers": identifiers,
                    "source_last_updated_utc": last_updated}
            expected = next_ticker_url(record.payload.get("next_url"))
        if not page_count or expected is not None:
            pending.append(exchange)

    symbols = set(candidates) | {"QQQ"}
    positive, zero = {s: [] for s in symbols}, {s: [] for s in symbols}
    acquired, as_of_closes = set(), {}
    daily_urls = {_daily_url(day): day for day in sessions}
    for record in daily_payloads:
        if (not isinstance(record, CachedSource) or not isinstance(record.provenance, Mapping)
                or not isinstance(record.provenance.get("request_url"), str)):
            raise ValueError("Invalid US daily source record")
        session = daily_urls.get(record.provenance.get("request_url"))
        if session is None or session in acquired:
            raise ValueError("US daily evidence is outside the request or duplicated")
        evidence.append(_source(record, _daily_url(session), "day-" + session.isoformat() + ".json"))
        validate_daily(record.payload, session)
        acquired.add(session)
        for row in record.payload["results"]:
            symbol = row["T"]
            if symbol not in symbols:
                continue
            close = row["c"]
            if close > 0:
                positive[symbol].append(session)
                if session == as_of:
                    as_of_closes[symbol] = str(Decimal(str(close)))
            else:
                zero[symbol].append(session)

    rows = [{**candidates[symbol], **_coverage(symbol, acquired, positive[symbol], zero[symbol], as_of_closes)}
            for symbol in sorted(candidates)]
    candidate_types = Counter(row["provider_type"] for row in rows)
    candidate_exchanges = Counter(row["venue"] for row in rows)
    result = {"schema": "us-source-candidate-plan-v1", "as_of": as_of.isoformat(),
        "sessions": [day.isoformat() for day in sessions], "exchanges": list(EXCHANGES),
        "price_basis_evidence": "provider_split_adjusted_cash_dividends_not_adjusted",
        "reference_complete": not pending, "pending_reference_exchanges": sorted(pending),
        "acquired_sessions": [day.isoformat() for day in sorted(acquired)],
        "not_acquired_sessions": [day.isoformat() for day in sessions if day not in acquired],
        "raw_acquisition_complete": not pending and len(acquired) == len(sessions),
        "full_market_verified": False, "universe": rows,
        "excluded": sorted(excluded, key=lambda row: row["symbol"]),
        "benchmark": {"symbol": "QQQ", **_coverage("QQQ", acquired, positive["QQQ"], zero["QQQ"], as_of_closes)},
        "counts": {"reference_instruments": len(found), "candidates": len(rows),
            "excluded_instruments": len(excluded), "candidate_types": dict(sorted(candidate_types.items())),
            "candidate_exchanges": dict(sorted(candidate_exchanges.items())),
            "reference_types": dict(sorted(reference_types.items()))},
        "source_evidence": sorted(evidence, key=lambda row: row["name"]),
        "limitations": ["CS_includes_REIT_without_separate_REIT_classification",
            "listing_dates_and_symbol_changes_not_verified", "missing_quotes_do_not_prove_new_listing",
            "candidate_plan_does_not_certify_full_market_or_delivery"]}
    result["plan_sha256"] = hashlib.sha256(json.dumps(result, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    return result


def load_us_source_plan(destination):
    """Read verified private cache evidence, including a partial acquisition.

    No request, credential read, write, lock, manifest trust, or rate-clock change
    occurs. Atomic cache files may become visible during the audit; the returned
    acquired-session set records exactly the files that were read successfully.
    A present corrupt cache raises instead of being counted as unacquired.
    """
    destination = Path(destination)
    if destination.is_symlink():
        raise ValueError("US acquisition directory must not be a symlink")
    try:
        info = destination.stat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError
    except (OSError, ValueError):
        raise ValueError("US acquisition directory must be private") from None
    identity = strict_json(load_private(destination / "identity.json"))
    as_of, sessions = _identity(identity)

    def read(name, url, validator):
        payload, provenance = read_cached_response(destination / name, url, validator)
        return CachedSource(payload, provenance)

    types = read("ticker-types.json", TYPE_URL, lambda payload: None)
    references = {}
    for exchange in EXCHANGES:
        pages = []
        url = _reference_url(exchange, as_of)
        seen = set()
        while url is not None:
            if url in seen or len(pages) >= 100:
                raise ValueError("US reference pagination is inconsistent")
            seen.add(url)
            name = f"tickers-{exchange}-{len(pages)+1:04d}.json"
            path = destination / name
            if not path.exists() and not path.is_symlink():
                break
            record = read(name, url, validate_tickers)
            pages.append(record)
            url = next_ticker_url(record.payload.get("next_url"))
        references[exchange] = pages

    def daily():
        for session in sessions:
            name = "day-" + session.isoformat() + ".json"
            path = destination / name
            if path.exists() or path.is_symlink():
                yield read(name, _daily_url(session), lambda payload, day=session: validate_daily(payload, day))

    return build_us_source_plan(identity, types, references, daily())
