"""Tests for atomic SQLite web screener bundle export and read-only queries."""

import base64
from datetime import date, datetime, timezone
from fractions import Fraction
import json
from pathlib import Path
import stat

import pytest

from daily_stock_report.market_data import DataSourceError
from daily_stock_report.models import Bar, Filters, Instrument, Market, PriceSeries, Session, Snapshot
from daily_stock_report.sectors import SectorTaxonomy, rank_market_sectors
from daily_stock_report.verification import build_verification_export
from daily_stock_report.verification_mvp import sample_rankings
from daily_stock_report.web_bundle import (
    WEB_BUNDLE_FILENAME,
    export_web_bundle,
    extract_tw_raw_ohlcv,
    extract_us_raw_ohlcv,
    load_bundle_chart_payload,
    load_screener_overview,
    resolve_bundle_path,
)


def _sessions(start: date, count: int) -> tuple[Session, ...]:
    from datetime import timedelta

    cur = start
    items: list[Session] = []
    while len(items) < count:
        if cur.weekday() < 5:
            items.append(Session(cur, datetime(cur.year, cur.month, cur.day, 21, 0, tzinfo=timezone.utc)))
        cur += timedelta(days=1)
    return tuple(items)


def _sample_market(code: str, benchmark: str, symbols: list[str], sessions: tuple[Session, ...]) -> Market:
    universe = [Instrument(benchmark, "index", None, history_start=sessions[0].date)]
    series = [
        PriceSeries(
            benchmark,
            "split-adjusted-price-v1",
            tuple(Bar(s.date, Fraction(1000 + i), s.closed_at) for i, s in enumerate(sessions)),
        )
    ]
    for idx, sym in enumerate(symbols):
        universe.append(Instrument(sym, "stock", None, history_start=sessions[0].date))
        slope = Fraction(len(symbols) - idx, 2) + Fraction(1, 5)
        bars = tuple(Bar(s.date, Fraction(100) + slope * i, s.closed_at) for i, s in enumerate(sessions))
        series.append(PriceSeries(sym, "split-adjusted-price-v1", bars))
    return Market(
        market=code,
        as_of=sessions[-1].date,
        calendar_id=f"{code.lower()}-cal",
        calendar_version="1",
        universe_id=f"{code.lower()}-univ",
        universe_version="1",
        sessions=sessions,
        universe=tuple(universe),
        series=tuple(series),
        benchmark=benchmark,
        filters=Filters(None, ">=", False, None),
        cutoff=sessions[-1].closed_at,
        price_basis="split-adjusted-price-v1",
        rule_version="ibd-custom-rs-v1",
    )


def test_export_web_bundle_and_query_overview_and_chart(tmp_path):
    sessions = _sessions(date(2025, 4, 1), 320)
    tw_m = _sample_market("TW", "IX0001", ["2330", "2344", "3017", "2303", "2454", "2317", "2308"], sessions)
    us_m = _sample_market("US", "QQQ", ["AVGO", "MU"], sessions)
    snapshot = Snapshot("4", "daily-tw-test", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (tw_m, us_m))
    export = build_verification_export(snapshot)
    sample_prs = sample_rankings(export)

    tw_tax = SectorTaxonomy(
        market="TW",
        version="v2",
        source="test",
        symbol_sectors={
            "2330": ("tw_foundry",),
            "2344": ("tw_memory",),
            "3017": ("tw_thermal",),
            "2303": ("tw_foundry",),
            "2454": ("tw_foundry",),
            "2317": ("tw_foundry",),
            "2308": ("tw_foundry",),
        },
        sector_names={"tw_foundry": "晶圓製造與代工", "tw_memory": "記憶體", "tw_thermal": "散熱與熱管理"},
    )
    us_tax = SectorTaxonomy(
        market="US",
        version="v3",
        source="test",
        symbol_sectors={"AVGO": ("us_ai_compute",), "MU": ("us_memory_storage",)},
        sector_names={"us_ai_compute": "AI運算與邏輯晶片 (AI Compute & Logic Semi)", "us_memory_storage": "記憶體與儲存晶片 (Memory & Storage)"},
    )
    summaries = (
        rank_market_sectors(export.markets[0], tw_tax, sample_prs=sample_prs["TW"], min_members=1),
        rank_market_sectors(export.markets[1], us_tax, sample_prs=sample_prs["US"], min_members=1),
    )

    last_day = sessions[-1].date.isoformat()
    # Provide raw OHLC for 2330 with split ratio 2x relative to snapshot adj close to verify scaling + OHLC clamping.
    tw_adj = float(tw_m.prices("2330")[sessions[-1].date])
    raw_ohlcv = {
        "TW": {"2330": {last_day: (tw_adj * 1.98, tw_adj * 2.04, tw_adj * 1.96, tw_adj * 2.0, 123456.0)}},
        "US": {},
    }
    metadata = {
        "TW": {"2330": {"name": "台積電", "venue": "TSE"}, "2344": {"name": "華邦電", "venue": "TSE"}, "3017": {"name": "奇鋐", "venue": "TSE"}},
        "US": {"AVGO": {"name": "Broadcom Inc.", "venue": "XNAS"}, "MU": {"name": "Micron", "venue": "XNAS"}},
    }

    bundle_path = tmp_path / "20261114" / WEB_BUNDLE_FILENAME
    export_web_bundle(
        bundle_path,
        snapshot=snapshot,
        export=export,
        metadata=metadata,
        taxonomies={"TW": tw_tax, "US": us_tax},
        summaries=summaries,
        sample_prs=sample_prs,
        raw_ohlcv_by_market=raw_ohlcv,
        is_full_market_complete=False,
    )

    assert bundle_path.is_file()
    assert stat.S_IMODE(bundle_path.stat().st_mode) == 0o600
    assert resolve_bundle_path(tmp_path) == bundle_path
    assert resolve_bundle_path(bundle_path.parent) == bundle_path

    tw_overview = load_screener_overview(bundle_path, "TW")
    assert tw_overview["market"] == "TW"
    assert tw_overview["stock_count"] == 7
    assert any(sec["sector_id"] == "tw_foundry" and sec["member_count"] == 5 for sec in tw_overview["sectors"])
    row_2330 = next(r for r in tw_overview["stocks"] if r["symbol"] == "2330")
    assert row_2330["name"] == "台積電"
    assert row_2330["exchange"] == "上市"
    assert row_2330["sector_ids"] == ["tw_foundry"]
    assert row_2330["strong_match"] is True

    payload = load_bundle_chart_payload(bundle_path, "TW", symbol="2330", benchmark="IX0001")
    assert payload["chart_version"] == "1"
    assert payload["market"] == "TW"
    assert payload["stock"]["symbol"] == "2330"
    assert payload["benchmark"]["symbol"] == "IX0001"
    assert payload["stock_meta"]["name"] == "台積電"
    last_bar = payload["stock"]["candles"][-1]
    assert last_bar["date"] == last_day
    assert float(last_bar["close"]) == pytest.approx(tw_adj, rel=1e-4)
    assert float(last_bar["open"]) == pytest.approx(tw_adj * 0.99, rel=1e-3)
    assert float(last_bar["low"]) <= min(float(last_bar["open"]), float(last_bar["close"]))
    assert float(last_bar["high"]) >= max(float(last_bar["open"]), float(last_bar["close"]))

    with pytest.raises(ValueError):
        load_bundle_chart_payload(bundle_path, "TW", symbol="UNKNOWN", benchmark="IX0001")


def test_resolve_bundle_path_prefers_latest_valid_dir_and_rejects_symlink(tmp_path):
    older = tmp_path / "20261113"
    newer = tmp_path / "20261114"
    older.mkdir()
    newer.mkdir()
    (older / WEB_BUNDLE_FILENAME).write_text("old", encoding="utf-8")
    (newer / WEB_BUNDLE_FILENAME).write_text("new", encoding="utf-8")
    assert resolve_bundle_path(tmp_path) == newer / WEB_BUNDLE_FILENAME

    link = tmp_path / "link.sqlite3"
    link.symlink_to(newer / WEB_BUNDLE_FILENAME)
    with pytest.raises(DataSourceError):
        resolve_bundle_path(link)


def test_extract_tw_and_us_raw_ohlcv(tmp_path):
    tw_dir = tmp_path / "tw_prices"
    tw_dir.mkdir()
    tw_payload = {
        "data": [
            {"date": "2026-11-12", "open": 100.0, "high": 105.0, "low": 99.0, "close": 104.0, "volume": 5000},
            {"date": "2026-11-13", "open": 0, "high": 0, "low": 0, "close": 104.0, "volume": 0},
        ]
    }
    raw_tw = json.dumps(tw_payload).encode("utf-8")
    (tw_dir / "prices-2330-00.json").write_text(
        json.dumps({"request_url": "https://api.finmindtrade.com/api/v4/data?data_id=2330", "raw_base64": base64.b64encode(raw_tw).decode("ascii")}),
        encoding="utf-8",
    )
    tw_ohlcv = extract_tw_raw_ohlcv(tw_dir)
    assert tw_ohlcv["2330"]["2026-11-12"] == (100.0, 105.0, 99.0, 104.0, 5000.0)
    assert "2026-11-13" not in tw_ohlcv["2330"]  # zero open excluded safely

    us_dir = tmp_path / "us_dir"
    us_dir.mkdir()
    us_payload = {"results": [{"T": "NVDA", "o": 140.0, "h": 145.0, "l": 139.0, "c": 144.0, "v": 900000}]}
    raw_us = json.dumps(us_payload).encode("utf-8")
    (us_dir / "day-2026-11-12.json").write_text(
        json.dumps({"raw_base64": base64.b64encode(raw_us).decode("ascii")}),
        encoding="utf-8",
    )
    us_ohlcv = extract_us_raw_ohlcv(us_dir)
    assert us_ohlcv["NVDA"]["2026-11-12"] == (140.0, 145.0, 139.0, 144.0, 900000.0)
