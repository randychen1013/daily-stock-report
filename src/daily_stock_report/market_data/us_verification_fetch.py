"""Bounded US raw-data acquisition, separate from screening or delivery readiness."""

from datetime import date, datetime, timedelta
import fcntl
import json
import math
import os
from pathlib import Path
import stat
import time
from urllib.parse import parse_qsl, urlencode, urlsplit
from zoneinfo import ZoneInfo

from .acquisition_io import (
    MAX_BYTES,
    RawClient as _Client,
    _NoRedirect,
    cache_response as _cached,
    load_private as _read,
    save_private_json as _save,
    strict_json as _json,
)


CALENDAR_START = date(2025, 8, 1)
CALENDAR_END = date(2028, 12, 31)
# NYSE published holiday calendars, checked 2026-11-15:
# https://www.nyse.com/trade/hours-calendars (2026, 2027, 2028).
HOLIDAYS = frozenset(date.fromisoformat(s) for s in (
    "2025-09-01", "2025-11-27", "2025-12-25", "2026-01-01",
    "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
    "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
    "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
    "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19",
    "2028-07-04", "2028-09-04", "2028-11-23", "2028-12-25",
))
ORIGIN = "https://api.massive.com"
TICKER_PATH = "/v3/reference/tickers"
NEW_YORK = ZoneInfo("America/New_York")


def us_sessions(as_of: date, count: int = 314) -> tuple[date, ...]:
    """Return sessions in the explicitly verified, limited NYSE calendar range."""
    if (type(as_of) is not date or type(count) is not int or count < 1
            or not CALENDAR_START <= as_of <= CALENDAR_END
            or as_of.weekday() > 4 or as_of in HOLIDAYS):
        raise ValueError("Unsupported trading date or session count")
    sessions = []
    cursor = as_of
    while cursor >= CALENDAR_START and len(sessions) < count:
        if cursor.weekday() < 5 and cursor not in HOLIDAYS:
            sessions.append(cursor)
        cursor -= timedelta(days=1)
    if len(sessions) != count:
        raise ValueError("Requested history exceeds verified calendar")
    return tuple(reversed(sessions))


def next_ticker_url(value: str | None) -> str | None:
    """Constrain opaque pagination to this provider and the reference endpoint."""
    if value is None:
        return None
    try:
        if not isinstance(value, str) or any(ord(c) < 33 for c in value):
            raise ValueError
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.netloc not in ("api.massive.com", "api.polygon.io")
                or parsed.path != TICKER_PATH or parsed.fragment):
            raise ValueError
        pairs = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
        allowed = {"cursor", "limit", "market", "active", "date", "sort", "order", "exchange", "locale"}
        params = dict(pairs)
        if (len(params) != len(pairs) or set(params) - allowed
                or not params.get("cursor") or any(not v for _, v in pairs)):
            raise ValueError
        return ORIGIN + TICKER_PATH + "?" + urlencode(pairs)
    except (ValueError, TypeError):
        raise ValueError("Invalid provider pagination") from None


def _rows(payload, statuses):
    if (not isinstance(payload, dict) or payload.get("status") not in statuses
            or not isinstance(payload.get("results"), list) or not payload["results"]):
        raise ValueError("Invalid provider response envelope")
    if not all(isinstance(row, dict) for row in payload["results"]):
        raise ValueError("Invalid provider result rows")
    return payload["results"]


def _symbols(rows, field):
    found = set()
    for row in rows:
        symbol = row.get(field)
        if (not isinstance(symbol, str) or not symbol or len(symbol) > 128
                or any(c.isspace() or not c.isprintable() for c in symbol) or symbol in found):
            raise ValueError("Invalid or duplicate provider ticker")
        found.add(symbol)
    return found


def _number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except (ValueError, OverflowError):
        return False


def validate_daily(payload, session: date) -> int:
    """Validate raw envelope/date coverage, without certifying usable stock prices."""
    rows = _rows(payload, ("OK", "DELAYED"))
    if type(session) is not date or payload.get("adjusted") is not True or "QQQ" not in _symbols(rows, "T"):
        raise ValueError("Invalid adjustment, date or missing benchmark")
    for row in rows:
        close, timestamp = row.get("c"), row.get("t")
        if not _number(close) or close < 0 or not _number(timestamp):
            raise ValueError("Invalid provider price or timestamp")
        try:
            day = datetime.fromtimestamp(timestamp / 1000, NEW_YORK).date()
        except (ValueError, OverflowError, OSError):
            raise ValueError("Invalid provider timestamp") from None
        if day != session:
            raise ValueError("Provider date does not match request")
    return len(rows)


def validate_tickers(payload) -> int:
    """Validate a page, not its stock classification or cross-page completeness."""
    rows = _rows(payload, ("OK",))
    _symbols(rows, "ticker")
    return len(rows)


INTERVAL = 12.5
EXCHANGES = ("XNAS", "XNYS", "XASE")


def _validate_types(payload):
    rows = _rows(payload, ("OK",))
    _symbols(rows, "code")
    return len(rows)


def acquire(destination, as_of, key, *, count=314, transport=None, sleep=time.sleep,
            clock=time.time, progress=None):
    """Acquire raw reference pages and dates; this never certifies screening readiness.

    The injected transport receives ``(trusted_url, headers) -> bytes``. The CLI
    uses the fixed provider only, verifies TLS, rejects redirects and sleeps at
    least 12.5 seconds between request starts, including after process restarts.
    Each atomic cache contains original bytes and their fingerprint so a crash
    between cache publication and manifest update remains resumable.
    """
    sessions = us_sessions(as_of, count)
    if not isinstance(key, str) or not key or len(key) > 1024 or any(not 33 <= ord(c) <= 126 for c in key):
        raise ValueError("Invalid provider credential format")
    identity = {"schema": "us-raw-verification-v1", "as_of": as_of.isoformat(),
                "sessions": [s.isoformat() for s in sessions], "exchanges": list(EXCHANGES),
                "adjusted": True, "include_otc": False}
    destination = Path(destination)
    if destination.is_symlink():
        raise ValueError("Acquisition directory must not be a symlink")
    if destination.exists():
        if _json(_read(destination / "identity.json")) != identity:
            raise ValueError("Existing acquisition has a different request identity")
    else:
        destination.mkdir(parents=True, mode=0o700)
        _save(destination / "identity.json", identity)
    info = destination.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError("Acquisition directory must be private")
    lock_fd = os.open(destination / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock_fd, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError("Acquisition is already running") from None
        manifest = {"status": "incomplete", "as_of": as_of.isoformat(),
                    "requested_sessions": count, "session_count": 0,
                    "reference_page_count": 0, "full_market_verified": False}

        def checkpoint():
            _save(destination / "manifest.json", manifest, replace=True)
            if progress is not None:
                progress(dict(manifest))

        checkpoint()
        try:
            client = _Client(destination, key, transport, sleep, clock)
            _cached(client, "ticker-types.json", ORIGIN + TICKER_PATH + "/types?asset_class=stocks&locale=us",
                    _validate_types)
            for exchange in EXCHANGES:
                url = ORIGIN + TICKER_PATH + "?" + urlencode({"market": "stocks", "locale": "us",
                    "exchange": exchange, "active": "true", "date": as_of.isoformat(),
                    "limit": 1000, "sort": "ticker", "order": "asc"})
                seen_urls = set()
                page = 0
                while url is not None:
                    if url in seen_urls or page >= 100:
                        raise ValueError("Provider pagination repeated or exceeded bounds")
                    seen_urls.add(url)
                    page += 1
                    payload = _cached(client, f"tickers-{exchange}-{page:04d}.json", url, validate_tickers)
                    url = next_ticker_url(payload.get("next_url"))
                    manifest["reference_page_count"] += 1
                    checkpoint()
            for session in reversed(sessions):
                url = ORIGIN + "/v2/aggs/grouped/locale/us/market/stocks/" + session.isoformat()
                url += "?adjusted=true&include_otc=false"
                _cached(client, "day-" + session.isoformat() + ".json", url,
                        lambda payload: validate_daily(payload, session))
                manifest["session_count"] += 1
                checkpoint()
            manifest["status"] = "raw_acquisition_complete"
            checkpoint()
            return manifest
        except BaseException:
            manifest["status"] = "incomplete"
            manifest["error_code"] = "acquisition_incomplete"
            checkpoint()
            raise


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Private resumable raw US verification acquisition")
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--key-file", required=True, type=Path)
    args = parser.parse_args()
    try:
        keys = _json(_read(args.key_file))
        acquire(args.destination, args.as_of, keys["MASSIVE_API_KEY"],
                progress=lambda status: print(json.dumps(status), flush=True))
    except Exception:
        print('{"status":"incomplete","error_code":"acquisition_not_completed"}', flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
