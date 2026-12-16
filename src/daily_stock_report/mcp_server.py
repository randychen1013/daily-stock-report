"""Zero-dependency, 100% read-only Model Context Protocol (MCP) server core and stdio CLI.

Exposes deterministic screening, sector rankings, stock inspection, relative-strength
comparisons, bounded candle retrieval, and pipeline health/RCA diagnostics over the
immutable SQLite bundle (``file:...?mode=ro``). Never writes to any database or file,
never touches ``web/db.sqlite3``, and preserves tri-state ``None`` unknown values.
"""

from __future__ import annotations

import argparse
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from datetime import date
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import threading
from urllib.parse import urlencode, urlsplit

from . import parse_snapshot
from .demo import demo_snapshot
from .market_data import DataSourceError
from .rs import compare_two_date_rs
from .sectors import SectorTaxonomy, rank_market_sectors
from .swings import SwingConfigurationError
from .verification import build_verification_export, sample_rankings
from .web_bundle import (
    WEB_BUNDLE_FILENAME,
    _closes_on_two_dates,
    _connect_readonly,
    _load_meta,
    export_web_bundle,
    load_bundle_rs_comparison,
    load_screener_overview,
    load_screener_version,
    resolve_bundle_path,
)

SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2025-03-26"
SERVER_NAME = "daily-stock-report-mcp"
SERVER_VERSION = "1.0.0"

ALLOWED_MARKETS: tuple[str, ...] = ("TW", "US")
ALLOWED_KINDS: tuple[str, ...] = ("", "stock", "etf", "fund_other", "emerging")
ALLOWED_MODES: tuple[str, ...] = ("all", "strong", "minervini", "rs_high", "aligned")
ALLOWED_LEVELS: tuple[str, ...] = ("major", "middle", "small")
ALLOWED_FILTER_OPS: tuple[str, ...] = ("true", "false", "known", "unknown", "eq", "gte", "lte", "gt", "lt")
NUMERIC_SORT_SPECS: dict[str, tuple[str, int]] = {
    "ret1_desc": ("return_1", -1),
    "ret1_asc": ("return_1", 1),
    "ret5_desc": ("return_5", -1),
    "ret20_desc": ("return_20", -1),
    "vol_ratio_desc": ("volume_ratio20", -1),
    "turnover_desc": ("avg_turnover20", -1),
    "near_high_asc": ("pct_below_52w_high", 1),
    "mcap_desc": ("market_cap", -1),
}
ALLOWED_SORTS: tuple[str, ...] = (
    "strong_pr",
    "pr_desc",
    *NUMERIC_SORT_SPECS.keys(),
    "rs_gain_desc",
    "symbol_asc",
)

MAX_FILTERS = 80
MAX_SCREEN_SYMBOLS = 300
MAX_SCREEN_LIMIT = 100
MAX_DETAIL_SYMBOLS = 30
MAX_RESOLVE_QUERIES = 50
MAX_CANDLE_SYMBOLS = 200
MIN_CANDLE_BARS = 10
MAX_CANDLE_BARS = 120
MAX_LABEL_LEN = 40
_RS_CACHE_MAX = 16

_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_ISO_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")

_RS_COMPARE_CACHE_LOCK = threading.Lock()
_RS_COMPARE_CACHE: OrderedDict[tuple[object, ...], dict[str, object]] = OrderedDict()

FILTER_SCHEMA_CATALOG: tuple[dict[str, str], ...] = (
    {"key": "eff_pr", "type": "number", "description": "主有效 PR（1–99，全市場納排商品共同分母）"},
    {"key": "pr", "type": "number", "description": "正式 PR（滿 252 交易日）"},
    {"key": "sample_pr", "type": "number", "description": "樣本 PR（含短歷史歸一化）"},
    {"key": "equity_eff_pr", "type": "number", "description": "純個股有效 PR（僅普通股/ADR/REIT 對照分母）"},
    {"key": "equity_pr", "type": "number", "description": "純個股正式 PR"},
    {"key": "equity_sample_pr", "type": "number", "description": "純個股樣本 PR"},
    {"key": "close", "type": "number", "description": "最新已完成交易日收盤價"},
    {"key": "sma50", "type": "number", "description": "50 日簡單移動平均線"},
    {"key": "sma150", "type": "number", "description": "150 日簡單移動平均線"},
    {"key": "sma200", "type": "number", "description": "200 日簡單移動平均線"},
    {"key": "aligned", "type": "boolean", "description": "均線多頭排列（close > SMA50 > SMA150 > SMA200）"},
    {"key": "close_above_sma50", "type": "boolean", "description": "收盤價嚴格大於 SMA50"},
    {"key": "close_above_sma150", "type": "boolean", "description": "收盤價嚴格大於 SMA150"},
    {"key": "close_above_sma200", "type": "boolean", "description": "收盤價嚴格大於 SMA200"},
    {"key": "sma50_above_sma150", "type": "boolean", "description": "SMA50 嚴格大於 SMA150"},
    {"key": "sma50_above_sma200", "type": "boolean", "description": "SMA50 嚴格大於 SMA200"},
    {"key": "sma150_above_sma200", "type": "boolean", "description": "SMA150 嚴格大於 SMA200"},
    {"key": "sma50_cross_sma150", "type": "boolean", "description": "SMA50 今日向上金叉 SMA150"},
    {"key": "sma50_cross_sma200", "type": "boolean", "description": "SMA50 今日向上金叉 SMA200"},
    {"key": "sma150_cross_sma200", "type": "boolean", "description": "SMA150 今日向上金叉 SMA200"},
    {"key": "sma200_rising_1m", "type": "boolean", "description": "SMA200 連續 21 個交易日嚴格遞增"},
    {"key": "sma200_change_1m", "type": "number", "description": "近 1 個月 SMA200 變化率 (%)"},
    {"key": "above_52w_low_25pct", "type": "boolean", "description": "收盤高於 52 週低點至少 25%"},
    {"key": "pct_above_52w_low", "type": "number", "description": "距 52 週低點漲幅 (%)"},
    {"key": "within_52w_high_25pct", "type": "boolean", "description": "收盤距 52 週高點 25% 以內"},
    {"key": "pct_below_52w_high", "type": "number", "description": "距 52 週高點回檔幅度 (%)，0 代表在最高點"},
    {"key": "rs_new_high", "type": "boolean", "description": "近 63 交易日內相對大盤 RS 線曾創 252 日新高"},
    {"key": "rs_today_at_high", "type": "boolean", "description": "今日相對大盤 RS 線觸及或創 252 日新高"},
    {"key": "rs_today_breakout", "type": "boolean", "description": "今日相對大盤 RS 線嚴格突破前 251 日新高"},
    {"key": "strong_match", "type": "boolean", "description": "強勢精選（均線多頭 + 近季 RS 創年高 + PR > 80）"},
    {"key": "distance_sma50", "type": "number", "description": "收盤價距 SMA50 乖離率 (%)"},
    {"key": "distance_sma150", "type": "number", "description": "收盤價距 SMA150 乖離率 (%)"},
    {"key": "distance_sma200", "type": "number", "description": "收盤價距 SMA200 乖離率 (%)"},
    {"key": "sma50_slope", "type": "number", "description": "SMA50 單日斜率變化 (%)"},
    {"key": "sma150_slope", "type": "number", "description": "SMA150 單日斜率變化 (%)"},
    {"key": "sma200_slope", "type": "number", "description": "SMA200 單日斜率變化 (%)"},
    {"key": "return_1", "type": "number", "description": "單日漲跌幅 (%)"},
    {"key": "return_5", "type": "number", "description": "近 5 交易日漲跌幅 (%)"},
    {"key": "return_20", "type": "number", "description": "近 20 交易日漲跌幅 (%)"},
    {"key": "return_60", "type": "number", "description": "近 60 交易日漲跌幅 (%)"},
    {"key": "breakout_20", "type": "boolean", "description": "收盤創 20 日新高突破"},
    {"key": "breakout_60", "type": "boolean", "description": "收盤創 60 日新高突破"},
    {"key": "breakout_252", "type": "boolean", "description": "收盤創 252 日新高突破"},
    {"key": "rsi14", "type": "number", "description": "14 日 Wilder RSI"},
    {"key": "macd", "type": "number", "description": "MACD 線 (12,26)"},
    {"key": "macd_signal", "type": "number", "description": "MACD 訊號線 (9)"},
    {"key": "macd_histogram", "type": "number", "description": "MACD 柱狀體"},
    {"key": "atr14", "type": "number", "description": "14 日平均真實波幅 (ATR)"},
    {"key": "atr14_pct", "type": "number", "description": "ATR14 佔收盤價百分比 (%)"},
    {"key": "volume_ratio20", "type": "number", "description": "今日成交量 ÷ 前 20 日均量（量比）"},
    {"key": "avg_turnover20", "type": "number", "description": "近 20 日平均成交金額估計值（原幣別）"},
    {"key": "turnover126", "type": "number", "description": "近 126 日累計成交金額估計值（原幣別）"},
    {"key": "market_cap", "type": "number", "description": "市值估計值（原幣別）"},
    {"key": "exchange", "type": "string", "description": "交易所代碼（如 上市, 上櫃, NASDAQ, NYSE）"},
)


FILTER_KEYS = frozenset(field["key"] for field in FILTER_SCHEMA_CATALOG) | {
    "rs_today_high", "rs_historical_high", "price_above_sma50", "price_above_sma150",
    "price_above_sma200", "volume_ratio20", "close_valid_span", "close_high_span",
    "market_cap_is_current", "issued_shares",
}


class McpToolInputError(ValueError):
    """Structured tool argument error returned to the MCP client with isError=True."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


class _JsonRpcError(Exception):
    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


def _is_finite_num(val: object) -> bool:
    return type(val) in (int, float) and math.isfinite(float(val))


def _validate_market(raw: object) -> str:
    if not isinstance(raw, str) or raw.upper() not in ALLOWED_MARKETS:
        raise McpToolInputError("invalid_market", "market 必須是 'TW' 或 'US'。")
    return raw.upper()


def _validate_int(raw: object, name: str, low: int, high: int, *, default: int) -> int:
    if raw is None:
        return default
    if type(raw) is not int or not (low <= raw <= high):
        raise McpToolInputError("invalid_parameter", f"{name} 必須為 {low} 到 {high} 之間的整數。")
    return raw


def _validate_symbol(raw: object) -> str:
    if not isinstance(raw, str):
        raise McpToolInputError("invalid_symbol", "股票代碼必須為字串。")
    sym = raw.strip().upper()
    if not _SYMBOL_RE.fullmatch(sym) or ".." in sym:
        raise McpToolInputError("invalid_symbol", f"不合法的股票代碼格式: {raw!r}")
    return sym


def _validate_symbol_list(raw: object, name: str, *, max_len: int, allow_empty: bool = False) -> list[str]:
    if not isinstance(raw, list):
        raise McpToolInputError("invalid_parameter", f"{name} 必須為股票代碼陣列。")
    if not allow_empty and len(raw) == 0:
        raise McpToolInputError("invalid_parameter", f"{name} 至少需包含 1 檔股票代碼。")
    if len(raw) > max_len:
        raise McpToolInputError("limit_exceeded", f"{name} 單次上限為 {max_len} 檔（目前傳入 {len(raw)} 檔）。")
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        sym = _validate_symbol(item)
        if sym not in seen:
            seen.add(sym)
            out.append(sym)
    return out


def _validate_label(raw: object) -> str:
    if raw is None or raw == "":
        return ""
    if not isinstance(raw, str):
        raise McpToolInputError("invalid_label", "label 必須為字串。")
    cleaned = "".join(ch for ch in raw.strip() if ord(ch) >= 32 and ord(ch) != 127)
    return cleaned[:MAX_LABEL_LEN]


def _validate_str_choice(raw: object, name: str, allowed: Sequence[str], *, default: str, code: str = "invalid_parameter") -> str:
    if raw is None:
        return default
    if not isinstance(raw, str) or raw not in allowed:
        raise McpToolInputError(code, f"不支援的 {name} 參數。")
    return raw


def _validate_sector_id(raw: object) -> str:
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise McpToolInputError("invalid_sector", "sector_id 必須為字串。")
    sec = raw.strip()
    if len(sec) > 80 or any(ord(c) < 32 or ord(c) == 127 for c in sec):
        raise McpToolInputError("invalid_sector", "不合法的 sector_id。")
    return sec


def _validate_filters(raw: object) -> list[dict[str, object]]:
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_FILTERS:
        raise McpToolInputError("invalid_filters", f"filters 必須為長度 <= {MAX_FILTERS} 的條件陣列。")
    validated: list[dict[str, object]] = []
    for item in raw:
        if not isinstance(item, dict) or not {"key", "op"} <= set(item) or set(item) - {"key", "op", "value"}:
            raise McpToolInputError("invalid_filters", "每條 filter 必須包含 key 與 op（選填 value）。")
        key = item["key"]
        op = item["op"]
        if not isinstance(key, str) or key not in FILTER_KEYS or op not in ALLOWED_FILTER_OPS:
            raise McpToolInputError("invalid_filters", f"不合法的篩選欄位或運算子: {key!r} / {op!r}")
        entry: dict[str, object] = {"key": key, "op": op}
        if op == "eq":
            val = item.get("value")
            if not isinstance(val, str) or not val.strip() or len(val) > 40 or any(ord(c) < 32 for c in val):
                raise McpToolInputError("invalid_filters", f"eq 條件的 value 必須為非空字串: {key}")
            entry["value"] = val.strip()
        elif op in ("gte", "lte", "gt", "lt"):
            val = item.get("value")
            if not _is_finite_num(val):
                raise McpToolInputError("invalid_filters", f"{op} 條件的 value 必須為有限數值: {key}")
            entry["value"] = float(val)
        elif item.get("value") is not None:
            raise McpToolInputError("invalid_filters", f"{op} 條件不應帶有 value: {key}")
        validated.append(entry)
    return validated


def screener_value(row: Mapping[str, object], key: str) -> object:
    if key in row:
        return row[key]
    indicators = row.get("indicators")
    if isinstance(indicators, Mapping):
        if key == "rs_new_high" and "rs_historical_high" in indicators:
            return indicators["rs_historical_high"]
        if key == "rs_today_high" and "rs_today_at_high" in indicators:
            return indicators["rs_today_at_high"]
        if key.startswith("close_above_sma"):
            period = key.removeprefix("close_above_sma")
            return indicators.get(f"price_above_sma{period}")
        return indicators.get(key)
    return None


def matches_screener_condition(row: Mapping[str, object], condition: Mapping[str, object]) -> bool:
    key = str(condition["key"])
    op = str(condition["op"])
    actual = screener_value(row, key)
    known = actual is not None
    if op == "unknown":
        return not known
    if op == "known":
        return known
    if op == "true":
        return actual is True
    if op == "false":
        return actual is False
    if not known:
        return False
    if op == "eq":
        return actual == condition.get("value")
    if not _is_finite_num(actual):
        return False
    target = condition.get("value")
    if not _is_finite_num(target):
        return False
    actual_f = float(actual)  # type: ignore[arg-type]
    target_f = float(target)  # type: ignore[arg-type]
    if op == "gte":
        return actual_f >= target_f
    if op == "lte":
        return actual_f <= target_f
    if op == "gt":
        return actual_f > target_f
    if op == "lt":
        return actual_f < target_f
    return False


def filter_screener_rows(
    stocks: Sequence[Mapping[str, object]],
    *,
    kind: str = "",
    mode: str = "all",
    sector_id: str = "",
    symbols: Sequence[str] | None = None,
    exclude_symbols: Sequence[str] | None = None,
    filters: Sequence[Mapping[str, object]] = (),
) -> list[dict[str, object]]:
    allowed_syms = set(symbols) if symbols is not None else None
    excluded_syms = set(exclude_symbols) if exclude_symbols else set()
    out: list[dict[str, object]] = []
    for row in stocks:
        sym = str(row.get("symbol") or "")
        if allowed_syms is not None and sym not in allowed_syms:
            continue
        if sym in excluded_syms:
            continue
        r_kind = str(row.get("kind") or "")
        if kind == "stock":
            if r_kind and r_kind not in ("common_stock", "adr", "reit", "stock"):
                continue
        elif kind == "etf":
            if r_kind not in ("etf", "etv", "ets", "etn"):
                continue
        elif kind == "fund_other":
            if r_kind not in ("fund", "sp", "pfd"):
                continue
        elif kind and r_kind != kind:
            continue

        if mode == "strong" and row.get("strong_match") is not True:
            continue
        if mode == "minervini":
            eff_pr = row.get("eff_pr")
            if (
                row.get("aligned") is not True
                or screener_value(row, "sma200_rising_1m") is not True
                or screener_value(row, "above_52w_low_25pct") is not True
                or screener_value(row, "within_52w_high_25pct") is not True
                or not _is_finite_num(eff_pr)
                or float(eff_pr) < 70  # type: ignore[arg-type]
            ):
                continue
        if mode == "rs_high" and row.get("rs_new_high") is not True:
            continue
        if mode == "aligned" and row.get("aligned") is not True:
            continue
        if sector_id:
            sec_ids = row.get("sector_ids")
            if not isinstance(sec_ids, Sequence) or sector_id not in sec_ids:
                continue
        if not all(matches_screener_condition(row, cond) for cond in filters):
            continue
        out.append(dict(row))
    return out


def sort_screener_rows(
    stocks: Sequence[Mapping[str, object]],
    sort_by: str = "strong_pr",
    rs_gains: Mapping[str, float | None] | None = None,
) -> list[dict[str, object]]:
    rows = [dict(r) for r in stocks]
    if sort_by == "symbol_asc":
        rows.sort(key=lambda r: str(r.get("symbol") or ""))
        return rows
    if sort_by in NUMERIC_SORT_SPECS:
        field, direction = NUMERIC_SORT_SPECS[sort_by]

        def _num_key(r: Mapping[str, object]) -> tuple[int, float, float, str]:
            val = screener_value(r, field)
            ok = _is_finite_num(val)
            eff = float(r["eff_pr"]) if _is_finite_num(r.get("eff_pr")) else -1.0  # type: ignore[arg-type]
            return (0 if ok else 1, direction * float(val) if ok else 0.0, -eff, str(r.get("symbol") or ""))  # type: ignore[arg-type]

        rows.sort(key=_num_key)
        return rows
    if sort_by == "rs_gain_desc" and rs_gains is not None:

        def _rs_key(r: Mapping[str, object]) -> tuple[int, float, int, float, str]:
            sym = str(r.get("symbol") or "")
            gain = rs_gains.get(sym)
            ok = _is_finite_num(gain)
            eff = float(r["eff_pr"]) if _is_finite_num(r.get("eff_pr")) else -1.0  # type: ignore[arg-type]
            strong = int(r.get("strong_match") is True)
            return (0 if ok else 1, -float(gain) if ok else 0.0, -strong, -eff, sym)  # type: ignore[arg-type]

        rows.sort(key=_rs_key)
        return rows
    if sort_by == "pr_desc":
        rows.sort(
            key=lambda r: (
                -(float(r["eff_pr"]) if _is_finite_num(r.get("eff_pr")) else -1.0),  # type: ignore[arg-type]
                -(1 if r.get("strong_match") is True else 0),
                str(r.get("symbol") or ""),
            )
        )
        return rows
    rows.sort(
        key=lambda r: (
            -(1 if r.get("strong_match") is True else 0),
            -(float(r["eff_pr"]) if _is_finite_num(r.get("eff_pr")) else -1.0),  # type: ignore[arg-type]
            str(r.get("symbol") or ""),
        )
    )
    return rows


def _normalize_base_url(raw: str | None) -> str:
    candidate = (raw or os.environ.get("STOCK_REPORT_PUBLIC_BASE_URL") or "http://127.0.0.1:8000").strip().rstrip("/")
    parsed = urlsplit(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "http://127.0.0.1:8000"
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"


def build_screener_deep_link(
    base_url: str,
    *,
    market: str,
    symbol: str = "",
    sector_id: str = "",
    symbols: Sequence[str] | None = None,
    exclude_symbols: Sequence[str] | None = None,
    label: str = "",
    kind: str = "",
    mode: str = "",
    sort_by: str = "",
    filters: Sequence[Mapping[str, object]] | None = None,
    rs_compare: Mapping[str, object] | None = None,
) -> str:
    params: list[tuple[str, str]] = [("market", market)]
    if sector_id:
        params.append(("sector", sector_id))
    if symbols:
        params.append(("symbols", ",".join(symbols[:MAX_SCREEN_SYMBOLS])))
    if exclude_symbols:
        params.append(("exclude", ",".join(exclude_symbols[:MAX_SCREEN_SYMBOLS])))
    if label:
        params.append(("label", label))
    if kind:
        params.append(("kind", kind))
    if mode:
        params.append(("mode", mode))
    if sort_by and sort_by != "strong_pr":
        params.append(("sort", sort_by))
    if filters:
        params.append(("filters", json.dumps(list(filters), ensure_ascii=False, separators=(",", ":"))))
    if rs_compare:
        if rs_compare.get("benchmark"):
            params.append(("rs_bench", str(rs_compare["benchmark"])))
        if rs_compare.get("first"):
            params.append(("rs_first", str(rs_compare["first"])))
        if rs_compare.get("second"):
            params.append(("rs_second", str(rs_compare["second"])))
        if rs_compare.get("min_gain_pct") is not None:
            params.append(("rs_min_gain", str(rs_compare["min_gain_pct"])))
        if rs_compare.get("require_non_decline"):
            params.append(("rs_non_decline", "1"))
    if symbol:
        params.append(("symbol", symbol))
    return f"{_normalize_base_url(base_url)}/screener/?{urlencode(params)}"


def _sanitize_daily_update_status(status_path: Path) -> dict[str, object] | None:
    if status_path.is_symlink() or not status_path.is_file():
        return None
    try:
        raw = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "unreadable_status_file"}
    if not isinstance(raw, Mapping):
        return None

    safe: dict[str, object] = {}
    for key in (
        "schema",
        "status",
        "stage",
        "delivery_mode",
        "started_at",
        "finished_at",
        "snapshot_id",
        "error_code",
        "reason_code",
    ):
        val = raw.get(key)
        if isinstance(val, str) and len(val) <= 120 and "/" not in val and "\\" not in val:
            safe[key] = val

    issue_codes = raw.get("issue_codes")
    if isinstance(issue_codes, list):
        safe["issue_codes"] = [
            {"code": str(item.get("code", ""))[:64], "role": str(item.get("role", ""))[:64]}
            for item in issue_codes[:10]
            if isinstance(item, Mapping)
        ]

    website = raw.get("website")
    if isinstance(website, Mapping):
        safe_web: dict[str, object] = {}
        for k in ("status", "snapshot_id"):
            v = website.get(k)
            if isinstance(v, str) and len(v) <= 120 and "/" not in v:
                safe_web[k] = v
        if isinstance(website.get("is_full_market_complete"), bool):
            safe_web["is_full_market_complete"] = website["is_full_market_complete"]
        web_mkts = website.get("markets")
        if isinstance(web_mkts, Mapping):
            safe_web["markets"] = {
                m: str(d)[:16] for m, d in web_mkts.items() if m in ALLOWED_MARKETS and isinstance(d, str)
            }
        reg = website.get("regression_summary")
        if isinstance(reg, Mapping) and isinstance(reg.get("markets"), Mapping):
            reg_mkts: dict[str, object] = {}
            for m, detail in reg["markets"].items():
                if m not in ALLOWED_MARKETS or not isinstance(detail, Mapping):
                    continue
                reg_mkts[m] = {
                    "truncated_count": int(detail.get("truncated_count", 0)) if type(detail.get("truncated_count")) is int else 0,
                    "dropped_count": int(detail.get("dropped_count", 0)) if type(detail.get("dropped_count")) is int else 0,
                    "missing_benchmarks": [
                        str(s) for s in (detail.get("missing_benchmarks") or [])[:5] if isinstance(s, str) and _SYMBOL_RE.fullmatch(s)
                    ],
                    "sample_symbols": [
                        str(s) for s in (detail.get("sample_symbols") or [])[:10] if isinstance(s, str) and _SYMBOL_RE.fullmatch(s)
                    ],
                }
            safe_web["regression_summary"] = {"markets": reg_mkts}
        safe["website"] = safe_web
    return safe


def _find_recent_turning_points(raw_bars: Sequence[Sequence[object]], lookback_days: int = 60) -> dict[str, object]:
    window: list[tuple[str, float]] = []
    for bar in raw_bars[-lookback_days:]:
        if len(bar) > 4 and bar[4] is not None:
            try:
                close_f = float(bar[4])  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            if math.isfinite(close_f) and close_f > 0:
                window.append((str(bar[0]), round(close_f, 4)))
    if not window:
        return {"window_high": None, "window_low": None, "swing_highs": [], "swing_lows": []}

    window_high = max(window, key=lambda item: (item[1], item[0]))
    window_low = min(window, key=lambda item: (item[1], item[0]))
    swing_highs: list[dict[str, object]] = []
    swing_lows: list[dict[str, object]] = []
    radius = 2
    for idx in range(radius, len(window) - radius):
        day, price = window[idx]
        neighbors = [window[j][1] for j in range(idx - radius, idx + radius + 1) if j != idx]
        if all(price > nb for nb in neighbors):
            swing_highs.append({"date": day, "close": price})
        if all(price < nb for nb in neighbors):
            swing_lows.append({"date": day, "close": price})
    return {
        "window_high": {"date": window_high[0], "close": window_high[1]},
        "window_low": {"date": window_low[0], "close": window_low[1]},
        "swing_highs": swing_highs[-5:],
        "swing_lows": swing_lows[-5:],
    }


def _compact_stock_summary(row: Mapping[str, object]) -> dict[str, object]:
    indicators = row.get("indicators") if isinstance(row.get("indicators"), Mapping) else {}
    return {
        "symbol": row.get("symbol"),
        "name": row.get("name"),
        "kind": row.get("kind"),
        "exchange": row.get("exchange"),
        "close": row.get("close"),
        "return_1": indicators.get("return_1") if isinstance(indicators, Mapping) else None,
        "return_20": indicators.get("return_20") if isinstance(indicators, Mapping) else None,
        "eff_pr": row.get("eff_pr"),
        "pr": row.get("pr"),
        "sample_pr": row.get("sample_pr"),
        "equity_eff_pr": row.get("equity_eff_pr"),
        "aligned": row.get("aligned"),
        "rs_new_high": row.get("rs_new_high"),
        "rs_today_at_high": indicators.get("rs_today_at_high") if isinstance(indicators, Mapping) else None,
        "rs_today_breakout": indicators.get("rs_today_breakout") if isinstance(indicators, Mapping) else None,
        "strong_match": row.get("strong_match"),
        "sma50": row.get("sma50"),
        "sma150": row.get("sma150"),
        "sma200": row.get("sma200"),
        "distance_sma50": indicators.get("distance_sma50") if isinstance(indicators, Mapping) else None,
        "atr14_pct": indicators.get("atr14_pct") if isinstance(indicators, Mapping) else None,
        "volume_ratio20": indicators.get("volume_ratio20") if isinstance(indicators, Mapping) else None,
        "market_cap": indicators.get("market_cap") if isinstance(indicators, Mapping) else None,
        "sector_names": row.get("sector_names", []),
    }


def _build_demo_bundle_in_dir(output_dir: Path) -> Path:
    snapshot = parse_snapshot(demo_snapshot())
    export = build_verification_export(snapshot)
    s_prs = sample_rankings(export)
    taxonomies = {}
    summaries = []
    metadata = {}
    for m_obj, v_mkt in zip(snapshot.markets, export.markets):
        sec_id = f"{m_obj.market.lower()}_demo_sector"
        sec_name = f"{m_obj.market} 示範科技族群"
        syms = [row.symbol for row in v_mkt.rows]
        tax = SectorTaxonomy(
            market=m_obj.market,
            version="demo-v1",
            source="synthetic-demo",
            symbol_sectors={sym: (sec_id,) for sym in syms},
            sector_names={sec_id: sec_name},
        )
        taxonomies[m_obj.market] = tax
        summaries.append(rank_market_sectors(v_mkt, tax, sample_prs=s_prs.get(m_obj.market, {}), min_members=1))
        metadata[m_obj.market] = {sym: {"name": sym, "venue": m_obj.market} for sym in syms}
    return export_web_bundle(
        output_dir / WEB_BUNDLE_FILENAME,
        snapshot=snapshot,
        export=export,
        metadata=metadata,
        taxonomies=taxonomies,
        summaries=tuple(summaries),
        sample_prs=s_prs,
        is_full_market_complete=False,
    )


TOOL_DEFINITIONS: tuple[dict[str, object], ...] = (
    {
        "name": "get_pipeline_status",
        "description": "唯讀查詢台美股最新資料交易日、快照版本、大盤近期轉折高低點參考日，以及每日更新管線健檢與異常診斷摘要（如 held_history_regression）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "enum": ["TW", "US"], "description": "選填單一市場（省略則同時回傳台美股）"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "describe_screener_schema",
        "description": "唯讀回傳系統支援的全部 30+ 個可篩選指標欄位定義、運算子、快速模式、排序鍵與官方三層族群清單，供組合複雜篩選條件。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "enum": ["TW", "US"], "default": "TW"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "get_top_sectors",
        "description": "唯讀查詢指定市場當日最強勢的大類（major）、中類（middle）或細粒度小類（small）族群排行與對應看盤深連結。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "enum": ["TW", "US"]},
                "level": {"type": "string", "enum": ["major", "middle", "small"], "default": "small"},
                "top_n": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
            "required": ["market"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "resolve_stocks",
        "description": "唯讀批次將股票代碼或中英文名稱片段模糊對齊至有效市場標的（用於校正同音字、確認動態題材成分股真實存在於母體）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "enum": ["TW", "US"]},
                "queries": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MAX_RESOLVE_QUERIES},
                "limit_per_query": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
            },
            "required": ["market", "queries"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "get_stock_detail",
        "description": "唯讀查詢單一或多檔個股（上限 30 檔）的完整確定性指標、均線結構、混排/純個股 PR 與三層族群歸屬（缺值嚴格保留 null）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "enum": ["TW", "US"]},
                "symbols": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MAX_DETAIL_SYMBOLS},
            },
            "required": ["market", "symbols"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "screen_stocks",
        "description": "唯讀執行多因子確定性選股（支援官方族群 sector_id、動態題材代碼陣列 symbols、通用 filters 條件陣列、Minervini 等模式與 12 種排序），並回傳無狀態看盤 Deep Link。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "enum": ["TW", "US"]},
                "kind": {"type": "string", "enum": list(ALLOWED_KINDS), "default": ""},
                "mode": {"type": "string", "enum": list(ALLOWED_MODES), "default": "all"},
                "sector_id": {"type": "string", "default": ""},
                "symbols": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_SCREEN_SYMBOLS},
                "exclude_symbols": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_SCREEN_SYMBOLS},
                "filters": {
                    "type": "array",
                    "maxItems": MAX_FILTERS,
                    "items": {
                        "type": "object",
                        "properties": {
                            "key": {"type": "string"},
                            "op": {"type": "string", "enum": list(ALLOWED_FILTER_OPS)},
                            "value": {},
                        },
                        "required": ["key", "op"],
                        "additionalProperties": False,
                    },
                },
                "sort_by": {"type": "string", "enum": list(ALLOWED_SORTS), "default": "strong_pr"},
                "label": {"type": "string", "maxLength": MAX_LABEL_LEN, "description": "選填看盤頁外部清單顯示標題（如：低軌衛星）"},
                "limit": {"type": "integer", "minimum": 1, "maximum": MAX_SCREEN_LIMIT, "default": 30},
            },
            "required": ["market"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "compare_relative_strength",
        "description": "唯讀比較兩交易日個股相對於大盤（IX0001/QQQ）或任意指定標的（如 2330/NVDA）的相對強弱（RS）改善幅度；省略日期時自動回傳基準近期轉折高低點參考日。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "enum": ["TW", "US"]},
                "benchmark": {"type": "string", "description": "比較基準代碼（省略則預設 IX0001 或 QQQ）"},
                "first_date": {"type": "string", "description": "起始交易日 YYYY-MM-DD（省略則回傳近期波段高低點候選日期）"},
                "second_date": {"type": "string", "description": "結束交易日 YYYY-MM-DD"},
                "lookback_days": {"type": "integer", "minimum": 10, "maximum": 252, "default": 60},
                "min_gain_pct": {"type": "number", "minimum": -100, "maximum": 10000},
                "require_non_decline": {"type": "boolean", "default": False},
                "symbols": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_SCREEN_SYMBOLS},
                "sector_id": {"type": "string", "default": ""},
                "filters": {"type": "array", "maxItems": MAX_FILTERS},
                "label": {"type": "string", "maxLength": MAX_LABEL_LEN},
                "limit": {"type": "integer", "minimum": 1, "maximum": MAX_SCREEN_LIMIT, "default": 30},
            },
            "required": ["market"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "get_stock_candles",
        "description": "唯讀批次讀取候選股（上限 200 檔 × 120 根交易日）還原 OHLCV 日 K 序列，供初篩後自算未預先內建的新指標（如波動率收縮 VCP、口袋支點等）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "enum": ["TW", "US"]},
                "symbols": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MAX_CANDLE_SYMBOLS},
                "bars": {"type": "integer", "minimum": MIN_CANDLE_BARS, "maximum": MAX_CANDLE_BARS, "default": 60},
            },
            "required": ["market", "symbols"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
)

_TOOL_NAMES = frozenset(t["name"] for t in TOOL_DEFINITIONS)


class ReadOnlyStockMcpServer:
    """Stateless, strictly read-only MCP tool dispatcher over an immutable output directory."""

    def __init__(self, *, output_dir: str | Path, base_url: str | None = None):
        self._output_dir = Path(output_dir)
        self._base_url = _normalize_base_url(base_url)

    def _bundle_path(self) -> Path:
        return resolve_bundle_path(self._output_dir)

    def handle_message(self, message: object) -> dict[str, object] | None:
        if not isinstance(message, Mapping) or message.get("jsonrpc") != "2.0":
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid JSON-RPC 2.0 request."}}

        has_id = "id" in message
        msg_id = message.get("id")
        if has_id and msg_id is not None and type(msg_id) not in (int, str):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid JSON-RPC request id."}}

        method = message.get("method")
        if not isinstance(method, str) or not method:
            return {"jsonrpc": "2.0", "id": msg_id if has_id else None, "error": {"code": -32600, "message": "Missing method."}}

        if not has_id:
            # Notifications (e.g. notifications/initialized, notifications/cancelled) produce no JSON-RPC response.
            return None

        params = message.get("params")
        if params is not None and not isinstance(params, Mapping):
            return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32602, "message": "params must be an object."}}
        params_map: Mapping[str, object] = params or {}

        try:
            result = self._dispatch_method(method, params_map)
            return {"jsonrpc": "2.0", "id": msg_id, "result": result}
        except _JsonRpcError as exc:
            return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": exc.code, "message": exc.message}}

    def _dispatch_method(self, method: str, params: Mapping[str, object]) -> dict[str, object]:
        if method == "initialize":
            requested = params.get("protocolVersion")
            negotiated = requested if isinstance(requested, str) and requested in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
            return {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    "100% read-only stock analytics MCP server. All numeric/boolean indicators are deterministic; "
                    "null means insufficient history or missing data (never treat null as 0 or false). Always report "
                    "the returned as_of market date and include deep_link when presenting stock results."
                ),
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": list(TOOL_DEFINITIONS)}
        if method == "tools/call":
            tool_name = params.get("name")
            if not isinstance(tool_name, str) or tool_name not in _TOOL_NAMES:
                raise _JsonRpcError(-32602, f"Unknown tool: {tool_name!r}")
            raw_args = params.get("arguments")
            if raw_args is None:
                raw_args = {}
            if not isinstance(raw_args, Mapping):
                raise _JsonRpcError(-32602, "Tool arguments must be an object.")
            try:
                payload = self.call_tool(tool_name, raw_args)
                return {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                    "isError": False,
                }
            except McpToolInputError as exc:
                return {
                    "content": [{"type": "text", "text": json.dumps({"error": exc.code, "message": exc.message}, ensure_ascii=False)}],
                    "isError": True,
                }
            except DataSourceError as exc:
                return {
                    "content": [{"type": "text", "text": json.dumps({"error": exc.code, "message": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                }
        raise _JsonRpcError(-32601, f"Method not found: {method}")

    def call_tool(self, name: str, arguments: Mapping[str, object]) -> dict[str, object]:
        if name == "get_pipeline_status":
            return self._tool_get_pipeline_status(arguments)
        if name == "describe_screener_schema":
            return self._tool_describe_screener_schema(arguments)
        if name == "get_top_sectors":
            return self._tool_get_top_sectors(arguments)
        if name == "resolve_stocks":
            return self._tool_resolve_stocks(arguments)
        if name == "get_stock_detail":
            return self._tool_get_stock_detail(arguments)
        if name == "screen_stocks":
            return self._tool_screen_stocks(arguments)
        if name == "compare_relative_strength":
            return self._tool_compare_relative_strength(arguments)
        if name == "get_stock_candles":
            return self._tool_get_stock_candles(arguments)
        raise McpToolInputError("unknown_tool", f"不支援的工具: {name}")

    def _tool_get_pipeline_status(self, args: Mapping[str, object]) -> dict[str, object]:
        target_markets = (_validate_market(args["market"]),) if args.get("market") is not None else ALLOWED_MARKETS
        bundle_path = self._bundle_path()
        conn = _connect_readonly(bundle_path)
        try:
            meta = _load_meta(conn)
            markets_out: dict[str, object] = {}
            for mkt in target_markets:
                if f"as_of_{mkt}" not in meta:
                    continue
                ver = load_screener_version(bundle_path, mkt)
                bench = meta.get(f"benchmark_{mkt}") or ""
                turning_points: dict[str, object] = {}
                if bench:
                    b_row = conn.execute(
                        "SELECT series_json FROM candles WHERE market = ? AND symbol = ?",
                        (mkt, bench),
                    ).fetchone()
                    if b_row is not None:
                        turning_points = _find_recent_turning_points(json.loads(b_row[0]), lookback_days=60)
                markets_out[mkt] = {
                    "as_of": ver["as_of"],
                    "benchmark": bench,
                    "ranking_status": meta.get(f"ranking_status_{mkt}") or "blocked_incomplete",
                    "recent_turning_points": turning_points,
                }
            status_summary = _sanitize_daily_update_status(bundle_path.parent / "daily-update-status.json")
            return {
                "source_id": meta.get("snapshot_id", ""),
                "cutoff": meta.get("cutoff", ""),
                "price_basis": meta.get("price_basis", ""),
                "is_demo": meta.get("is_demo") == "1",
                "is_full_market_complete": meta.get("is_full_market_complete") == "1",
                "markets": markets_out,
                "daily_update": status_summary,
            }
        finally:
            conn.close()

    def _tool_describe_screener_schema(self, args: Mapping[str, object]) -> dict[str, object]:
        market = _validate_market(args.get("market", "TW"))
        overview = load_screener_overview(self._bundle_path(), market)
        sectors = [
            {
                "sector_id": s["sector_id"],
                "name": s["name"],
                "level": s["level"],
                "member_count": s["member_count"],
                "active_count": s["active_count"],
            }
            for s in overview.get("sectors", [])
            if isinstance(s, Mapping)
        ]
        return {
            "market": market,
            "as_of": overview["as_of"],
            "source_id": overview["source_id"],
            "allowed_kinds": list(ALLOWED_KINDS),
            "allowed_modes": list(ALLOWED_MODES),
            "allowed_sorts": list(ALLOWED_SORTS),
            "allowed_filter_ops": list(ALLOWED_FILTER_OPS),
            "filter_fields": list(FILTER_SCHEMA_CATALOG),
            "sectors": sectors,
        }

    def _tool_get_top_sectors(self, args: Mapping[str, object]) -> dict[str, object]:
        market = _validate_market(args.get("market"))
        level = _validate_str_choice(args.get("level"), "level", ALLOWED_LEVELS, default="small", code="invalid_level")
        top_n = _validate_int(args.get("top_n"), "top_n", 1, 50, default=10)
        overview = load_screener_overview(self._bundle_path(), market)
        rows = [dict(s) for s in overview.get("sectors", []) if isinstance(s, Mapping) and s.get("level") == level]
        rows.sort(
            key=lambda s: (
                s.get("rank") is None,
                s.get("rank") if s.get("rank") is not None else 999999,
                -(float(s["composite_score"]) if _is_finite_num(s.get("composite_score")) else -1.0),
                str(s.get("sector_id") or ""),
            )
        )
        selected = []
        for s in rows[:top_n]:
            sec_id = str(s.get("sector_id") or "")
            selected.append(
                {
                    "sector_id": sec_id,
                    "name": s.get("name"),
                    "level": level,
                    "rank": s.get("rank"),
                    "member_count": s.get("member_count"),
                    "active_count": s.get("active_count"),
                    "strong_count": s.get("strong_count"),
                    "strong_ratio": s.get("strong_ratio"),
                    "avg_pr": s.get("avg_pr"),
                    "composite_score": s.get("composite_score"),
                    "deep_link": build_screener_deep_link(self._base_url, market=market, sector_id=sec_id),
                }
            )
        return {
            "market": market,
            "as_of": overview["as_of"],
            "source_id": overview["source_id"],
            "level": level,
            "sectors": selected,
        }

    def _tool_resolve_stocks(self, args: Mapping[str, object]) -> dict[str, object]:
        market = _validate_market(args.get("market"))
        queries = args.get("queries")
        if not isinstance(queries, list) or not (1 <= len(queries) <= MAX_RESOLVE_QUERIES):
            raise McpToolInputError("invalid_queries", f"queries 必須為 1 到 {MAX_RESOLVE_QUERIES} 筆字串陣列。")
        limit_per = _validate_int(args.get("limit_per_query"), "limit_per_query", 1, 10, default=5)
        overview = load_screener_overview(self._bundle_path(), market)
        stocks: list[Mapping[str, object]] = overview.get("stocks", [])  # type: ignore[assignment]

        results: dict[str, list[dict[str, object]]] = {}
        for raw_q in queries:
            if not isinstance(raw_q, str) or not raw_q.strip():
                raise McpToolInputError("invalid_queries", "每筆 query 必須為非空字串。")
            q = raw_q.strip()
            q_low = q.lower()
            scored: list[tuple[int, int, Mapping[str, object]]] = []
            for idx, row in enumerate(stocks):
                sym = str(row.get("symbol") or "")
                name = str(row.get("name") or "")
                sym_low = sym.lower()
                name_low = name.lower()
                if sym_low == q_low or name_low == q_low:
                    scored.append((0, idx, row))
                elif sym_low.startswith(q_low) or name_low.startswith(q_low):
                    scored.append((1, idx, row))
                elif q_low in sym_low or q_low in name_low:
                    scored.append((2, idx, row))
            scored.sort(key=lambda item: (item[0], item[1]))
            results[q] = [
                {
                    "symbol": item[2].get("symbol"),
                    "name": item[2].get("name"),
                    "kind": item[2].get("kind"),
                    "exchange": item[2].get("exchange"),
                    "eff_pr": item[2].get("eff_pr"),
                    "sector_ids": item[2].get("leaf_sector_ids", item[2].get("sector_ids", [])),
                    "sector_names": item[2].get("sector_names", []),
                }
                for item in scored[:limit_per]
            ]
        return {
            "market": market,
            "as_of": overview["as_of"],
            "source_id": overview["source_id"],
            "results": results,
        }

    def _tool_get_stock_detail(self, args: Mapping[str, object]) -> dict[str, object]:
        market = _validate_market(args.get("market"))
        symbols = _validate_symbol_list(args.get("symbols"), "symbols", max_len=MAX_DETAIL_SYMBOLS)
        overview = load_screener_overview(self._bundle_path(), market)
        by_symbol = {str(r["symbol"]).upper(): r for r in overview.get("stocks", []) if isinstance(r, Mapping) and "symbol" in r}
        found = []
        missing = []
        for sym in symbols:
            row = by_symbol.get(sym)
            if row is None:
                missing.append(sym)
                continue
            found.append(
                {
                    "symbol": row.get("symbol"),
                    "name": row.get("name"),
                    "kind": row.get("kind"),
                    "exchange": row.get("exchange"),
                    "close": row.get("close"),
                    "sma50": row.get("sma50"),
                    "sma150": row.get("sma150"),
                    "sma200": row.get("sma200"),
                    "close_above_sma50": row.get("close_above_sma50"),
                    "close_above_sma150": row.get("close_above_sma150"),
                    "close_above_sma200": row.get("close_above_sma200"),
                    "aligned": row.get("aligned"),
                    "pr": row.get("pr"),
                    "sample_pr": row.get("sample_pr"),
                    "eff_pr": row.get("eff_pr"),
                    "equity_pr": row.get("equity_pr"),
                    "equity_sample_pr": row.get("equity_sample_pr"),
                    "equity_eff_pr": row.get("equity_eff_pr"),
                    "rs_new_high": row.get("rs_new_high"),
                    "rs_high_date": row.get("rs_high_date"),
                    "strong_match": row.get("strong_match"),
                    "sector_ids": row.get("sector_ids", []),
                    "sector_names": row.get("sector_names", []),
                    "sector_paths": row.get("sector_paths", []),
                    "indicators": row.get("indicators", {}),
                    "deep_link": build_screener_deep_link(self._base_url, market=market, symbol=sym),
                }
            )
        return {
            "market": market,
            "as_of": overview["as_of"],
            "source_id": overview["source_id"],
            "stocks": found,
            "unknown_symbols": missing,
        }

    def _tool_screen_stocks(self, args: Mapping[str, object]) -> dict[str, object]:
        market = _validate_market(args.get("market"))
        kind = _validate_str_choice(args.get("kind"), "kind", ALLOWED_KINDS, default="")
        mode = _validate_str_choice(args.get("mode"), "mode", ALLOWED_MODES, default="all")
        sector_id = _validate_sector_id(args.get("sector_id"))
        sort_by = _validate_str_choice(args.get("sort_by"), "sort_by", ALLOWED_SORTS, default="strong_pr")
        symbols = (
            _validate_symbol_list(args["symbols"], "symbols", max_len=MAX_SCREEN_SYMBOLS)
            if args.get("symbols") is not None
            else None
        )
        exclude_symbols = (
            _validate_symbol_list(args["exclude_symbols"], "exclude_symbols", max_len=MAX_SCREEN_SYMBOLS, allow_empty=True)
            if args.get("exclude_symbols") is not None
            else None
        )
        filters = _validate_filters(args.get("filters"))
        label = _validate_label(args.get("label"))
        limit = _validate_int(args.get("limit"), "limit", 1, MAX_SCREEN_LIMIT, default=30)

        overview = load_screener_overview(self._bundle_path(), market)
        matched = filter_screener_rows(
            overview.get("stocks", []),  # type: ignore[arg-type]
            kind=kind,
            mode=mode,
            sector_id=sector_id,
            symbols=symbols,
            exclude_symbols=exclude_symbols,
            filters=filters,
        )
        ordered = sort_screener_rows(matched, sort_by=sort_by)
        top_rows = [_compact_stock_summary(r) for r in ordered[:limit]]
        first_sym = str(top_rows[0]["symbol"]) if top_rows else ""
        deep_link = build_screener_deep_link(
            self._base_url,
            market=market,
            symbol=first_sym,
            sector_id=sector_id,
            symbols=symbols,
            exclude_symbols=exclude_symbols,
            label=label,
            kind=kind,
            mode=mode,
            sort_by=sort_by,
            filters=filters,
        )
        return {
            "market": market,
            "as_of": overview["as_of"],
            "source_id": overview["source_id"],
            "is_demo": overview["is_demo"],
            "ranking_status": overview["ranking_status"],
            "applied": {
                "kind": kind,
                "mode": mode,
                "sector_id": sector_id,
                "symbols_count": len(symbols) if symbols is not None else None,
                "label": label,
                "filters": filters,
                "sort_by": sort_by,
            },
            "total_matched": len(ordered),
            "returned_count": len(top_rows),
            "deep_link": deep_link,
            "stocks": top_rows,
        }

    def _tool_compare_relative_strength(self, args: Mapping[str, object]) -> dict[str, object]:
        market = _validate_market(args.get("market"))
        bundle_path = self._bundle_path()
        overview = load_screener_overview(bundle_path, market)
        default_bench = str(overview.get("benchmark") or ("IX0001" if market == "TW" else "QQQ"))
        benchmark = _validate_symbol(args["benchmark"]) if args.get("benchmark") else default_bench
        lookback_days = _validate_int(args.get("lookback_days"), "lookback_days", 10, 252, default=60)

        first_raw = args.get("first_date")
        second_raw = args.get("second_date")
        if not first_raw or not second_raw:
            conn = _connect_readonly(bundle_path)
            try:
                meta = _load_meta(conn)
                sessions_list: list[str] = json.loads(meta.get(f"sessions_{market}", "[]"))
                b_row = conn.execute(
                    "SELECT series_json FROM candles WHERE market = ? AND symbol = ?",
                    (market, benchmark),
                ).fetchone()
                if b_row is None:
                    raise McpToolInputError("invalid_benchmark", f"市場 {market} 中找不到基準標的 {benchmark}。")
                raw_bars = json.loads(b_row[0])
                return {
                    "mode": "turning_points_preview",
                    "market": market,
                    "as_of": overview["as_of"],
                    "source_id": overview["source_id"],
                    "benchmark": benchmark,
                    "turning_points": _find_recent_turning_points(raw_bars, lookback_days=lookback_days),
                    "available_sessions_tail": sessions_list[-lookback_days:],
                }
            finally:
                conn.close()

        if (
            not isinstance(first_raw, str)
            or not isinstance(second_raw, str)
            or not _ISO_DATE_RE.fullmatch(first_raw)
            or not _ISO_DATE_RE.fullmatch(second_raw)
        ):
            raise McpToolInputError("invalid_dates", "first_date 與 second_date 必須為 YYYY-MM-DD 格式。")
        try:
            first_d = date.fromisoformat(first_raw)
            second_d = date.fromisoformat(second_raw)
        except ValueError as exc:
            raise McpToolInputError("invalid_dates", "無效的日曆日期。") from exc

        min_gain_raw = args.get("min_gain_pct")
        min_gain_frac: Fraction | None = None
        if min_gain_raw is not None:
            if not _is_finite_num(min_gain_raw) or not (-100.0 <= float(min_gain_raw) <= 10000.0):  # type: ignore[arg-type]
                raise McpToolInputError("invalid_min_gain", "min_gain_pct 必須介於 -100 到 10000 之間。")
            min_gain_frac = Fraction(str(float(min_gain_raw)))  # type: ignore[arg-type]

        req_non_decline = args.get("require_non_decline", False)
        if type(req_non_decline) is not bool:
            raise McpToolInputError("invalid_parameter", "require_non_decline 必須為布林值。")

        symbols = (
            _validate_symbol_list(args["symbols"], "symbols", max_len=MAX_SCREEN_SYMBOLS)
            if args.get("symbols") is not None
            else None
        )
        sector_id = _validate_sector_id(args.get("sector_id"))
        filters = _validate_filters(args.get("filters"))
        label = _validate_label(args.get("label"))
        limit = _validate_int(args.get("limit"), "limit", 1, MAX_SCREEN_LIMIT, default=30)

        try:
            if symbols is not None:
                rs_result, cache_hit = self._compute_subset_rs_comparison(
                    bundle_path,
                    market=market,
                    benchmark=benchmark,
                    first=first_d,
                    second=second_d,
                    symbols=symbols,
                    min_gain_pct=min_gain_frac,
                    require_stock_non_decline=req_non_decline,
                ), False
            else:
                rs_result, cache_hit = self._cached_full_rs_comparison(
                    bundle_path,
                    market=market,
                    benchmark=benchmark,
                    first=first_d,
                    second=second_d,
                    min_gain_pct=min_gain_frac,
                    require_stock_non_decline=req_non_decline,
                )
        except SwingConfigurationError as exc:
            raise McpToolInputError(exc.code, str(exc)) from exc

        matches_map: Mapping[str, bool | None] = rs_result["matches"]  # type: ignore[assignment]
        rs_gains_map: Mapping[str, float | None] = rs_result["rs_gains"]  # type: ignore[assignment]
        stk_changes_map: Mapping[str, float | None] = rs_result["stock_changes"]  # type: ignore[assignment]

        passed_rows = [
            r for r in overview.get("stocks", []) if isinstance(r, Mapping) and matches_map.get(str(r.get("symbol"))) is True
        ]
        filtered = filter_screener_rows(
            passed_rows,
            sector_id=sector_id,
            symbols=symbols,
            filters=filters,
        )
        ordered = sort_screener_rows(filtered, sort_by="rs_gain_desc", rs_gains=rs_gains_map)
        out_rows = []
        for r in ordered[:limit]:
            sym = str(r["symbol"])
            summary = _compact_stock_summary(r)
            summary["rs_gain_pct"] = rs_gains_map.get(sym)
            summary["period_stock_change_pct"] = stk_changes_map.get(sym)
            out_rows.append(summary)

        rs_cfg = {
            "benchmark": benchmark,
            "first": first_d.isoformat(),
            "second": second_d.isoformat(),
            "min_gain_pct": None if min_gain_frac is None else float(min_gain_frac),
            "require_non_decline": req_non_decline,
        }
        deep_link = build_screener_deep_link(
            self._base_url,
            market=market,
            symbol=str(out_rows[0]["symbol"]) if out_rows else "",
            sector_id=sector_id,
            symbols=symbols,
            label=label,
            sort_by="rs_gain_desc",
            filters=filters,
            rs_compare=rs_cfg,
        )
        return {
            "mode": "comparison",
            "market": market,
            "as_of": overview["as_of"],
            "source_id": rs_result["source_id"],
            "benchmark": benchmark,
            "first_date": first_d.isoformat(),
            "second_date": second_d.isoformat(),
            "benchmark_change_pct": rs_result["benchmark_change_pct"],
            "cache_hit": cache_hit,
            "match_count": len(ordered),
            "returned_count": len(out_rows),
            "deep_link": deep_link,
            "stocks": out_rows,
        }

    def _cached_full_rs_comparison(
        self,
        bundle_path: Path,
        *,
        market: str,
        benchmark: str,
        first: date,
        second: date,
        min_gain_pct: Fraction | None,
        require_stock_non_decline: bool,
    ) -> tuple[dict[str, object], bool]:
        st = bundle_path.stat()
        key = (
            str(bundle_path.resolve()),
            st.st_ino,
            st.st_mtime_ns,
            st.st_size,
            market,
            benchmark,
            first.isoformat(),
            second.isoformat(),
            str(min_gain_pct) if min_gain_pct is not None else None,
            require_stock_non_decline,
        )
        with _RS_COMPARE_CACHE_LOCK:
            cached = _RS_COMPARE_CACHE.get(key)
            if cached is not None:
                _RS_COMPARE_CACHE.move_to_end(key)
                return dict(cached), True
        computed = load_bundle_rs_comparison(
            bundle_path,
            market,
            benchmark,
            first,
            second,
            min_gain_pct=min_gain_pct,
            require_stock_non_decline=require_stock_non_decline,
        )
        with _RS_COMPARE_CACHE_LOCK:
            _RS_COMPARE_CACHE[key] = computed
            _RS_COMPARE_CACHE.move_to_end(key)
            while len(_RS_COMPARE_CACHE) > _RS_CACHE_MAX:
                _RS_COMPARE_CACHE.popitem(last=False)
        return dict(computed), False

    def is_uncached_full_rs_call(self, message: Mapping[str, object]) -> bool:
        """Check whether a JSON-RPC request triggers an uncached full-market RS scan (for rate limiting)."""
        if message.get("method") != "tools/call":
            return False
        params = message.get("params")
        if not isinstance(params, Mapping) or params.get("name") != "compare_relative_strength":
            return False
        args = params.get("arguments")
        if not isinstance(args, Mapping):
            return False
        if not args.get("first_date") or not args.get("second_date") or args.get("symbols") is not None:
            return False
        try:
            bundle_path = self._bundle_path()
            st = bundle_path.stat()
            market = _validate_market(args.get("market"))
            overview = load_screener_overview(bundle_path, market)
            default_bench = str(overview.get("benchmark") or ("IX0001" if market == "TW" else "QQQ"))
            benchmark = _validate_symbol(args["benchmark"]) if args.get("benchmark") else default_bench
            min_gain_raw = args.get("min_gain_pct")
            min_gain_str = str(Fraction(str(float(min_gain_raw)))) if _is_finite_num(min_gain_raw) else None  # type: ignore[arg-type]
            key = (
                str(bundle_path.resolve()),
                st.st_ino,
                st.st_mtime_ns,
                st.st_size,
                market,
                benchmark,
                str(args["first_date"]),
                str(args["second_date"]),
                min_gain_str,
                bool(args.get("require_non_decline", False)),
            )
            with _RS_COMPARE_CACHE_LOCK:
                return key not in _RS_COMPARE_CACHE
        except Exception:
            return False

    def _compute_subset_rs_comparison(
        self,
        bundle_path: Path,
        *,
        market: str,
        benchmark: str,
        first: date,
        second: date,
        symbols: Sequence[str],
        min_gain_pct: Fraction | None,
        require_stock_non_decline: bool,
    ) -> dict[str, object]:
        if first >= second:
            raise SwingConfigurationError("invalid_dates", "Choose ordered market-session dates.")
        first_iso, second_iso = first.isoformat(), second.isoformat()
        conn = _connect_readonly(bundle_path)
        try:
            meta = _load_meta(conn)
            sessions_set = set(json.loads(meta.get(f"sessions_{market}", "[]")))
            if first_iso not in sessions_set or second_iso not in sessions_set:
                raise SwingConfigurationError("invalid_dates", "Both dates must be market sessions.")
            b_row = conn.execute(
                "SELECT s.listed_on, c.series_json FROM stocks s JOIN candles c "
                "ON s.market = c.market AND s.symbol = c.symbol WHERE s.market = ? AND s.symbol = ?",
                (market, benchmark),
            ).fetchone()
            if b_row is None:
                raise SwingConfigurationError("invalid_benchmark", "Choose a benchmark from this market.")
            b1, b2 = _closes_on_two_dates(b_row[1], first_iso, second_iso, b_row[0], allow_zero_volume=benchmark == meta.get(f"benchmark_{market}"))
            if b1 is None or b2 is None or b1 <= 0 or b2 <= 0:
                raise SwingConfigurationError("benchmark_missing_price", "Benchmark lacks closing prices on selected dates.")

            placeholders = ",".join("?" for _ in symbols)
            rows = conn.execute(
                f"SELECT s.symbol, s.listed_on, c.series_json FROM stocks s JOIN candles c "
                f"ON s.market = c.market AND s.symbol = c.symbol "
                f"WHERE s.market = ? AND s.symbol IN ({placeholders}) ORDER BY s.symbol",
                (market, *symbols),
            ).fetchall()
            matches: dict[str, bool | None] = {}
            rs_gains: dict[str, float | None] = {}
            stk_changes: dict[str, float | None] = {}
            for sym, listed_on, series_json in rows:
                s1, s2 = _closes_on_two_dates(series_json, first_iso, second_iso, listed_on, allow_zero_volume=sym == meta.get(f"benchmark_{market}"))
                matched, rs_g, stk_g = compare_two_date_rs(
                    s1,
                    s2,
                    b1,
                    b2,
                    min_gain_pct=min_gain_pct,
                    require_stock_non_decline=require_stock_non_decline,
                )
                matches[sym] = matched
                rs_gains[sym] = rs_g
                stk_changes[sym] = stk_g
            return {
                "source_id": meta["snapshot_id"],
                "benchmark_change_pct": round(float(((b2 / b1) - 1) * 100), 2),
                "matches": matches,
                "rs_gains": rs_gains,
                "stock_changes": stk_changes,
            }
        finally:
            conn.close()

    def _tool_get_stock_candles(self, args: Mapping[str, object]) -> dict[str, object]:
        market = _validate_market(args.get("market"))
        symbols = _validate_symbol_list(args.get("symbols"), "symbols", max_len=MAX_CANDLE_SYMBOLS)
        bars = _validate_int(args.get("bars"), "bars", MIN_CANDLE_BARS, MAX_CANDLE_BARS, default=60)
        bundle_path = self._bundle_path()
        conn = _connect_readonly(bundle_path)
        try:
            meta = _load_meta(conn)
            if f"as_of_{market}" not in meta:
                raise DataSourceError("data_unavailable", f"Market {market} unavailable in bundle.")
            placeholders = ",".join("?" for _ in symbols)
            rows = conn.execute(
                f"SELECT s.symbol, s.name, s.kind, s.listed_on, c.series_json "
                f"FROM stocks s JOIN candles c ON s.market = c.market AND s.symbol = c.symbol "
                f"WHERE s.market = ? AND s.symbol IN ({placeholders})",
                (market, *symbols),
            ).fetchall()
            found: dict[str, dict[str, object]] = {}
            for sym, name, kind, listed_on, series_json in rows:
                raw_bars = json.loads(series_json)[-bars:]
                parsed_bars = []
                for bar in raw_bars:
                    has_ohlcv = bool(bar[6]) if len(bar) > 6 else False
                    has_vol = bool(bar[8]) if len(bar) > 8 else has_ohlcv
                    raw_vol = bar[5] if len(bar) > 5 else None
                    vol_val: float | None = None
                    if has_vol and _is_finite_num(raw_vol) and float(raw_vol) >= 0:  # type: ignore[arg-type]
                        vol_val = float(raw_vol)  # type: ignore[arg-type]
                    parsed_bars.append(
                        {
                            "date": bar[0],
                            "open": float(bar[1]),
                            "high": float(bar[2]),
                            "low": float(bar[3]),
                            "close": float(bar[4]),
                            "volume": vol_val,
                            "source_ohlcv": has_ohlcv,
                        }
                    )
                found[sym] = {
                    "name": name,
                    "kind": kind,
                    "listed_on": listed_on,
                    "candles": parsed_bars,
                }
            unknown = [s for s in symbols if s not in found]
            return {
                "market": market,
                "as_of": meta[f"as_of_{market}"],
                "source_id": meta["snapshot_id"],
                "price_basis": meta.get("price_basis", ""),
                "bars_requested": bars,
                "series": found,
                "unknown_symbols": unknown,
            }
        finally:
            conn.close()


def run_stdio_server(server: ReadOnlyStockMcpServer, stdin=None, stdout=None) -> int:
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout
    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            resp: dict[str, object] | None = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error."},
            }
        else:
            resp = server.handle_message(msg)
        if resp is not None:
            out_stream.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out_stream.flush()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only MCP stdio server for Daily Stock Report.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory containing daily-web-bundle.sqlite3 (defaults to STOCK_REPORT_OUTPUT_DIR or data/local/outputs).",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run against an ephemeral synthetic demo SQLite bundle without touching local market data.",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default=None,
        help="Public website base URL for generated screener deep links.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.demo:
        with tempfile.TemporaryDirectory(prefix="stock-mcp-demo-") as tmp_dir:
            tmp_path = Path(tmp_dir)
            _build_demo_bundle_in_dir(tmp_path)
            server = ReadOnlyStockMcpServer(output_dir=tmp_path, base_url=args.base_url)
            return run_stdio_server(server)

    out_dir = args.output_dir or Path(os.environ.get("STOCK_REPORT_OUTPUT_DIR") or "data/local/outputs")
    server = ReadOnlyStockMcpServer(output_dir=out_dir, base_url=args.base_url)
    return run_stdio_server(server)


if __name__ == "__main__":
    raise SystemExit(main())
