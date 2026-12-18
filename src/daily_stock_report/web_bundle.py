"""Fast, symlink-safe SQLite bundle writer/reader for daily TW + US screener and chart UI."""

import base64
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from fractions import Fraction
import json
import math
import os
import re
from pathlib import Path
import sqlite3
import tempfile
import threading
from urllib.parse import parse_qs, quote, urlsplit

from .candles import is_zero_volume_source_bar
from .market_data.acquisition_io import DataSourceError
from .market_data.tw_event_audit import REPORTS, VERIFIED_THROUGH, pending_events
from .models import Bar, Filters, Instrument, Market, PriceSeries, Session, Snapshot
from .momentum import Contraction, RangeLimit, daily_price_windows, daily_volatility
from .rs import MIXED_EXCLUDED_KINDS, compare_two_date_rs
from .sectors import MarketSectorSummary, SectorTaxonomy, is_strong_member, rank_market_sectors
from .verification import (
    PURE_EQUITY_KINDS,
    MovingAverageColumns,
    RsLineHistory,
    VerificationExport,
    VerificationMarket,
    VerificationSecurity,
    build_verification_export,
    sample_rankings,
)
from .technical_indicators import INDICATOR_VERSION, compute_daily_indicators
from .sector_hierarchy import HIERARCHY_VERSION, enrich_hierarchy, sector_path

WEB_BUNDLE_VERSION = "web-bundle-v5"
WEB_BUNDLE_FILENAME = "daily-web-bundle.sqlite3"


@dataclass(frozen=True)
class ExtraInstrument:
    """Additional tradeable security merged into mixed-universe PR, sectors, and screener."""

    symbol: str
    kind: str
    name: str
    exchange: str
    listed_on: date | None
    closes: Mapping[date, Fraction]
    sector_ids: tuple[str, ...]
    sector_names: Mapping[str, str]
    market_cap: float | int | None = None


class BundleSourceChangedError(ValueError):
    """Raised when a client's expected source_id no longer matches the bundle snapshot."""

_VENUE_LABELS = {
    "TWSE": "上市",
    "TSE": "上市",
    "TPEx": "上櫃",
    "OTC": "上櫃",
    "TIB": "上市（創新板）",
    "ESB": "興櫃",
    "emerging": "興櫃",
    "XNAS": "Nasdaq",
    "XNYS": "NYSE",
    "XASE": "NYSE American",
    "ARCX": "NYSE Arca",
    "BATS": "Cboe BZX",
}


def _symbol_from_tw_record(path: Path, request_url: str) -> str | None:
    if request_url:
        parsed = urlsplit(request_url)
        if "/candles/" in parsed.path:
            candidate = parsed.path.rstrip("/").rsplit("/", 1)[-1].strip()
            if candidate:
                return candidate
        qs = parse_qs(parsed.query)
        for key in ("data_id", "stock_id", "symbol"):
            vals = qs.get(key)
            if vals and vals[0].strip():
                return vals[0].strip()
    parts = path.stem.split("-")
    if len(parts) >= 3 and parts[0] == "prices" and parts[1].strip():
        return parts[1].strip()
    return None


def _valid_positive_float(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num <= 0:
        return None
    return num


def _decode_raw_json(path: Path) -> Mapping | None:
    if path.is_symlink() or not path.is_file():
        return None
    rec = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(rec, dict) and isinstance(rec.get("raw_base64"), str):
        return json.loads(base64.b64decode(rec["raw_base64"]).decode("utf-8"))
    return rec if isinstance(rec, dict) else None


def extract_tw_raw_ohlcv(
    *price_dirs: str | Path | None,
) -> dict[str, dict[str, tuple[float, float, float, float, float | None]]]:
    """Extract raw TW (open, high, low, close, volume) per symbol/date from cached chunk directories."""
    ohlcv: dict[str, dict[str, tuple[float, float, float, float, float | None]]] = {}
    for directory in price_dirs:
        if directory is None:
            continue
        pdir = Path(directory)
        if pdir.is_symlink() or not pdir.is_dir():
            continue
        for path in sorted((*pdir.glob("prices-*.json"), *pdir.glob("taiex-*.json"))):
            if path.name.endswith(".absence.json") or path.is_symlink():
                continue
            outer = json.loads(path.read_text(encoding="utf-8"))
            payload = (
                json.loads(base64.b64decode(outer["raw_base64"]).decode("utf-8"))
                if isinstance(outer.get("raw_base64"), str)
                else outer
            )
            sym = _symbol_from_tw_record(path, str(outer.get("request_url") or ""))
            if path.name.startswith("taiex-") or sym == "TAIEX" or (isinstance(payload, dict) and payload.get("symbol") == "IX0001"):
                sym = "IX0001"
            if not sym:
                continue
            rows = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                continue
            sym_map = ohlcv.setdefault(sym, {})
            for item in rows:
                if not isinstance(item, dict):
                    continue
                day = item.get("date")
                if not isinstance(day, str):
                    continue
                o = _valid_positive_float(item.get("open"))
                h = _valid_positive_float(item.get("high", item.get("max")))
                low_v = _valid_positive_float(item.get("low", item.get("min")))
                c = _valid_positive_float(item.get("close"))
                if o is None or h is None or low_v is None or c is None:
                    continue
                vol_raw = item.get("volume", item.get("Trading_Volume"))
                try:
                    vol = float(vol_raw) if vol_raw is not None and not isinstance(vol_raw, bool) and math.isfinite(float(vol_raw)) and float(vol_raw) >= 0 else None
                except (TypeError, ValueError):
                    vol = None
                sym_map[day] = (o, h, low_v, c, vol)
        for path in sorted(pdir.glob("day-*.json")):
            if path.is_symlink() or not path.is_file():
                continue
            outer = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(outer, dict) or outer.get("schema") != "tw-daily-batch-v1":
                continue
            day = outer.get("date")
            bars = outer.get("bars")
            if not isinstance(day, str) or not isinstance(bars, dict):
                continue
            for sym, entry in bars.items():
                if not isinstance(sym, str) or not sym or not isinstance(entry, dict) or entry.get("status") != "ok":
                    continue
                o = _valid_positive_float(entry.get("open", entry.get("close")))
                h = _valid_positive_float(entry.get("high"))
                low_v = _valid_positive_float(entry.get("low"))
                c = _valid_positive_float(entry.get("close"))
                if o is None or h is None or low_v is None or c is None:
                    continue
                vol_raw = entry.get("volume")
                try:
                    vol = float(vol_raw) if vol_raw is not None and not isinstance(vol_raw, bool) and math.isfinite(float(vol_raw)) and float(vol_raw) >= 0 else None
                except (TypeError, ValueError):
                    vol = None
                ohlcv.setdefault(sym, {})[day] = (o, h, low_v, c, vol)
    return ohlcv


def extract_us_raw_ohlcv(us_dir: str | Path) -> dict[str, dict[str, tuple[float, float, float, float, float | None]]]:
    """Extract raw US (open, high, low, close, volume) per symbol/date from cached Massive grouped daily files."""
    udir = Path(us_dir)
    ohlcv: dict[str, dict[str, tuple[float, float, float, float, float | None]]] = {}
    if udir.is_symlink() or not udir.is_dir():
        return ohlcv
    for path in sorted(udir.glob("day-*.json")):
        if path.is_symlink() or not path.is_file():
            continue
        day = path.stem[4:]
        payload = _decode_raw_json(path)
        rows = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            continue
        for item in rows:
            if not isinstance(item, dict):
                continue
            sym = item.get("T")
            if not isinstance(sym, str) or not sym:
                continue
            o = _valid_positive_float(item.get("o"))
            h = _valid_positive_float(item.get("h"))
            low_v = _valid_positive_float(item.get("l"))
            c = _valid_positive_float(item.get("c"))
            if o is None or h is None or low_v is None or c is None:
                continue
            vol_raw = item.get("v")
            try:
                vol = float(vol_raw) if vol_raw is not None and not isinstance(vol_raw, bool) and math.isfinite(float(vol_raw)) and float(vol_raw) >= 0 else None
            except (TypeError, ValueError):
                vol = None
            ohlcv.setdefault(sym, {})[day] = (o, h, low_v, c, vol)
    return ohlcv


def _round_price(value: float) -> str:
    formatted = f"{value:.4f}".rstrip("0").rstrip(".")
    return formatted or "0"


def _serialize_source_volume(value: int | float) -> int | float:
    """Keep integer rounding for volumes >= 1 and preserve positive fractional volumes without rounding to zero."""
    if value == 0:
        return 0
    if 0 < value < 1:
        return float(value)
    return round(value)


def _build_prices_candles_json(
    prices: Mapping[date, Fraction],
    allowed_sessions: set[date],
    raw_symbol_map: Mapping[str, tuple[float, float, float, float, float | None]],
) -> str:
    bars: list[list[object]] = []
    for day in sorted(prices):
        if day not in allowed_sessions:
            continue
        adj_close = float(prices[day])
        if not math.isfinite(adj_close) or adj_close <= 0:
            continue
        day_iso = day.isoformat()
        raw = raw_symbol_map.get(day_iso)
        source_ohlcv = bool(raw is not None and len(raw) == 5 and all(math.isfinite(float(v)) for v in raw[:4]) and min(raw[:4]) > 0 and raw[2] <= min(raw[0], raw[3]) <= max(raw[0], raw[3]) <= raw[1])
        source_volume = bool(raw is not None and raw[3] > 0 and isinstance(raw[4], (int, float)) and not isinstance(raw[4], bool) and math.isfinite(raw[4]) and raw[4] >= 0)
        if raw is not None and raw[3] > 0:
            scale = adj_close / raw[3]
            o = raw[0] * scale
            h = raw[1] * scale
            low_v = raw[2] * scale
            vol = _serialize_source_volume(raw[4]) if source_volume else 0
            # Clamp high/low bounds after decimal scaling to satisfy OHLC invariants strictly.
            high_clamped = max(h, o, adj_close)
            low_clamped = min(low_v, o, adj_close)
            if not (math.isfinite(o) and math.isfinite(high_clamped) and math.isfinite(low_clamped) and low_clamped > 0):
                o = high_clamped = low_clamped = adj_close
        else:
            o = high_clamped = low_clamped = adj_close
            vol = 0
        exact_low = str(prices[day] * Fraction(str(raw[2])) / Fraction(str(raw[3]))) if source_ohlcv else None
        bars.append([day_iso, _round_price(o), _round_price(high_clamped), _round_price(low_clamped), _round_price(adj_close), vol, source_ohlcv, exact_low, source_volume])
    return json.dumps(bars, ensure_ascii=False, separators=(",", ":"))


def _build_symbol_candles_json(
    market: Market,
    symbol: str,
    allowed_sessions: set[date],
    raw_symbol_map: Mapping[str, tuple[float, float, float, float, float | None]],
) -> str:
    return _build_prices_candles_json(market.prices(symbol) or {}, allowed_sessions, raw_symbol_map)


def merge_extras_into_taxonomy(
    market_code: str,
    taxonomy: SectorTaxonomy | None,
    extras: Sequence[ExtraInstrument],
) -> SectorTaxonomy | None:
    """Return a taxonomy updated with extra instrument sector assignments and names."""
    if taxonomy is None and not extras:
        return None
    symbol_sectors = dict(taxonomy.symbol_sectors) if taxonomy is not None else {}
    sector_names = dict(taxonomy.sector_names) if taxonomy is not None else {}
    changed = False
    for extra in extras:
        for sid, sname in extra.sector_names.items():
            if sid not in sector_names:
                sector_names[sid] = sname
                changed = True
        if extra.sector_ids:
            existing_ids = symbol_sectors.get(extra.symbol, ())
            if not existing_ids:
                symbol_sectors[extra.symbol] = tuple(dict.fromkeys(extra.sector_ids))
                changed = True
    if taxonomy is not None and not changed:
        return taxonomy
    return SectorTaxonomy(
        market=taxonomy.market if taxonomy is not None else market_code,
        version=taxonomy.version if taxonomy is not None else "extras-v1",
        source=taxonomy.source if taxonomy is not None else "mixed-extras",
        symbol_sectors=symbol_sectors,
        sector_names=sector_names,
    )


def merge_extras_into_snapshot(
    snapshot: Snapshot,
    metadata: Mapping[str, Mapping[str, Mapping]] | None,
    extra_instruments_by_market: Mapping[str, Sequence[ExtraInstrument]] | None,
    *,
    taxonomies: Mapping[str, SectorTaxonomy] | None = None,
) -> tuple[Snapshot, dict[str, dict[str, dict]], dict[str, SectorTaxonomy]]:
    """Merge ExtraInstrument securities onto snapshot markets, metadata, and taxonomies."""
    merged_metadata: dict[str, dict[str, dict]] = {
        mkt: {sym: dict(info) for sym, info in rows.items()}
        for mkt, rows in (metadata or {}).items()
    }
    merged_taxonomies: dict[str, SectorTaxonomy] = dict(taxonomies or {})
    merged_markets: list[Market] = []

    for sm in snapshot.markets:
        mkt_meta = merged_metadata.setdefault(sm.market, {})
        extras = list((extra_instruments_by_market or {}).get(sm.market, ()))
        if extras:
            updated_tax = merge_extras_into_taxonomy(sm.market, merged_taxonomies.get(sm.market), extras)
            if updated_tax is not None:
                merged_taxonomies[sm.market] = updated_tax

        existing_kinds = {inst.symbol: inst.kind for inst in sm.universe}
        session_dates = [s.date for s in sm.sessions]
        session_close_map = {s.date: s.closed_at for s in sm.sessions}
        first_session = session_dates[0] if session_dates else None

        new_universe = list(sm.universe)
        new_series = list(m_series := sm.series)
        del m_series
        existing_series_syms = {ps.symbol for ps in new_series}
        added_any = False

        for extra in extras:
            prev_kind = existing_kinds.get(extra.symbol)
            upgrade_index = prev_kind == "index" and extra.kind != "index"
            if extra.symbol not in mkt_meta or upgrade_index:
                entry: dict[str, object] = {
                    "name": extra.name,
                    "venue": extra.exchange,
                }
                if extra.market_cap:
                    entry["market_cap"] = extra.market_cap
                    entry["market_cap_as_of"] = sm.as_of.isoformat()
                mkt_meta[extra.symbol] = entry
            if prev_kind is not None and not upgrade_index:
                continue
            valid_days = [d for d in session_dates if d in extra.closes and extra.closes[d] > 0]
            if extra.listed_on is not None and first_session is not None and extra.listed_on >= first_session:
                snapped_listed = next((d for d in session_dates if d >= extra.listed_on), None)
                effective_listed = snapped_listed
                history_start = snapped_listed
            else:
                effective_listed = extra.listed_on
                history_start = valid_days[0] if valid_days else None

            upgraded_inst = Instrument(extra.symbol, extra.kind, effective_listed, history_start=history_start)
            if upgrade_index:
                new_universe = [upgraded_inst if inst.symbol == extra.symbol else inst for inst in new_universe]
            else:
                new_universe.append(upgraded_inst)
            if extra.symbol not in existing_series_syms or (upgrade_index and not sm.prices(extra.symbol)):
                new_series = [ps for ps in new_series if ps.symbol != extra.symbol]
                new_series.append(
                    PriceSeries(
                        extra.symbol,
                        sm.price_basis,
                        tuple(Bar(d, extra.closes[d], session_close_map[d]) for d in valid_days),
                    )
                )
                existing_series_syms.add(extra.symbol)
            existing_kinds[extra.symbol] = extra.kind
            added_any = True

        if added_any:
            merged_markets.append(
                Market(
                    market=sm.market,
                    as_of=sm.as_of,
                    calendar_id=sm.calendar_id,
                    calendar_version=sm.calendar_version,
                    universe_id=sm.universe_id,
                    universe_version=sm.universe_version,
                    sessions=sm.sessions,
                    universe=tuple(new_universe),
                    series=tuple(new_series),
                    benchmark=sm.benchmark,
                    filters=sm.filters,
                    cutoff=sm.cutoff,
                    price_basis=sm.price_basis,
                    rule_version=sm.rule_version,
                )
            )
        else:
            merged_markets.append(sm)

    merged_snapshot = Snapshot(
        schema_version=snapshot.schema_version,
        snapshot_id=snapshot.snapshot_id,
        is_demo=snapshot.is_demo,
        price_basis=snapshot.price_basis,
        rule_version=snapshot.rule_version,
        cutoff=snapshot.cutoff,
        markets=tuple(merged_markets),
    )
    return merged_snapshot, merged_metadata, merged_taxonomies


def _build_web_stock_record(
    *,
    m_code: str,
    sym: str,
    kind: str,
    name: str,
    exchange: str,
    listed_on: date | None,
    close_val: Fraction | None,
    ma: MovingAverageColumns,
    rs_line: RsLineHistory,
    pr: int | None,
    sample_pr: int | None,
    sec_ids: Sequence[str],
    sec_names_map: Mapping[str, str],
    sessions_dates: Sequence[date],
    stock_prices: Mapping[date, Fraction],
    raw_symbol_map: Mapping[str, tuple[float, float, float, float, float | None]],
    benchmark_prices: Mapping[date, Fraction] | None,
    as_of: date,
    info: Mapping[str, object],
    equity_pr: int | None = None,
    equity_sample_pr: int | None = None,
    pending_event_date: str | None = None,
) -> tuple[tuple[object, ...], tuple[str, str, str, str]]:
    indicators = compute_daily_indicators(
        sessions_dates,
        stock_prices,
        raw_symbol_map,
        benchmark_prices=benchmark_prices,
        market_cap=info.get("market_cap"),
        listed_on=listed_on,
    )
    # Verification or authoritative history bounds own MA and RS eligibility;
    # display rounding must never redefine a flag.
    for period in (50, 150, 200):
        average = getattr(ma, f"sma{period}")
        indicators[f"price_above_sma{period}"] = None if close_val is None or average is None else close_val > average
        indicators[f"distance_sma{period}"] = round(float((close_val / average - 1) * 100), 10) if close_val is not None and average else None
    for left, right in ((50, 150), (50, 200), (150, 200)):
        indicators[f"sma{left}_above_sma{right}"] = getattr(ma, f"above_{left}_{right}")
    alignment = [indicators["price_above_sma50"], indicators["sma50_above_sma150"], indicators["sma150_above_sma200"]]
    indicators["aligned"] = False if False in alignment else True if all(v is True for v in alignment) else None
    indicators["rs_historical_high"] = rs_line.ever_new_high
    indicators["rs_high_date"] = rs_line.latest_confirmed_date.isoformat() if rs_line.latest_confirmed_date else None
    indicators["price_date"] = as_of.isoformat()
    indicators["market_cap_as_of"] = info.get("market_cap_as_of") if indicators.get("market_cap") is not None else None
    indicators["market_cap_is_current"] = None if indicators.get("market_cap") is None or not indicators["market_cap_as_of"] else indicators["market_cap_as_of"] == as_of.isoformat()
    for key in ("market_cap_source", "market_cap_basis", "market_cap_currency", "market_cap_shares_as_of", "issued_shares"):
        indicators[key] = info.get(key) if indicators.get("market_cap") is not None else None
    indicators["turnover_convention"] = "raw-close-times-volume-estimate"
    if pending_event_date:
        indicators["pending_capital_event"] = pending_event_date
        indicators["close_valid_span"] = None
        indicators["close_high_span"] = None
        for period in (20, 60, 252):
            for key in (f"breakout_{period}", f"close_prior_high_{period}", f"close_vs_prior_high_pct_{period}"):
                indicators[key] = None
                indicators["unavailable_reasons"][key] = "unreconciled_capital_event"

    sec_ids_list = [sid for sid in sec_ids if sid in sec_names_map]
    sec_names_list = [sec_names_map[sid] for sid in sec_ids_list]
    detail_row = (
        m_code,
        sym,
        json.dumps(indicators, ensure_ascii=False, separators=(",", ":")),
        json.dumps([sector_path(m_code, sid, sec_names_map[sid]) for sid in sec_ids_list], ensure_ascii=False, separators=(",", ":")),
    )
    aligned = (
        close_val is not None
        and ma.sma50 is not None
        and ma.above_50_150 is True
        and ma.above_150_200 is True
        and close_val > ma.sma50
    )
    eff_pr = pr if pr is not None else sample_pr
    is_pure_equity = kind in PURE_EQUITY_KINDS
    eq_pr = equity_pr if is_pure_equity else None
    eq_sample_pr = equity_sample_pr if is_pure_equity else None
    eq_eff_pr = (eq_pr if eq_pr is not None else eq_sample_pr) if is_pure_equity else None
    rs_high = rs_line.ever_new_high is True
    strong_match = bool(aligned and rs_high and eff_pr is not None and eff_pr > 80)
    stock_row = (
        m_code,
        sym,
        kind,
        name,
        exchange,
        listed_on.isoformat() if listed_on else None,
        round(float(close_val), 4) if close_val is not None else None,
        round(float(ma.sma50), 4) if ma.sma50 is not None else None,
        round(float(ma.sma150), 4) if ma.sma150 is not None else None,
        round(float(ma.sma200), 4) if ma.sma200 is not None else None,
        1 if aligned else 0,
        pr,
        sample_pr,
        eff_pr,
        1 if rs_high else 0,
        rs_line.latest_confirmed_date.isoformat() if rs_line.latest_confirmed_date else None,
        1 if strong_match else 0,
        0,
        json.dumps(sec_ids_list, ensure_ascii=False),
        json.dumps(sec_names_list, ensure_ascii=False),
        eq_pr,
        eq_sample_pr,
        eq_eff_pr,
    )
    return stock_row, detail_row


def _compute_all_sector_rows(
    vmarket: VerificationMarket,
    taxonomy: SectorTaxonomy,
    sample_prs: Mapping[str, int],
    ranked_summary: MarketSectorSummary,
) -> list[tuple[object, ...]]:
    rank_by_id = {row.sector_id: row for row in ranked_summary.top_sectors}
    buckets: dict[str, list[VerificationSecurity]] = {}
    for row in vmarket.rows:
        for sid in taxonomy.resolve_sectors(row.symbol):
            buckets.setdefault(sid, []).append(row)

    rows_out: list[tuple[object, ...]] = []
    for sid, members in buckets.items():
        name = taxonomy.sector_names.get(sid, sid)
        ranked = rank_by_id.get(sid)
        pr_values: list[int] = []
        strong_cnt = 0
        screened_strong_cnt = 0
        for item in members:
            eff_pr = item.pr if item.pr is not None else sample_prs.get(item.symbol)
            if eff_pr is not None:
                pr_values.append(eff_pr)
            if is_strong_member(item, effective_pr=eff_pr):
                strong_cnt += 1
                if item.rs_line.ever_new_high is True:
                    screened_strong_cnt += 1
        active_cnt = len(pr_values)
        avg_pr = round(sum(pr_values) / active_cnt, 1) if active_cnt > 0 else 0.0
        comp = float(ranked.composite_score) if ranked is not None else round(
            0.5 * ((strong_cnt / active_cnt) * 100 if active_cnt else 0.0) + 0.5 * avg_pr, 1
        )
        rows_out.append(
            (
                vmarket.market,
                sid,
                name,
                ranked.rank if ranked is not None else 9999,
                len(members),
                active_cnt,
                screened_strong_cnt,
                avg_pr,
                round(comp, 1),
            )
        )
    rows_out.sort(key=lambda r: (r[3], -r[8], -r[6], -r[4], r[1]))
    return rows_out


def export_web_bundle(
    destination: str | Path,
    *,
    snapshot: Snapshot,
    export: VerificationExport,
    metadata: Mapping[str, Mapping[str, Mapping]],
    taxonomies: Mapping[str, SectorTaxonomy],
    summaries: Sequence[MarketSectorSummary],
    sample_prs: Mapping[str, Mapping[str, int]],
    equity_sample_prs: Mapping[str, Mapping[str, int]] | None = None,
    raw_ohlcv_by_market: Mapping[str, Mapping[str, Mapping[str, tuple[float, float, float, float, float | None]]]] | None = None,
    extra_instruments_by_market: Mapping[str, Sequence[ExtraInstrument]] | None = None,
    is_full_market_complete: bool = False,
    source_quality: Mapping[str, dict] | None = None,
) -> Path:
    """Write fast read-only SQLite bundle atomically with 0600 permissions."""
    out_path = Path(destination)
    if out_path.is_symlink() or out_path.parent.is_symlink():
        raise ValueError("Bundle destination cannot be a symlink")
    out_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    fd, tmp_name = tempfile.mkstemp(prefix=f".{out_path.name}.", suffix=".tmp", dir=str(out_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    os.chmod(tmp_path, 0o600)

    raw_ohlcv = raw_ohlcv_by_market or {}
    snap_markets = {m.market: m for m in snapshot.markets}
    ver_markets = {m.market: m for m in export.markets}
    # If caller passed unmerged extra_instruments_by_market directly, merge into snapshot/export so all
    # instruments participate in mixed PR & sector rankings consistently.
    unmerged_by_mkt: dict[str, Sequence[ExtraInstrument]] = {}
    for m_code, extras in (extra_instruments_by_market or {}).items():
        if m_code in snap_markets and extras:
            existing_kinds = {inst.symbol: inst.kind for inst in snap_markets[m_code].universe}
            if any(
                extra.symbol not in existing_kinds or (existing_kinds[extra.symbol] == "index" and extra.kind != "index")
                for extra in extras
            ):
                unmerged_by_mkt[m_code] = extras
    if unmerged_by_mkt:
        snapshot, metadata, taxonomies = merge_extras_into_snapshot(
            snapshot,
            metadata,
            unmerged_by_mkt,
            taxonomies=taxonomies,
        )
        export = build_verification_export(snapshot, excluded_kinds=MIXED_EXCLUDED_KINDS)
        sample_prs = sample_rankings(export)
        equity_sample_prs = sample_rankings(export, kinds=PURE_EQUITY_KINDS)
        ver_markets = {m.market: m for m in export.markets}
        min_members_by_mkt = {s.market: s.min_members for s in summaries}
        summaries = tuple(
            rank_market_sectors(
                ver_markets[m.market],
                taxonomies[m.market],
                sample_prs=sample_prs.get(m.market, {}),
                min_members=min_members_by_mkt.get(m.market, 5),
            )
            for m in snapshot.markets
            if m.market in taxonomies and m.market in ver_markets
        )
        snap_markets = {m.market: m for m in snapshot.markets}
    elif equity_sample_prs is None:
        equity_sample_prs = sample_rankings(export, kinds=PURE_EQUITY_KINDS)

    summary_by_mkt = {s.market: s for s in summaries}

    try:
        conn = sqlite3.connect(tmp_path)
        try:
            conn.executescript(
                """
                CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE sectors (
                    market TEXT NOT NULL,
                    sector_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    rank_index INTEGER NOT NULL,
                    member_count INTEGER NOT NULL,
                    active_count INTEGER NOT NULL,
                    strong_count INTEGER NOT NULL,
                    avg_pr REAL NOT NULL,
                    composite_score REAL NOT NULL,
                    PRIMARY KEY (market, sector_id)
                );
                CREATE TABLE stocks (
                    market TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    name TEXT NOT NULL,
                    exchange TEXT NOT NULL,
                    listed_on TEXT,
                    close REAL,
                    sma50 REAL,
                    sma150 REAL,
                    sma200 REAL,
                    aligned INTEGER NOT NULL,
                    pr INTEGER,
                    sample_pr INTEGER,
                    eff_pr INTEGER,
                    rs_new_high INTEGER NOT NULL,
                    rs_high_date TEXT,
                    strong_match INTEGER NOT NULL,
                    is_benchmark INTEGER NOT NULL,
                    sector_ids_json TEXT NOT NULL,
                    sector_names_json TEXT NOT NULL,
                    equity_pr INTEGER,
                    equity_sample_pr INTEGER,
                    equity_eff_pr INTEGER,
                    PRIMARY KEY (market, symbol)
                );
                CREATE INDEX idx_stocks_market_rank ON stocks (market, is_benchmark, strong_match DESC, eff_pr DESC, symbol);
                CREATE TABLE candles (
                    market TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    series_json TEXT NOT NULL,
                    PRIMARY KEY (market, symbol)
                );
                CREATE TABLE volatility (
                    market TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    ranges_json TEXT NOT NULL,
                    returns_json TEXT NOT NULL,
                    true_ranges_json TEXT NOT NULL,
                    bounds_json TEXT NOT NULL,
                    PRIMARY KEY (market, symbol)
                );
                CREATE TABLE stock_details (
                    market TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    indicators_json TEXT NOT NULL,
                    sector_paths_json TEXT NOT NULL,
                    PRIMARY KEY (market, symbol)
                );
                """
            )

            meta_rows = [
                ("bundle_version", WEB_BUNDLE_VERSION),
                ("snapshot_id", snapshot.snapshot_id),
                ("cutoff", snapshot.cutoff.isoformat()),
                ("price_basis", snapshot.price_basis),
                ("is_demo", "1" if snapshot.is_demo else "0"),
                ("is_full_market_complete", "1" if is_full_market_complete else "0"),
                ("indicator_version", INDICATOR_VERSION),
                ("hierarchy_version", HIERARCHY_VERSION),
            ]

            for m_code in ("TW", "US"):
                if m_code not in snap_markets or m_code not in ver_markets:
                    continue
                sm = snap_markets[m_code]
                vm = ver_markets[m_code]
                tax = taxonomies[m_code]
                spr = sample_prs.get(m_code, {})
                eq_spr = (equity_sample_prs or {}).get(m_code, {})
                m_meta = metadata.get(m_code, {})
                m_raw = raw_ohlcv.get(m_code, {})
                sessions_slice = sm.sessions[-1000:]
                session_dates = {s.date for s in sessions_slice}

                meta_rows.append((f"as_of_{m_code}", vm.as_of.isoformat()))
                quality = (source_quality or {}).get(m_code, {})
                evidence_dates = {
                    key: value for key in ("universe_as_of", "capital_actions_evidence_as_of", "metadata_as_of")
                    if isinstance(value := quality.get(key), str)
                }
                quarantined = pending_events(quality, vm.as_of.isoformat()) if m_code == "TW" else {}
                latest_checks = (quality.get("capital_event_watch") or {}).get("coverage") or {}
                if m_code == "TW" and vm.as_of.isoformat() >= VERIFIED_THROUGH:
                    evidence_dates["exchange_event_watch_as_of"] = min(
                        max(latest_checks.get(report, VERIFIED_THROUGH), VERIFIED_THROUGH) for report in REPORTS
                    )
                    evidence_dates["applied_capital_events"] = quality.get("applied_capital_events", [])
                    watch = quality.get("capital_event_watch") or {}
                    evidence_dates["reports_unavailable"] = watch.get("unavailable", [])
                evidence_dates["listed_company_comparison"] = quality.get("listed_company_comparison", {})
                meta_rows.append((f"source_evidence_{m_code}", json.dumps(evidence_dates)))
                meta_rows.append((f"benchmark_{m_code}", vm.benchmark or ""))
                meta_rows.append((f"ranking_status_{m_code}", vm.ranking_status))
                meta_rows.append((f"taxonomy_version_{m_code}", tax.version))
                meta_rows.append((f"sessions_{m_code}", json.dumps([s.date.isoformat() for s in sessions_slice])))
                meta_rows.append((f"session_closes_{m_code}", json.dumps({s.date.isoformat(): s.closed_at.isoformat() for s in sessions_slice})))

                summary = summary_by_mkt.get(m_code)
                if summary is not None:
                    meta_rows.append((f"coverage_notes_{m_code}", json.dumps(list(summary.coverage_notes), ensure_ascii=False)))
                    meta_rows.append((f"classified_count_{m_code}", str(summary.classified_securities)))
                    meta_rows.append((f"eligible_count_{m_code}", str(summary.eligible_securities)))
                    sector_rows = _compute_all_sector_rows(vm, tax, spr, summary)
                    conn.executemany(
                        "INSERT INTO sectors VALUES (?,?,?,?,?,?,?,?,?)",
                        sector_rows,
                    )

                stock_rows: list[tuple[object, ...]] = []
                candle_rows: list[tuple[str, str, str]] = []
                detail_rows: list[tuple[str, str, str, str]] = []
                seen_candle_syms: set[str] = set()
                row_by_sym = {r.symbol: r for r in vm.rows}
                benchmark_prices = sm.prices(vm.benchmark) if vm.benchmark else None
                sessions_dates = [s.date for s in sessions_slice]

                for inst in sm.universe:
                    sym = inst.symbol
                    is_bench = 1 if (sym == vm.benchmark and inst.kind == "index") else 0
                    if sym not in seen_candle_syms:
                        candle_rows.append(
                            (m_code, sym, _build_symbol_candles_json(sm, sym, session_dates, m_raw.get(sym, {})))
                        )
                        seen_candle_syms.add(sym)
                    if is_bench:
                        bench_prices = sm.prices(sym) or {}
                        bench_close = float(bench_prices[vm.as_of]) if vm.as_of in bench_prices else None
                        stock_rows.append(
                            (
                                m_code, sym, inst.kind, sym, _VENUE_LABELS.get(m_code, m_code),
                                inst.listed_on.isoformat() if inst.listed_on else None,
                                round(bench_close, 4) if bench_close is not None else None,
                                None, None, None, 0, None, None, None, 0, None, 0, 1, "[]", "[]",
                                None, None, None,
                            )
                        )
                        continue
                    vrow = row_by_sym.get(sym)
                    if vrow is None:
                        continue
                    info = m_meta.get(sym) or {}
                    venue_raw = str(info.get("venue") or "")
                    prices = sm.prices(sym) or {}
                    raw = m_raw.get(sym, {})
                    ranges, returns = daily_volatility(sessions_dates, prices, raw, inst.listed_on)
                    if sym in quarantined:
                        true_ranges = bounds = [None] * len(ranges)
                    else:
                        true_ranges, bounds = daily_price_windows(sessions_dates, prices, raw, inst.listed_on)
                    conn.execute("INSERT INTO volatility VALUES (?,?,?,?,?,?)", (
                        m_code, sym, json.dumps(ranges, separators=(",", ":")),
                        json.dumps(returns, separators=(",", ":")),
                        json.dumps(true_ranges, separators=(",", ":")),
                        json.dumps(bounds, separators=(",", ":")),
                    ))
                    stock_row, detail_row = _build_web_stock_record(
                        m_code=m_code,
                        sym=sym,
                        kind=inst.kind,
                        name=str(info.get("name") or ""),
                        exchange=_VENUE_LABELS.get(venue_raw, venue_raw),
                        listed_on=inst.listed_on,
                        close_val=vrow.close,
                        ma=vrow.moving_averages,
                        rs_line=vrow.rs_line,
                        pr=vrow.pr,
                        sample_pr=spr.get(sym),
                        sec_ids=list(tax.resolve_sectors(sym)),
                        sec_names_map=tax.sector_names,
                        sessions_dates=sessions_dates,
                        stock_prices=prices,
                        raw_symbol_map=raw,
                        benchmark_prices=benchmark_prices,
                        as_of=vm.as_of,
                        info=info,
                        equity_pr=vrow.equity_pr,
                        equity_sample_pr=eq_spr.get(sym),
                        pending_event_date=quarantined.get(sym),
                    )
                    stock_rows.append(stock_row)
                    detail_rows.append(detail_row)

                conn.executemany(
                    "INSERT INTO stocks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    stock_rows,
                )
                conn.executemany("INSERT INTO candles VALUES (?,?,?)", candle_rows)
                conn.executemany("INSERT INTO stock_details VALUES (?,?,?,?)", detail_rows)

            conn.executemany("INSERT INTO meta VALUES (?,?)", meta_rows)
            conn.commit()
        finally:
            conn.close()
        os.replace(tmp_path, out_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return out_path


def resolve_bundle_path(path_or_root: str | Path) -> Path:
    """Resolve explicit SQLite bundle file or newest dated output directory safely."""
    target = Path(path_or_root)
    if target.is_symlink():
        raise DataSourceError("source_not_configured", "Web bundle path cannot be a symlink.")
    if target.is_file():
        return target
    if not target.is_dir():
        raise DataSourceError("source_not_configured", "Web bundle source directory is unavailable.")
    direct = target / WEB_BUNDLE_FILENAME
    if direct.is_symlink():
        raise DataSourceError("source_not_configured", "Web bundle file cannot be a symlink.")
    if direct.is_file():
        return direct
    dated_candidates = [
        child / WEB_BUNDLE_FILENAME
        for child in sorted(target.iterdir(), reverse=True)
        if re.fullmatch(r"\d{8}(?:[-_].*)?", child.name) and child.is_dir() and not child.is_symlink() and not (child / WEB_BUNDLE_FILENAME).is_symlink() and (child / WEB_BUNDLE_FILENAME).is_file()
    ]
    valid = []
    for candidate in dated_candidates:
        try:
            with _connect_readonly(candidate) as connection:
                meta = _load_meta(connection)
            dates = [date.fromisoformat(value) for key, value in meta.items() if key.startswith("as_of_")]
            if dates and meta.get("snapshot_id"):
                valid.append(((min(dates), max(dates), meta.get("cutoff", ""), candidate.stat().st_mtime_ns), candidate))
        except (sqlite3.Error, ValueError, DataSourceError):
            continue
    if valid:
        return max(valid, key=lambda item: item[0])[1]
    raise DataSourceError("source_not_configured", "No daily-web-bundle.sqlite3 found in output directory.")


def _connect_readonly(bundle_path: Path) -> sqlite3.Connection:
    if bundle_path.is_symlink() or not bundle_path.is_file():
        raise DataSourceError("source_not_configured", "Web bundle file is unavailable.")
    uri = f"file:{quote(str(bundle_path.resolve()))}?mode=ro"
    try:
        return sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise DataSourceError("source_not_configured", "Failed to open web bundle.") from exc


def _load_meta(conn: sqlite3.Connection) -> dict[str, str]:
    try:
        rows = conn.execute("SELECT key, value FROM meta").fetchall()
    except sqlite3.Error as exc:
        raise DataSourceError("data_unavailable", "The website data bundle is invalid.") from exc
    return {k: v for k, v in rows}


_OVERVIEW_CACHE_MAX = 4
_OVERVIEW_CACHE_LOCK = threading.Lock()
_OVERVIEW_CACHE: OrderedDict[tuple[str, int, int, int, int, str], dict[str, object]] = OrderedDict()


def clear_screener_overview_cache() -> None:
    """Clear the in-process read-only screener overview cache."""
    with _OVERVIEW_CACHE_LOCK:
        _OVERVIEW_CACHE.clear()


def _bundle_cache_key(bundle_path: Path, market: str) -> tuple[str, int, int, int, int, str]:
    if bundle_path.is_symlink() or not bundle_path.is_file():
        raise DataSourceError("source_not_configured", "Web bundle file is unavailable.")
    resolved = bundle_path.resolve()
    info = resolved.stat()
    return (str(resolved), info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size, market)


def load_screener_version(bundle_path: Path, market: str) -> dict[str, object]:
    """Return lightweight snapshot version metadata without scanning stocks or sectors."""
    if market not in ("TW", "US"):
        raise ValueError("Invalid market")
    conn = _connect_readonly(bundle_path)
    try:
        meta = _load_meta(conn)
        if f"as_of_{market}" not in meta:
            raise DataSourceError("data_unavailable", f"Market {market} unavailable in bundle.")
        return {
            "market": market,
            "source_id": meta["snapshot_id"],
            "as_of": meta[f"as_of_{market}"],
            "cutoff": meta["cutoff"],
            "is_demo": meta.get("is_demo") == "1",
            "is_full_market_complete": meta.get("is_full_market_complete") == "1",
            "updated_at": datetime.fromtimestamp(bundle_path.stat().st_mtime, timezone.utc).isoformat(),
        }
    except (sqlite3.Error, KeyError) as exc:
        raise DataSourceError("data_unavailable", "The website data bundle is invalid.") from exc
    finally:
        conn.close()


def load_screener_shell_summary(bundle_path: Path, market: str) -> dict[str, object]:
    """Return lightweight header counts & initial symbol for HTML shell rendering."""
    if market not in ("TW", "US"):
        raise ValueError("Invalid market")
    conn = _connect_readonly(bundle_path)
    try:
        meta = _load_meta(conn)
        if f"as_of_{market}" not in meta:
            raise DataSourceError("data_unavailable", f"Market {market} unavailable in bundle.")
        counts = conn.execute(
            "SELECT COUNT(*), "
            "COALESCE(SUM(CASE WHEN aligned = 1 THEN 1 ELSE 0 END), 0), "
            "COALESCE(SUM(CASE WHEN rs_new_high = 1 THEN 1 ELSE 0 END), 0), "
            "COALESCE(SUM(CASE WHEN strong_match = 1 THEN 1 ELSE 0 END), 0) "
            "FROM stocks WHERE market = ? AND is_benchmark = 0",
            (market,),
        ).fetchone()
        first_row = conn.execute(
            "SELECT symbol FROM stocks WHERE market = ? AND is_benchmark = 0 "
            "ORDER BY strong_match DESC, eff_pr DESC, symbol ASC LIMIT 1",
            (market,),
        ).fetchone()
        notes = json.loads(meta.get(f"coverage_notes_{market}", "[]"))
        stock_count = int(counts[0]) if counts else 0
        return {
            "market": market,
            "source_id": meta["snapshot_id"],
            "as_of": meta[f"as_of_{market}"],
            "cutoff": meta["cutoff"],
            "price_basis": meta["price_basis"],
            "is_demo": meta.get("is_demo") == "1",
            "is_full_market_complete": meta.get("is_full_market_complete") == "1",
            "benchmark": meta.get(f"benchmark_{market}") or "",
            "ranking_status": meta.get(f"ranking_status_{market}") or "blocked_incomplete",
            "stock_count": stock_count,
            "aligned_count": int(counts[1]) if counts else 0,
            "rs_high_count": int(counts[2]) if counts else 0,
            "strong_count": int(counts[3]) if counts else 0,
            "classified_count": int(meta.get(f"classified_count_{market}", stock_count)),
            "coverage_notes": notes,
            "source_evidence": json.loads(meta.get(f"source_evidence_{market}", "{}")),
            "updated_at": datetime.fromtimestamp(bundle_path.stat().st_mtime, timezone.utc).isoformat(),
            "initial_symbol": first_row[0] if first_row else "",
        }
    except (sqlite3.Error, json.JSONDecodeError, KeyError, ValueError) as exc:
        raise DataSourceError("data_unavailable", "The website data bundle is invalid.") from exc
    finally:
        conn.close()


def load_screener_overview(bundle_path: Path, market: str) -> dict[str, object]:
    """Return sectors and candidate rows for fast browser filtering without loading candle series."""
    if market not in ("TW", "US"):
        raise ValueError("Invalid market")
    cache_key = _bundle_cache_key(bundle_path, market)
    with _OVERVIEW_CACHE_LOCK:
        cached = _OVERVIEW_CACHE.get(cache_key)
        if cached is not None:
            _OVERVIEW_CACHE.move_to_end(cache_key)
            return dict(cached)
    conn = _connect_readonly(bundle_path)
    try:
        meta = _load_meta(conn)
        if f"as_of_{market}" not in meta:
            raise DataSourceError("data_unavailable", f"Market {market} unavailable in bundle.")
        sector_rows = conn.execute(
            "SELECT sector_id, name, rank_index, member_count, active_count, strong_count, avg_pr, composite_score "
            "FROM sectors WHERE market = ? ORDER BY rank_index ASC, composite_score DESC, strong_count DESC, member_count DESC, sector_id ASC",
            (market,),
        ).fetchall()
        sectors = [
            {
                "sector_id": row[0],
                "name": row[1],
                "rank": row[2] if row[2] < 9999 else None,
                "member_count": row[3],
                "active_count": row[4],
                "strong_count": row[5],
                "avg_pr": row[6],
                "composite_score": row[7],
            }
            for row in sector_rows
        ]
        stock_cols = {row[1] for row in conn.execute("PRAGMA table_info(stocks)").fetchall()}
        has_equity_pr = {"equity_pr", "equity_sample_pr", "equity_eff_pr"}.issubset(stock_cols)
        select_cols = (
            "kind, symbol, name, exchange, close, sma50, sma150, sma200, aligned, pr, sample_pr, eff_pr, "
            "rs_new_high, rs_high_date, strong_match, sector_ids_json, sector_names_json"
            + (", equity_pr, equity_sample_pr, equity_eff_pr" if has_equity_pr else "") + ", listed_on"
        )
        stock_rows = conn.execute(
            f"SELECT {select_cols} FROM stocks WHERE market = ? AND is_benchmark = 0 "
            "ORDER BY strong_match DESC, eff_pr DESC, symbol ASC",
            (market,),
        ).fetchall()
        stocks = [
            {
                "kind": row[0],
                "listed_on": row[-1],
                "symbol": row[1],
                "name": row[2],
                "exchange": row[3],
                "close": row[4],
                "sma50": row[5],
                "sma150": row[6],
                "sma200": row[7],
                "aligned": bool(row[8]),
                "pr": row[9],
                "sample_pr": row[10],
                "eff_pr": row[11],
                "rs_new_high": bool(row[12]),
                "rs_high_date": row[13],
                "strong_match": bool(row[14]),
                "sector_ids": json.loads(row[15]),
                "sector_names": json.loads(row[16]),
                "equity_pr": row[17] if has_equity_pr else row[9],
                "equity_sample_pr": row[18] if has_equity_pr else row[10],
                "equity_eff_pr": row[19] if has_equity_pr else row[11],
            }
            for row in stock_rows
        ]
        has_details = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_details'").fetchone() is not None
        details = {row[0]: (json.loads(row[1]), json.loads(row[2])) for row in conn.execute("SELECT symbol, indicators_json, sector_paths_json FROM stock_details WHERE market=?", (market,))} if has_details else {}
        for stock in stocks:
            indicators, paths = details.get(stock["symbol"], ({"rs_historical_high": True if stock["rs_new_high"] else None, "unavailable_reasons": {"bundle": "legacy_bundle_rebuild_required"}}, []))
            stock["indicators"], stock["sector_paths"] = indicators, paths
            for period in (50, 150, 200):
                stock[f"close_above_sma{period}"] = indicators.get(f"price_above_sma{period}")
            stock["rs_new_high"] = indicators.get("rs_historical_high", stock["rs_new_high"])
            if "aligned" in indicators:
                stock["aligned"] = indicators["aligned"]
                strength = [stock["aligned"], stock["rs_new_high"], None if stock["eff_pr"] is None else stock["eff_pr"] > 80]
                stock["strong_match"] = False if False in strength else True if all(v is True for v in strength) else None
        sector_nodes = enrich_hierarchy(market, stocks, sectors)
        notes = json.loads(meta.get(f"coverage_notes_{market}", "[]"))
        payload = {
            "market": market,
            "source_id": meta["snapshot_id"],
            "as_of": meta[f"as_of_{market}"],
            "cutoff": meta["cutoff"],
            "price_basis": meta["price_basis"],
            "is_demo": meta.get("is_demo") == "1",
            "is_full_market_complete": meta.get("is_full_market_complete") == "1",
            "benchmark": meta.get(f"benchmark_{market}") or "",
            "ranking_status": meta.get(f"ranking_status_{market}") or "blocked_incomplete",
            "stock_count": len(stocks),
            "strong_count": sum(1 for item in stocks if item["strong_match"]),
            "rs_high_count": sum(1 for item in stocks if item["rs_new_high"]),
            "aligned_count": sum(1 for item in stocks if item["aligned"]),
            "classified_count": int(meta.get(f"classified_count_{market}", len(stocks))),
            "coverage_notes": notes,
            "source_evidence": json.loads(meta.get(f"source_evidence_{market}", "{}")),
            "updated_at": datetime.fromtimestamp(bundle_path.stat().st_mtime, timezone.utc).isoformat(),
            "indicator_version": meta.get("indicator_version"),
            "hierarchy_version": meta.get("hierarchy_version"),
            "sectors": sector_nodes,
            "leaf_sectors": sectors,
            "instruments": [{"symbol": row[0], "name": row[1], "kind": row[2]} for row in conn.execute("SELECT symbol,name,kind FROM stocks WHERE market=? ORDER BY symbol", (market,))],
            "stocks": stocks,
        }
        with _OVERVIEW_CACHE_LOCK:
            _OVERVIEW_CACHE[cache_key] = payload
            _OVERVIEW_CACHE.move_to_end(cache_key)
            while len(_OVERVIEW_CACHE) > _OVERVIEW_CACHE_MAX:
                _OVERVIEW_CACHE.popitem(last=False)
        return dict(payload)
    except (sqlite3.Error, json.JSONDecodeError, KeyError) as exc:
        raise DataSourceError("data_unavailable", "The website data bundle is invalid.") from exc
    finally:
        conn.close()


def _candles_series_dict(
    symbol: str,
    kind: str,
    listed_on: str | None,
    raw_series_json: str,
    sessions: list[str],
) -> tuple[dict[str, object], list[str], list[str]]:
    raw_bars = json.loads(raw_series_json)
    candles = [
        {"date": bar[0], "open": str(bar[1]), "high": str(bar[2]), "low": str(bar[3]), "close": str(bar[4]), "volume": bar[5], "source_ohlcv": bool(bar[6]) if len(bar) > 6 else False, "source_volume": bool(bar[8]) if len(bar) > 8 else False}
        for bar in raw_bars
    ]
    present = {bar[0] for bar in raw_bars}
    before_listing = [day for day in sessions if listed_on is not None and day < listed_on]
    missing = [day for day in sessions if day not in present and day not in before_listing]
    return (
        {"symbol": symbol, "kind": kind, "listed_on": listed_on, "candles": candles},
        missing,
        before_listing,
    )


def load_bundle_chart_payload(
    bundle_path: Path,
    market: str,
    symbol: str | None = None,
    benchmark: str | None = None,
    *,
    expected_source_id: str | None = None,
) -> dict[str, object]:
    """Load exact chart JSON payload for one symbol and benchmark from SQLite bundle."""
    if market not in ("TW", "US"):
        raise ValueError("Invalid market")
    conn = _connect_readonly(bundle_path)
    try:
        meta = _load_meta(conn)
        if f"as_of_{market}" not in meta:
            raise DataSourceError("data_unavailable", f"Market {market} unavailable in bundle.")
        if expected_source_id is not None and meta.get("snapshot_id") != expected_source_id:
            raise BundleSourceChangedError("Snapshot changed since overview loaded.")
        sessions: list[str] = json.loads(meta[f"sessions_{market}"])
        if not symbol:
            first_row = conn.execute(
                "SELECT symbol FROM stocks WHERE market = ? AND is_benchmark = 0 "
                "ORDER BY strong_match DESC, eff_pr DESC, symbol ASC LIMIT 1",
                (market,),
            ).fetchone()
            if first_row is None:
                raise DataSourceError("data_unavailable", "No securities found in bundle.")
            symbol = first_row[0]
        if not benchmark:
            benchmark = meta.get(f"benchmark_{market}") or ""

        def _fetch(sym: str):
            row = conn.execute(
                "SELECT s.symbol, s.kind, s.listed_on, c.series_json, s.name, s.exchange, s.close, s.sma50, s.sma150, s.sma200, "
                "s.aligned, s.pr, s.sample_pr, s.eff_pr, s.rs_new_high, s.rs_high_date, s.strong_match, s.sector_ids_json, s.sector_names_json "
                "FROM stocks s JOIN candles c ON s.market = c.market AND s.symbol = c.symbol "
                "WHERE s.market = ? AND s.symbol = ?",
                (market, sym),
            ).fetchone()
            if row is None:
                raise ValueError(f"Unknown symbol in {market}: {sym}")
            return row

        s_row = _fetch(symbol)
        b_row = _fetch(benchmark)
        stock_series, stock_missing, stock_before = _candles_series_dict(s_row[0], s_row[1], s_row[2], s_row[3], sessions)
        bench_series, bench_missing, bench_before = _candles_series_dict(b_row[0], b_row[1], b_row[2], b_row[3], sessions)

        return {
            "chart_version": "1",
            "market": market,
            "as_of": meta[f"as_of_{market}"],
            "cutoff": meta["cutoff"],
            "source_id": meta["snapshot_id"],
            "source_name": "本機每日驗證快照（股本事件還原價）",
            "is_demo": meta.get("is_demo") == "1",
            "price_basis": meta["price_basis"],
            "scope": "declared_snapshot_universe",
            "research_warnings": [],
            "status": "partial" if stock_missing or bench_missing else "complete",
            "sessions": sessions,
            "stock": stock_series,
            "benchmark": bench_series,
            "coverage": {
                "stock_missing_sessions": stock_missing,
                "benchmark_missing_sessions": bench_missing,
                "stock_not_listed_sessions": stock_before,
                "benchmark_not_listed_sessions": bench_before,
            },
            "stock_meta": {
                "symbol": s_row[0],
                "name": s_row[4],
                "exchange": s_row[5],
                "close": s_row[6],
                "sma50": s_row[7],
                "sma150": s_row[8],
                "sma200": s_row[9],
                "aligned": bool(s_row[10]),
                "pr": s_row[11],
                "sample_pr": s_row[12],
                "eff_pr": s_row[13],
                "rs_new_high": bool(s_row[14]),
                "rs_high_date": s_row[15],
                "strong_match": bool(s_row[16]),
                "sector_ids": json.loads(s_row[17]),
                "sector_names": json.loads(s_row[18]),
            },
        }
    finally:
        conn.close()


def load_bundle_swing_comparison(
    bundle_path: Path, market: str, benchmark: str, first: date, second: date,
    *, left: int, right: int, radius: int, expected_source_id: str | None = None,
) -> dict:
    """Evaluate configured confirmed swing lows using source OHLC only.

    Reads one symbol's compact candle JSON at a time and retains only the two
    bounded confirmation neighborhoods. Legacy synthetic flat candles cannot be
    used as low-price evidence. Configuration validation belongs to the core.
    """
    from .swings import LowBar, SwingConfigurationError, compare_swing_lows

    if market not in ("TW", "US"):
        raise ValueError("Invalid market")
    if type(first) is not date or type(second) is not date or first >= second:
        raise SwingConfigurationError("invalid_dates", "Choose ordered market-session dates.")
    if any(type(value) is not int or not low <= value <= 20 for value, low in ((left, 1), (right, 1), (radius, 0))):
        raise SwingConfigurationError("invalid_parameters", "Choose bounded integer swing parameters.")
    conn = _connect_readonly(bundle_path)
    try:
        meta = _load_meta(conn)
        if expected_source_id is not None and expected_source_id != meta.get("snapshot_id"):
            raise BundleSourceChangedError("Snapshot changed since overview loaded.")
        if f"sessions_{market}" not in meta:
            raise ValueError("Market unavailable")
        cutoff = datetime.fromisoformat(meta["cutoff"])
        dates = [date.fromisoformat(day) for day in json.loads(meta[f"sessions_{market}"])]
        positions = {day: index for index, day in enumerate(dates)}
        if first not in positions or second not in positions:
            raise SwingConfigurationError("invalid_dates", "Both dates must be market sessions.")
        closes = json.loads(meta.get(f"session_closes_{market}", "{}"))
        sessions = tuple(Session(day, datetime.fromisoformat(closes[day.isoformat()]) if day.isoformat() in closes else datetime.combine(day, time.min, timezone.utc)) for day in dates)
        required = set()
        for center in (positions[first], positions[second]):
            required.update(dates[max(0, center - radius - left):min(len(dates), center + radius + right + 1)])
        instruments, lows = [], {}
        rows = conn.execute("SELECT s.symbol,s.kind,s.listed_on,c.series_json FROM stocks s JOIN candles c ON s.market=c.market AND s.symbol=c.symbol WHERE s.market=? ORDER BY s.symbol", (market,))
        for symbol, kind, listed, series_json in rows:
            if kind == "stock":
                kind = "common_stock"
            listed_on = date.fromisoformat(listed) if listed else None
            instruments.append(Instrument(symbol, kind, listed_on))
            series = []
            for bar in json.loads(series_json):
                day = date.fromisoformat(bar[0])
                if (day in required and len(bar) > 6 and bar[6] is True
                        and (symbol == meta.get(f"benchmark_{market}") or not is_zero_volume_source_bar(bar))
                        and (listed_on is None or day >= listed_on)):
                    series.append(LowBar(day, Fraction(bar[7]) if len(bar) > 7 and bar[7] is not None else Fraction(str(bar[3])), cutoff))
            lows[symbol] = tuple(series)
        model = Market(market, date.fromisoformat(meta[f"as_of_{market}"]), "bundle-calendar", "1", "bundle-universe", "1", sessions, tuple(instruments), (), benchmark, Filters(None, ">", False, None), cutoff, meta["price_basis"], "ibd-custom-rs-v1")
        result = compare_swing_lows(model, lows, benchmark, first, second, left=left, right=right, radius=radius)
        result["source_id"] = meta["snapshot_id"]
        b_state = result["benchmark_state"]
        matches = {}
        for row in result["securities"]:
            state = row["state"]
            if b_state == "pass":
                if state == "pass":
                    matches[row["symbol"]] = True
                elif state == "fail" or (state == "excluded" and "insufficient_listing_history" not in row.get("reason_codes", ())):
                    matches[row["symbol"]] = False
                else:
                    matches[row["symbol"]] = None
            elif b_state in ("not_swing_low", "benchmark_not_lower") and state in ("pass", "fail", "excluded"):
                matches[row["symbol"]] = False
            else:
                matches[row["symbol"]] = None
        result["matches"] = matches
        return result
    finally:
        conn.close()


def _closes_on_two_dates(
    raw_series_json: str,
    first_iso: str,
    second_iso: str,
    listed_on: str | None,
    *,
    allow_zero_volume: bool = False,
) -> tuple[Fraction | None, Fraction | None]:
    if listed_on is not None and first_iso < listed_on:
        return (None, None)
    c1: Fraction | None = None
    c2: Fraction | None = None
    for bar in json.loads(raw_series_json):
        day = bar[0]
        if day != first_iso and day != second_iso:
            continue
        if not allow_zero_volume and is_zero_volume_source_bar(bar):
            continue
        raw_close = bar[4] if len(bar) > 4 else None
        if raw_close is None:
            continue
        try:
            frac = Fraction(str(raw_close))
        except (ValueError, TypeError):
            continue
        if frac <= 0:
            continue
        if day == first_iso:
            c1 = frac
        else:
            c2 = frac
    return (c1, c2)


def load_bundle_rs_comparison(
    bundle_path: Path,
    market: str,
    benchmark: str,
    first: date,
    second: date,
    *,
    min_gain_pct: Fraction | None = None,
    require_stock_non_decline: bool = False,
    expected_source_id: str | None = None,
) -> dict[str, object]:
    """Compare adjusted-close stock/benchmark RS ratio between two ordered market sessions."""
    from .swings import SwingConfigurationError

    if market not in ("TW", "US"):
        raise ValueError("Invalid market")
    if type(first) is not date or type(second) is not date or first >= second:
        raise SwingConfigurationError("invalid_dates", "Choose ordered market-session dates.")
    if min_gain_pct is not None and (
        not isinstance(min_gain_pct, Fraction) or not (Fraction(-100) <= min_gain_pct <= Fraction(10000))
    ):
        raise ValueError("Invalid minimum RS gain percentage")

    conn = _connect_readonly(bundle_path)
    try:
        meta = _load_meta(conn)
        if expected_source_id is not None and expected_source_id != meta.get("snapshot_id"):
            raise BundleSourceChangedError("Snapshot changed since overview loaded.")
        if f"sessions_{market}" not in meta:
            raise ValueError("Market unavailable")
        sessions_list = json.loads(meta[f"sessions_{market}"])
        first_iso, second_iso = first.isoformat(), second.isoformat()
        session_set = set(sessions_list)
        if first_iso not in session_set or second_iso not in session_set:
            raise SwingConfigurationError("invalid_dates", "Both dates must be market sessions.")

        b_row = conn.execute(
            "SELECT s.listed_on, c.series_json FROM stocks s JOIN candles c ON s.market=c.market AND s.symbol=c.symbol "
            "WHERE s.market=? AND s.symbol=?",
            (market, benchmark),
        ).fetchone()
        if b_row is None:
            raise SwingConfigurationError("invalid_benchmark", "Choose a benchmark from this market.")
        b1, b2 = _closes_on_two_dates(b_row[1], first_iso, second_iso, b_row[0], allow_zero_volume=benchmark == meta.get(f"benchmark_{market}"))
        if b1 is None or b2 is None or b1 <= 0 or b2 <= 0:
            raise SwingConfigurationError("benchmark_missing_price", "Benchmark lacks closing prices on selected dates.")

        bench_change_pct = round(float(((b2 / b1) - 1) * 100), 2)
        matches: dict[str, bool | None] = {}
        rs_gains: dict[str, float | None] = {}
        stock_changes: dict[str, float | None] = {}
        known_count = 0
        match_count = 0
        rows = conn.execute(
            "SELECT s.symbol, s.listed_on, c.series_json FROM stocks s JOIN candles c "
            "ON s.market=c.market AND s.symbol=c.symbol WHERE s.market=? ORDER BY s.symbol",
            (market,),
        )
        for symbol, listed_on, series_json in rows:
            s1, s2 = _closes_on_two_dates(series_json, first_iso, second_iso, listed_on, allow_zero_volume=symbol == meta.get(f"benchmark_{market}"))
            matched, rs_gain, stk_gain = compare_two_date_rs(
                s1,
                s2,
                b1,
                b2,
                min_gain_pct=min_gain_pct,
                require_stock_non_decline=require_stock_non_decline,
            )
            matches[symbol] = matched
            rs_gains[symbol] = rs_gain
            stock_changes[symbol] = stk_gain
            if matched is not None:
                known_count += 1
                if matched:
                    match_count += 1

        return {
            "status": "complete",
            "market": market,
            "benchmark": benchmark,
            "first": first_iso,
            "second": second_iso,
            "benchmark_change_pct": bench_change_pct,
            "min_gain_pct": None if min_gain_pct is None else float(min_gain_pct),
            "require_stock_non_decline": require_stock_non_decline,
            "source_id": meta["snapshot_id"],
            "known_count": known_count,
            "match_count": match_count,
            "matches": matches,
            "rs_gains": rs_gains,
            "stock_changes": stock_changes,
        }
    finally:
        conn.close()


def load_bundle_contraction(
    bundle_path: Path, market: str, rule: Contraction | RangeLimit, expected_source_id: str, *, include_known_symbols=False,
) -> dict:
    """Stream a single metric from the same immutable snapshot as the overview."""
    if market not in ("TW", "US"):
        raise ValueError("Invalid market")
    conn = _connect_readonly(bundle_path)
    try:
        meta = _load_meta(conn)
        if expected_source_id != meta["snapshot_id"]:
            raise BundleSourceChangedError("Snapshot changed since overview loaded.")
        sessions = json.loads(meta[f"sessions_{market}"])
        if not isinstance(sessions, list) or not sessions or sessions[-1] != meta[f"as_of_{market}"]:
            raise DataSourceError("data_unavailable", "Invalid market calendar.")

        def observations():
            column = "bounds_json" if isinstance(rule, RangeLimit) else {
                "range": "ranges_json", "true_range": "true_ranges_json", "log_std": "returns_json",
            }[rule.metric]
            for symbol, payload in conn.execute(f"SELECT symbol, {column} FROM volatility WHERE market=?", (market,)):
                try:
                    values = json.loads(payload)
                except (TypeError, ValueError):
                    continue
                if isinstance(values, list):
                    yield symbol, values

        return rule.screen(sessions, observations(), include_known_symbols=include_known_symbols)
    except (sqlite3.Error, KeyError, json.JSONDecodeError) as exc:
        raise DataSourceError("data_unavailable", "Volatility inputs unavailable.") from exc
    finally:
        conn.close()
