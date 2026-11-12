"""Acquire a small, explicit FinMind research sample with original evidence.

No credentials, discovery, retries, or paid endpoints are used. The resulting
manifest describes acquisition, not production licensing or adjusted prices.
"""

from datetime import date, datetime, timezone
from decimal import Decimal, DecimalException
from hashlib import sha256
import json
from pathlib import Path
import time
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


ENDPOINT = "https://api.finmindtrade.com/api/v4/data"
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
REQUEST_INTERVAL = 12.1
SAMPLE_REQUESTS = (
    *(("TaiwanStockPrice", symbol) for symbol in ("2330", "2317", "2454", "6488", "TAIEX")),
    *(("USStockPrice", symbol) for symbol in ("AAPL", "MSFT", "NVDA", "QQQ", "^GSPC")),
    ("TaiwanStockTradingDate", None),
)


class DataSourceError(Exception):
    """Safe public error without upstream diagnostics or local filesystem paths."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _download(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "daily-stock-report-development/0.1"})
    with urlopen(request, timeout=30) as response:
        return response.read(MAX_RESPONSE_BYTES + 1)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("non-finite JSON number")


def _validate(raw: bytes, symbol: str | None, start: date, end: date) -> tuple[list, list]:
    if not isinstance(raw, bytes):
        raise DataSourceError("invalid_response", "The data source did not return bytes.")
    if len(raw) > MAX_RESPONSE_BYTES:
        raise DataSourceError("response_too_large", "The response exceeds the research download limit.")
    try:
        payload = json.loads(raw, parse_float=Decimal, object_pairs_hook=_unique_object,
                             parse_constant=_reject_constant)
    except (ValueError, UnicodeError, RecursionError, DecimalException):
        raise DataSourceError("invalid_response", "The data source returned invalid JSON.") from None
    if not isinstance(payload, dict):
        raise DataSourceError("invalid_response", "The data source returned an invalid envelope.")
    if type(payload.get("status")) is not int or payload["status"] != 200:
        raise DataSourceError("provider_error", "The data source did not report success.")
    rows = payload.get("data")
    if not isinstance(rows, list):
        raise DataSourceError("invalid_response", "The data source did not return a row list.")
    if not rows:
        raise DataSourceError("empty_response", "The data source returned no rows for the request.")
    dates = []
    for row in rows:
        try:
            value = row["date"]
            parsed = date.fromisoformat(value)
            if parsed.isoformat() != value:
                raise ValueError("noncanonical date")
        except (KeyError, TypeError, ValueError):
            raise DataSourceError("invalid_response", "A source row has an invalid date.") from None
        if not start <= parsed <= end:
            raise DataSourceError("date_out_of_range", "A source row is outside the requested range.")
        if symbol is not None and row.get("stock_id") != symbol:
            raise DataSourceError("symbol_mismatch", "A source row does not match the requested symbol.")
        dates.append(value)
    if len(set(dates)) != len(dates):
        raise DataSourceError("duplicate_date", "The source returned duplicate session dates.")
    return rows, dates


def _persist_manifest(destination: Path, manifest: dict) -> None:
    try:
        with (destination / "manifest.json").open("x", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=True, sort_keys=True, indent=2)
            handle.write("\n")
    except OSError:
        raise DataSourceError("storage_error", "The acquisition manifest could not be saved.") from None


def fetch_sample(destination: Path, start: date, end: date, *, transport=None,
                 now=None, sleep=None) -> dict:
    """Download eleven fixed datasets into a new directory and return provenance.

    ``transport(url) -> bytes``, ``now() -> aware datetime`` and ``sleep(seconds)``
    can be injected for deterministic offline tests. Calls are sequential, spaced
    by 12.1 seconds (below 300 requests/hour), and never retried automatically.
    An incomplete manifest and
    previously verified raw responses remain available if a later call fails.
    Existing destinations are rejected even when empty.
    """
    if type(start) is not date or type(end) is not date or start > end:
        raise DataSourceError("invalid_request", "Provide valid start and end dates in chronological order.")
    destination = Path(destination)
    try:
        destination.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise DataSourceError("destination_exists", "The destination already exists; use a new directory.") from None
    except OSError:
        raise DataSourceError("storage_error", "The destination could not be created.") from None
    transport = _download if transport is None else transport
    now = (lambda: datetime.now(timezone.utc)) if now is None else now
    sleep = time.sleep if sleep is None else sleep
    manifest = {
        "schema_version": "1", "source": "FinMind",
        "usage": "local_noncommercial_research_only", "status": "incomplete",
        "requested_start": start.isoformat(), "requested_end": end.isoformat(), "records": [],
    }
    try:
        for index, (dataset, symbol) in enumerate(SAMPLE_REQUESTS):
            if index:
                sleep(REQUEST_INTERVAL)
            query = {"dataset": dataset, "start_date": start.isoformat(), "end_date": end.isoformat()}
            if symbol is not None:
                query["data_id"] = symbol
            url = ENDPOINT + "?" + urlencode(query)
            try:
                raw = transport(url)
            except Exception:
                raise DataSourceError("transport_error", "The data source request failed.") from None
            rows, dates = _validate(raw, symbol, start, end)
            retrieved = now()
            if not isinstance(retrieved, datetime) or retrieved.utcoffset() is None:
                raise DataSourceError("invalid_clock", "The retrieval clock must provide an aware timestamp.")
            filename = f"{dataset}-{quote(symbol, safe='') if symbol else 'all'}.json"
            try:
                with (destination / filename).open("xb") as handle:
                    handle.write(raw)
            except OSError:
                raise DataSourceError("storage_error", "An original response could not be saved.") from None
            manifest["records"].append({
                "dataset": dataset, "symbol": symbol, "request": query, "url": url,
                "retrieved_at": retrieved.astimezone(timezone.utc).isoformat(),
                "sha256": sha256(raw).hexdigest(), "file": filename, "api_status": 200,
                "rows": len(rows), "fields": sorted({key for row in rows for key in row}),
                "first_date": min(dates), "last_date": max(dates),
            })
    except DataSourceError as error:
        manifest["error"] = {"code": error.code, "message": str(error)}
        _persist_manifest(destination, manifest)
        raise
    manifest["status"] = "complete"
    _persist_manifest(destination, manifest)
    return manifest
