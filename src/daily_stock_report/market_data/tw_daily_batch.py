"""Fast daily Taiwan market-data batch from TWSE/TPEx/ESB post-close tables with selective Fugle fallback."""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import io
import math
import os
from pathlib import Path
import re
import ssl
import time
from typing import Iterable, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPSHandler, Request, build_opener

from .acquisition_io import (
    MAX_BYTES,
    ProviderHTTPError,
    RawClient,
    _NoRedirect,
    load_private,
    save_private_json,
    strict_json,
)

DAILY_BATCH_SCHEMA = "tw-daily-batch-v1"
TWSE_STOCK_DAY_ALL_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY_ALL?response=open_data"
TPEX_MAINBOARD_QUOTES_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes"
TPEX_ESB_LATEST_URL = "https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics"
DEFAULT_MAX_FUGLE_FALLBACK = 60

_ALLOWED_OFFICIAL_PREFIXES = (
    "https://www.twse.com.tw/",
    "https://openapi.twse.com.tw/",
    "https://www.tpex.org.tw/",
)
_ROC_COMPACT_RE = re.compile(r"^(\d{3})(\d{2})(\d{2})$")
_ROC_SLASH_RE = re.compile(r"^(\d{3})[/-](\d{1,2})[/-](\d{1,2})$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def _tw_ssl_context() -> ssl.SSLContext:
    """Create CA-verified TLS context compatible with TWSE/TPEx certs on Python 3.14."""
    ctx = ssl.create_default_context()
    # OpenSSL 3 / Python 3.14 VERIFY_X509_STRICT rejects TWCA CA missing SKI while CA trust & hostname stay active.
    if hasattr(ssl, "VERIFY_X509_STRICT"):
        ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return ctx


def taiwan_roc_to_iso(raw: object) -> str | None:
    """Convert ROC date strings ('1151116', '115/11/16') or ISO dates into YYYY-MM-DD."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if match := _ISO_DATE_RE.match(text):
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
        except ValueError:
            return None
    match = _ROC_COMPACT_RE.match(text) or _ROC_SLASH_RE.match(text)
    if not match:
        return None
    try:
        year = int(match.group(1)) + 1911
        return date(year, int(match.group(2)), int(match.group(3))).isoformat()
    except ValueError:
        return None


def _parse_positive_price(raw: object) -> str | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        if not math.isfinite(raw) or raw <= 0:
            return None
        text = repr(raw)
    else:
        text = str(raw).replace(",", "").strip()
    if not text or set(text) <= {"-", " "} or text.upper() in {"NA", "N/A", "NULL", "NONE"}:
        return None
    try:
        dec = Decimal(text)
    except InvalidOperation:
        return None
    if not dec.is_finite() or dec <= 0:
        return None
    normalized = dec.normalize()
    rendered = format(normalized, "f")
    return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered


def _parse_volume_int(raw: object) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        if not math.isfinite(raw) or raw < 0:
            return None
        return int(raw)
    text = str(raw).replace(",", "").strip()
    if not text or set(text) <= {"-", " "} or text.upper() in {"NA", "N/A"}:
        return None
    try:
        val = int(Decimal(text))
    except (InvalidOperation, ValueError):
        return None
    return val if val >= 0 else None


def _build_ohlc_bar(
    *,
    source: str,
    open_val: object,
    high_val: object,
    low_val: object,
    close_val: object,
    vol_val: object,
    allow_close_as_open: bool = False,
) -> dict[str, object]:
    vol = _parse_volume_int(vol_val)
    c_str = _parse_positive_price(close_val)
    h_str = _parse_positive_price(high_val)
    l_str = _parse_positive_price(low_val)
    o_str = c_str if allow_close_as_open else _parse_positive_price(open_val)

    if c_str is None or h_str is None or l_str is None or o_str is None:
        return {"status": "zero", "source": source}
    if vol == 0 and allow_close_as_open:
        return {"status": "zero", "source": source}

    o_frac = Fraction(o_str)
    h_frac = Fraction(h_str)
    l_frac = Fraction(l_str)
    c_frac = Fraction(c_str)
    if not (0 < l_frac <= min(o_frac, c_frac) and max(o_frac, c_frac) <= h_frac):
        raise ValueError(f"Invalid OHLC price ordering from {source}")

    bar: dict[str, object] = {
        "status": "ok",
        "open": o_str,
        "high": h_str,
        "low": l_str,
        "close": c_str,
        "source": source,
    }
    if vol is not None:
        bar["volume"] = vol
    return bar


def parse_twse_stock_day_all_csv(raw_bytes: bytes, target_iso: str) -> dict[str, dict[str, object]]:
    """Parse TWSE STOCK_DAY_ALL open_data CSV and verify exact ROC session date."""
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("TWSE daily CSV is not valid UTF-8") from None

    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header:
        raise ValueError("TWSE daily table is empty")
    cols = [col.strip() for col in header]
    required = {"日期", "證券代號", "成交股數", "開盤價", "最高價", "最低價", "收盤價"}
    if not required <= set(cols):
        raise ValueError("TWSE daily CSV header mismatch")
    idx_date = cols.index("日期")
    idx_sym = cols.index("證券代號")
    idx_vol = cols.index("成交股數")
    idx_open = cols.index("開盤價")
    idx_high = cols.index("最高價")
    idx_low = cols.index("最低價")
    idx_close = cols.index("收盤價")

    bars: dict[str, dict[str, object]] = {}
    for row in reader:
        if not row or len(row) <= max(idx_date, idx_sym, idx_vol, idx_open, idx_high, idx_low, idx_close):
            continue
        row_iso = taiwan_roc_to_iso(row[idx_date])
        if row_iso != target_iso:
            raise ValueError(f"TWSE daily table date mismatch: expected {target_iso}, got {row[idx_date]!r}")
        sym = row[idx_sym].strip()
        if not sym or sym in bars:
            continue
        bars[sym] = _build_ohlc_bar(
            source="twse_stock_day_all",
            open_val=row[idx_open],
            high_val=row[idx_high],
            low_val=row[idx_low],
            close_val=row[idx_close],
            vol_val=row[idx_vol],
        )
    if not bars:
        raise ValueError("TWSE daily CSV contained no rows")
    return bars


def parse_tpex_mainboard_quotes(raw_bytes: bytes, target_iso: str) -> dict[str, dict[str, object]]:
    """Parse TPEx tpex_mainboard_quotes OpenAPI JSON and verify exact ROC session date."""
    payload = strict_json(raw_bytes)
    if not isinstance(payload, list) or not payload:
        raise ValueError("TPEx mainboard daily JSON is empty or invalid")
    bars: dict[str, dict[str, object]] = {}
    for row in payload:
        if not isinstance(row, dict) or not {"Date", "SecuritiesCompanyCode", "Close", "Open", "High", "Low"} <= set(row):
            raise ValueError("TPEx mainboard quote row missing required fields")
        row_iso = taiwan_roc_to_iso(row.get("Date"))
        if row_iso != target_iso:
            raise ValueError(f"TPEx daily table date mismatch: expected {target_iso}, got {row.get('Date')!r}")
        sym = str(row.get("SecuritiesCompanyCode") or "").strip()
        if not sym or sym in bars:
            continue
        bars[sym] = _build_ohlc_bar(
            source="tpex_mainboard_quotes",
            open_val=row.get("Open"),
            high_val=row.get("High"),
            low_val=row.get("Low"),
            close_val=row.get("Close"),
            vol_val=row.get("TradingShares"),
        )
    if not bars:
        raise ValueError("TPEx mainboard daily JSON contained no symbols")
    return bars


def parse_tpex_esb_latest_statistics(raw_bytes: bytes, target_iso: str) -> dict[str, dict[str, object]]:
    """Parse TPEx ESB emerging latest statistics JSON using LatestPrice/Highest/Lowest."""
    payload = strict_json(raw_bytes)
    if not isinstance(payload, list) or not payload:
        raise ValueError("TPEx ESB daily JSON is empty or invalid")
    bars: dict[str, dict[str, object]] = {}
    for row in payload:
        if not isinstance(row, dict) or not {"Date", "SecuritiesCompanyCode", "Highest", "Lowest", "LatestPrice"} <= set(row):
            raise ValueError("TPEx ESB row missing required fields")
        row_iso = taiwan_roc_to_iso(row.get("Date"))
        if row_iso != target_iso:
            raise ValueError(f"TPEx ESB table date mismatch: expected {target_iso}, got {row.get('Date')!r}")
        sym = str(row.get("SecuritiesCompanyCode") or "").strip()
        if not sym or sym in bars:
            continue
        bars[sym] = _build_ohlc_bar(
            source="tpex_esb_latest_statistics",
            open_val=row.get("LatestPrice"),
            high_val=row.get("Highest"),
            low_val=row.get("Lowest"),
            close_val=row.get("LatestPrice"),
            vol_val=row.get("TransactionVolume"),
            allow_close_as_open=True,
        )
    if not bars:
        raise ValueError("TPEx ESB daily JSON contained no symbols")
    return bars


def _official_get(url: str, *, transport=None) -> bytes:
    if not url.startswith(_ALLOWED_OFFICIAL_PREFIXES) and url != "https://mis.tpex.org.tw/ib150news.aspx":
        raise ValueError("Disallowed official Taiwan table URL")
    headers = {"User-Agent": "daily-stock-report-private-verification/0.1"}
    if transport is not None:
        raw = transport(url, headers)
        if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
            raise ValueError("Invalid official table response bytes")
        return raw
    opener = build_opener(_NoRedirect(), HTTPSHandler(context=_tw_ssl_context()))
    for attempt in range(3):
        try:
            with opener.open(Request(url, headers=headers), timeout=30) as response:
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError("Official table response exceeds size limit")
            return raw
        except HTTPError as exc:
            if attempt < 2 and exc.code in (429, 500, 502, 503, 504):
                time.sleep(1.0)
                continue
            raise ValueError(f"Official table HTTP {exc.code}") from None
        except URLError:
            if attempt < 2:
                time.sleep(1.0)
                continue
            raise ValueError("Official table request failed") from None
    raise ValueError("Official table request failed")


def _fugle_single_day_url(symbol: str, day_iso: str) -> str:
    return (
        f"https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/{symbol}?"
        + urlencode(
            {
                "from": day_iso,
                "to": day_iso,
                "timeframe": "D",
                "adjusted": "false",
                "sort": "asc",
                "fields": "open,high,low,close,volume,change",
            }
        )
    )


def _fetch_fugle_single_day(
    client: RawClient,
    symbol: str,
    day_iso: str,
) -> dict[str, object]:
    url = _fugle_single_day_url(symbol, day_iso)
    try:
        raw = client.get(url)
    except ProviderHTTPError as exc:
        if exc.status_code == 404:
            return {"status": "fugle_404", "source": "fugle_fallback"}
        raise
    payload = strict_json(raw)
    if not isinstance(payload, dict) or payload.get("symbol") != symbol or not isinstance(payload.get("data"), list):
        raise ValueError(f"Invalid Fugle daily response for {symbol}")
    matching = [row for row in payload["data"] if isinstance(row, dict) and row.get("date") == day_iso]
    if not matching:
        return {"status": "absent", "source": "fugle_empty"}
    row = matching[-1]
    c_str = _parse_positive_price(row.get("close"))
    if c_str is None:
        return {"status": "zero", "source": "fugle_fallback"}
    return _build_ohlc_bar(
        source="fugle_fallback",
        open_val=row.get("open", c_str),
        high_val=row.get("high", c_str),
        low_val=row.get("low", c_str),
        close_val=c_str,
        vol_val=row.get("volume"),
    )


def _check_private_dir(path: str | Path) -> Path:
    target = Path(path)
    if target.is_symlink() or not target.is_dir():
        raise ValueError("TW daily batch directory must be a private directory")
    info = target.stat()
    if info.st_uid != os.getuid() or (info.st_mode & 0o077):
        raise ValueError("TW daily batch directory must remain user-private")
    return target


def fetch_tw_daily_batch(
    day: date,
    expected_symbols: Iterable[str],
    fugle_key: str,
    destination: str | Path,
    *,
    transport=None,
    sleep=time.sleep,
    clock=time.time,
    max_fugle_fallback: int = DEFAULT_MAX_FUGLE_FALLBACK,
    allow_fugle_only: bool = False,
    known_delisted: Iterable[str] = (),
) -> Path:
    """Fetch a verified single-session TW daily bar batch via 3 official tables plus selective Fugle."""
    dest = _check_private_dir(destination)
    from .tw_verification_snapshot import tw_session_close

    now_ts = float(clock())
    if not math.isfinite(now_ts) or now_ts < tw_session_close(day).timestamp():
        raise ValueError("TW daily batch cannot be collected before session close")

    day_iso = day.isoformat()
    bars: dict[str, dict[str, object]] = {}
    sources_ok: list[str] = []
    table_errors: dict[str, str] = {}

    if not allow_fugle_only:
        table_specs = (
            ("twse_stock_day_all", TWSE_STOCK_DAY_ALL_URL, parse_twse_stock_day_all_csv),
            ("tpex_mainboard_quotes", TPEX_MAINBOARD_QUOTES_URL, parse_tpex_mainboard_quotes),
            ("tpex_esb_latest_statistics", TPEX_ESB_LATEST_URL, parse_tpex_esb_latest_statistics),
        )
        for name, url, parser in table_specs:
            try:
                raw = _official_get(url, transport=transport)
                parsed = parser(raw, day_iso)
                for sym, bar in parsed.items():
                    bars.setdefault(sym, bar)
                sources_ok.append(name)
            except ValueError as exc:
                table_errors[name] = str(exc)

        if not sources_ok:
            raise ValueError("All official Taiwan daily tables unavailable or stale")

    clean_expected = sorted({str(s).strip() for s in expected_symbols if str(s).strip() and str(s).strip() != "IX0001"})
    delisted_set = {str(s).strip() for s in known_delisted if str(s).strip()}
    skipped_delisted = [sym for sym in clean_expected if sym not in bars and sym in delisted_set]
    for sym in skipped_delisted:
        bars[sym] = {"status": "fugle_404", "source": "prior_delisted"}
    missing_syms = [sym for sym in clean_expected if sym not in bars]
    if not allow_fugle_only and len(sources_ok) < 3 and len(missing_syms) > max_fugle_fallback:
        raise ValueError("Insufficient official Taiwan exchange table coverage")
    if not allow_fugle_only and len(missing_syms) > max(max_fugle_fallback, 200):
        raise ValueError("Excessive Fugle fallback volume after official tables")

    if missing_syms:
        client = RawClient(dest, fugle_key, transport, sleep, clock, provider="Fugle")
        for sym in missing_syms:
            bars[sym] = _fetch_fugle_single_day(client, sym, day_iso)

    retrieved_ts = float(clock())
    doc = {
        "schema": DAILY_BATCH_SCHEMA,
        "date": day_iso,
        "retrieved_at": datetime.fromtimestamp(retrieved_ts, tz=timezone.utc).isoformat(),
        "sources_ok": sources_ok,
        "table_errors": table_errors,
        "fugle_fallback_symbols": missing_syms,
        "bars": dict(sorted(bars.items())),
    }
    out_path = dest / f"day-{day_iso}.json"
    save_private_json(out_path, doc, replace=True)
    return out_path


def load_tw_daily_batches(daily_dir: str | Path | None, sessions: Sequence[str]) -> dict[str, dict]:
    """Load validated tw-daily-batch-v1 documents for requested post-base sessions."""
    if not sessions:
        return {}
    if daily_dir is None:
        raise ValueError("Missing TW daily batch directory for post-base sessions")
    ddir = _check_private_dir(daily_dir)
    batches: dict[str, dict] = {}
    for day_iso in sessions:
        path = ddir / f"day-{day_iso}.json"
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"Missing TW daily batch for session {day_iso}")
        obj = strict_json(load_private(path))
        if (
            not isinstance(obj, dict)
            or obj.get("schema") != DAILY_BATCH_SCHEMA
            or obj.get("date") != day_iso
            or not isinstance(obj.get("bars"), dict)
            or not isinstance(obj.get("retrieved_at"), str)
        ):
            raise ValueError(f"Invalid TW daily batch file for {day_iso}")
        batches[day_iso] = obj
    return batches
