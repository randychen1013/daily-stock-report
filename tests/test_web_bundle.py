"""Tests for atomic SQLite web screener bundle export and read-only queries."""

import base64
from datetime import date, datetime, timezone
from fractions import Fraction
import json
from pathlib import Path
import stat
import sqlite3

import pytest

from daily_stock_report.market_data import DataSourceError
from daily_stock_report.models import Bar, Filters, Instrument, Market, PriceSeries, Session, Snapshot
from daily_stock_report.sectors import SectorTaxonomy, rank_market_sectors
from daily_stock_report.verification import build_verification_export, sample_rankings
from daily_stock_report.web_bundle import (
    WEB_BUNDLE_FILENAME,
    export_web_bundle,
    extract_tw_raw_ohlcv,
    extract_us_raw_ohlcv,
    load_bundle_chart_payload,
    load_screener_overview,
    load_bundle_swing_comparison,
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
    assert row_2330["leaf_sector_ids"] == ["tw_foundry"]
    assert "tw_foundry" in row_2330["sector_ids"]
    assert "tw_major_technology" in row_2330["sector_ids"]
    assert row_2330["close_above_sma50"] is True
    assert row_2330["indicators"]["rs_today_breakout"] is True
    assert row_2330["indicators"]["atr14"] is None
    assert row_2330["sector_paths"][0]["small_id"] == "tw_foundry"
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
    for directory, day in ((older, "2026-11-12"), (newer, "2026-11-13")):
        with sqlite3.connect(directory / WEB_BUNDLE_FILENAME) as conn:
            conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
            conn.executemany("INSERT INTO meta VALUES (?,?)", [("snapshot_id", day), ("as_of_TW", day), ("cutoff", day)])
    assert resolve_bundle_path(tmp_path) == newer / WEB_BUNDLE_FILENAME

    corrupt = tmp_path / "20261115"
    corrupt.mkdir()
    (corrupt / WEB_BUNDLE_FILENAME).write_text("not sqlite")
    misleading = tmp_path / "zzz-latest"
    misleading.mkdir()
    (misleading / WEB_BUNDLE_FILENAME).write_text("not sqlite")
    assert resolve_bundle_path(tmp_path) == newer / WEB_BUNDLE_FILENAME

    with sqlite3.connect(older / WEB_BUNDLE_FILENAME) as conn:
        conn.execute("UPDATE meta SET value='2026-11-14' WHERE key='as_of_TW'")
    assert resolve_bundle_path(tmp_path) == older / WEB_BUNDLE_FILENAME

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
    taiex_payload = {
        "data": [
            {"date": "2026-11-12", "open": 23000.0, "max": 23150.0, "min": 22950.0, "close": 23100.0, "Trading_Volume": 5000000},
        ]
    }
    (tw_dir / "taiex-20261112.json").write_text(
        json.dumps({"request_url": "https://api.finmindtrade.com/api/v4/data?data_id=TAIEX", "raw_base64": base64.b64encode(json.dumps(taiex_payload).encode("utf-8")).decode("ascii")}),
        encoding="utf-8",
    )
    tw_ohlcv = extract_tw_raw_ohlcv(tw_dir)
    assert tw_ohlcv["2330"]["2026-11-12"] == (100.0, 105.0, 99.0, 104.0, 5000.0)
    assert tw_ohlcv["IX0001"]["2026-11-12"] == (23000.0, 23150.0, 22950.0, 23100.0, 5000000.0)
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


@pytest.mark.parametrize("source_ohlcv,expected", [(True, True), (False, None)])
def test_bundle_swing_comparison_uses_actual_low_evidence_only(tmp_path, source_ohlcv, expected):
    from datetime import timedelta
    from daily_stock_report.web_bundle import BundleSourceChangedError

    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(9)]
    path = tmp_path / WEB_BUNDLE_FILENAME
    cutoff = datetime(2026, 1, 10, tzinfo=timezone.utc).isoformat()
    with sqlite3.connect(path) as conn:
        conn.executescript("CREATE TABLE meta (key TEXT PRIMARY KEY,value TEXT); CREATE TABLE stocks(market TEXT,symbol TEXT,kind TEXT,listed_on TEXT); CREATE TABLE candles(market TEXT,symbol TEXT,series_json TEXT);")
        conn.executemany("INSERT INTO meta VALUES (?,?)", [("snapshot_id", "swing-test"), ("cutoff", cutoff), ("price_basis", "split-adjusted-price-v1"), ("as_of_TW", days[-1].isoformat()), ("sessions_TW", json.dumps([d.isoformat() for d in days]))])
        for sym, kind, lows in (("B", "index", [12, 11, 10, 12, 11, 8, 10, 12, 13]), ("A", "common_stock", [4, 3, 2, 4, 5, 3, 5, 6, 7])):
            conn.execute("INSERT INTO stocks VALUES (?,?,?,?)", ("TW", sym, kind, None))
            bars = [[day.isoformat(), str(low), str(low + 1), str(low), str(low), 100, source_ohlcv, str(low)] for day, low in zip(days, lows)]
            conn.execute("INSERT INTO candles VALUES (?,?,?)", ("TW", sym, json.dumps(bars)))
    result = load_bundle_swing_comparison(path, "TW", "B", days[2], days[5], left=1, right=1, radius=0, expected_source_id="swing-test")
    assert result["matches"]["A"] is expected
    assert result["status"] == ("complete" if source_ohlcv else "incomplete")
    with pytest.raises(BundleSourceChangedError):
        load_bundle_swing_comparison(path, "TW", "B", days[2], days[5], left=1, right=1, radius=0, expected_source_id="old")
    with pytest.raises(ValueError):
        load_bundle_swing_comparison(path, "TW", "B", days[2], days[5], left=0, right=1, radius=0)


def test_bundle_swing_comparison_evaluates_complete_stocks_when_other_stock_incomplete(tmp_path):
    from datetime import timedelta

    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(9)]
    path = tmp_path / WEB_BUNDLE_FILENAME
    cutoff = datetime(2026, 1, 10, tzinfo=timezone.utc).isoformat()
    with sqlite3.connect(path) as conn:
        conn.executescript("CREATE TABLE meta (key TEXT PRIMARY KEY,value TEXT); CREATE TABLE stocks(market TEXT,symbol TEXT,kind TEXT,listed_on TEXT); CREATE TABLE candles(market TEXT,symbol TEXT,series_json TEXT);")
        conn.executemany("INSERT INTO meta VALUES (?,?)", [("snapshot_id", "swing-partial"), ("cutoff", cutoff), ("price_basis", "split-adjusted-price-v1"), ("as_of_TW", days[-1].isoformat()), ("sessions_TW", json.dumps([d.isoformat() for d in days]))])
        for sym, kind, lows, has_ohlcv in (
            ("B", "index", [12, 11, 10, 12, 11, 8, 10, 12, 13], True),
            ("A", "common_stock", [4, 3, 2, 4, 5, 3, 5, 6, 7], True),
            ("INCOMPLETE", "common_stock", [4, 3, 2, 4, 5, 3, 5, 6, 7], False),
        ):
            conn.execute("INSERT INTO stocks VALUES (?,?,?,?)", ("TW", sym, kind, None))
            bars = [[day.isoformat(), str(low), str(low + 1), str(low), str(low), 100, has_ohlcv, str(low)] for day, low in zip(days, lows)]
            conn.execute("INSERT INTO candles VALUES (?,?,?)", ("TW", sym, json.dumps(bars)))
    result = load_bundle_swing_comparison(path, "TW", "B", days[2], days[5], left=1, right=1, radius=0, expected_source_id="swing-partial")
    assert result["status"] == "incomplete"
    assert result["matches"]["A"] is True
    assert result["matches"]["INCOMPLETE"] is None


def test_export_web_bundle_with_etf_and_emerging_preserves_pr_and_sector_ranks(tmp_path):
    from daily_stock_report.web_bundle import ExtraInstrument

    sessions = _sessions(date(2025, 4, 1), 320)
    tw_m = _sample_market("TW", "IX0001", ["2330", "2344", "3017", "2303", "2454"], sessions)
    us_m = _sample_market("US", "QQQ", ["AVGO", "MU"], sessions)
    snapshot = Snapshot("4", "daily-extra-test", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (tw_m, us_m))
    export = build_verification_export(snapshot)
    sample_prs = sample_rankings(export)

    tw_tax = SectorTaxonomy(
        market="TW",
        version="v2",
        source="test",
        symbol_sectors={s: ("tw_foundry",) for s in ("2330", "2344", "3017", "2303", "2454")},
        sector_names={"tw_foundry": "晶圓製造與代工"},
    )
    us_tax = SectorTaxonomy(
        market="US",
        version="v3",
        source="test",
        symbol_sectors={"AVGO": ("us_ai_compute",), "MU": ("us_memory_storage",)},
        sector_names={"us_ai_compute": "AI運算與邏輯晶片", "us_memory_storage": "記憶體與儲存晶片"},
    )
    summaries = (
        rank_market_sectors(export.markets[0], tw_tax, sample_prs=sample_prs["TW"], min_members=1),
        rank_market_sectors(export.markets[1], us_tax, sample_prs=sample_prs["US"], min_members=1),
    )

    etf_0050_closes = {s.date: Fraction(100 + i) for i, s in enumerate(sessions)}
    emg_7924_start = sessions[-80].date
    emg_7924_closes = {s.date: Fraction(300 + idx) for idx, s in enumerate(sessions[-80:])}
    qqq_closes = {s.date: Fraction(1000 + i) for i, s in enumerate(sessions)}
    spy_closes = {s.date: Fraction(500 + i) for i, s in enumerate(sessions)}

    extras = {
        "TW": [
            ExtraInstrument(
                symbol="0050",
                kind="etf",
                name="元大台灣50",
                exchange="TWSE",
                listed_on=None,
                closes=etf_0050_closes,
                sector_ids=("tw_etf_listed",),
                sector_names={"tw_etf_listed": "上市 ETF"},
            ),
            ExtraInstrument(
                symbol="7924",
                kind="emerging",
                name="TLC-KY",
                exchange="ESB",
                listed_on=emg_7924_start,
                closes=emg_7924_closes,
                sector_ids=("tw_foundry",),
                sector_names={"tw_foundry": "晶圓製造與代工"},
            ),
        ],
        "US": [
            ExtraInstrument(
                symbol="QQQ",
                kind="etf",
                name="Invesco QQQ Trust",
                exchange="XNAS",
                listed_on=None,
                closes=qqq_closes,
                sector_ids=("us_etf_nasdaq",),
                sector_names={"us_etf_nasdaq": "Nasdaq ETF"},
            ),
            ExtraInstrument(
                symbol="SPY",
                kind="etf",
                name="SPDR S&P 500 ETF Trust",
                exchange="ARCX",
                listed_on=None,
                closes=spy_closes,
                sector_ids=("us_etf_arca",),
                sector_names={"us_etf_arca": "NYSE Arca ETF"},
            ),
        ],
    }

    last_iso = sessions[-1].date.isoformat()
    raw_ohlcv = {
        "TW": {
            "IX0001": {last_iso: (2300.0, 2320.0, 2290.0, 2310.0, 5000000.0)},
            "7924": {s.date.isoformat(): (300.0 + idx, 305.0 + idx, 299.0 + idx, 300.0 + idx, 128000.0) for idx, s in enumerate(sessions[-80:])},
        },
        "US": {
            "SPY": {s.date.isoformat(): (500.0 + i, 502.0 + i, 499.0 + i, 500.0 + i, 4000000.0) for i, s in enumerate(sessions)},
        },
    }

    bundle_path = tmp_path / "20261114" / WEB_BUNDLE_FILENAME
    export_web_bundle(
        bundle_path,
        snapshot=snapshot,
        export=export,
        metadata={"TW": {"2330": {"name": "台積電", "venue": "TSE"}}, "US": {"AVGO": {"name": "Broadcom", "venue": "XNAS"}}},
        taxonomies={"TW": tw_tax, "US": us_tax},
        summaries=summaries,
        sample_prs=sample_prs,
        raw_ohlcv_by_market=raw_ohlcv,
        extra_instruments_by_market=extras,
        is_full_market_complete=False,
    )

    tw_overview = load_screener_overview(bundle_path, "TW")
    by_sym_tw = {r["symbol"]: r for r in tw_overview["stocks"]}
    assert by_sym_tw["0050"]["kind"] == "etf"
    assert by_sym_tw["0050"]["eff_pr"] is not None and by_sym_tw["0050"]["equity_eff_pr"] is None
    assert by_sym_tw["0050"]["sma50"] is not None and by_sym_tw["0050"]["sma200"] is not None
    assert by_sym_tw["7924"]["kind"] == "emerging"
    assert by_sym_tw["7924"]["exchange"] == "興櫃"
    assert by_sym_tw["7924"]["sma50"] is not None
    assert by_sym_tw["7924"]["sma150"] is None and by_sym_tw["7924"]["sma200"] is None
    assert by_sym_tw["7924"]["eff_pr"] is not None and by_sym_tw["7924"]["equity_eff_pr"] is None
    foundry_tw = next(s for s in tw_overview["sectors"] if s["sector_id"] == "tw_foundry")
    assert foundry_tw["member_count"] == 6
    assert foundry_tw["active_count"] == 6

    us_overview = load_screener_overview(bundle_path, "US")
    by_sym_us = {r["symbol"]: r for r in us_overview["stocks"]}
    assert "QQQ" in by_sym_us and by_sym_us["QQQ"]["kind"] == "etf"
    assert by_sym_us["SPY"]["kind"] == "etf" and by_sym_us["SPY"]["exchange"] == "NYSE Arca"

    tw_chart = load_bundle_chart_payload(bundle_path, "TW", symbol="7924", benchmark="IX0001")
    assert tw_chart["stock"]["symbol"] == "7924" and len(tw_chart["stock"]["candles"]) == 80
    assert tw_chart["benchmark"]["candles"][-1]["volume"] == 5000000
    us_chart = load_bundle_chart_payload(bundle_path, "US", symbol="SPY", benchmark="QQQ")
    assert us_chart["stock"]["candles"][-1]["volume"] == 4000000

    with sqlite3.connect(bundle_path) as conn:
        bundle_meta = dict(conn.execute("SELECT key, value FROM meta"))
    assert bundle_meta["taxonomy_version_TW"] == "v2"
    assert bundle_meta["taxonomy_version_US"] == "v3"


def test_two_date_stock_rs_rejects_known_zero_volume_but_allows_index_and_close_only():
    from daily_stock_report.web_bundle import _closes_on_two_dates
    first, second = '2026-12-01', '2026-12-02'
    series = json.dumps([
        [first, '50', '50', '50', '50', 0, True, '50', True],
        [second, '51', '51', '51', '51', 0, False, None, False],
    ])
    assert _closes_on_two_dates(series, first, second, None) == (None, Fraction(51))
    assert _closes_on_two_dates(series, first, second, None, allow_zero_volume=True) == (Fraction(50), Fraction(51))


def test_confirmed_unadjusted_event_blocks_only_affected_symbol_and_clears_after_reconciliation(tmp_path):
    from daily_stock_report.momentum import Contraction, RangeLimit
    from daily_stock_report.web_bundle import load_bundle_contraction
    sessions = _sessions(date(2025, 10, 1), 310)
    tw = _sample_market("TW", "IX0001", ["5434", "2330"], sessions)
    snapshot = Snapshot("4", "tw-event", False, "split-adjusted-price-v1",
                        "ibd-custom-rs-v1", sessions[-1].closed_at, (tw,))
    export = build_verification_export(snapshot)
    taxonomy = SectorTaxonomy("TW", "test-v1", "fixture", {}, {})
    raw = {s.date.isoformat(): (100, 100 + span, 100 - span, 100, 10)
           for s, span in zip(sessions[-4:], (5, 5, 1, 1))}
    for applied in (False, True):
        evidence = "2026-11-18" if applied else "2026-11-13"
        path = export_web_bundle(
            tmp_path / f"{evidence}.sqlite3",
            snapshot=snapshot,
            export=export,
            metadata={},
            taxonomies={"TW": taxonomy},
            summaries=(),
            sample_prs=sample_rankings(export),
            source_quality={"TW": {"capital_actions_evidence_as_of": evidence}},
            raw_ohlcv_by_market={"TW": {"5434": raw, "2330": raw}},
        )
        data = load_screener_overview(path, "TW")
        indicators = {row["symbol"]: row["indicators"] for row in data["stocks"]}
        event = indicators["5434"]
        expected = {"5434", "2330"} if applied else {"2330"}
        for rule in (Contraction("true_range", 2, 2, 0, 0, 30), RangeLimit(2, 0, 5)):
            result = load_bundle_contraction(path, "TW", rule, "tw-event", include_known_symbols=True)
            assert result["known_symbols"] == set(result["matches"]) == expected
        assert "bounds_json" not in str(data) and "true_ranges_json" not in str(data)
        assert indicators["2330"]["breakout_252"] is True
        assert indicators["2330"]["close_valid_span"] >= 252
        assert data["source_evidence"]["capital_actions_evidence_as_of"] == evidence
        if applied:
            assert "pending_capital_event" not in event
            assert event["breakout_252"] is True
        else:
            assert event["pending_capital_event"] == "2026-11-18"
            for key in ("breakout_20", "breakout_60", "breakout_252", "close_high_span", "close_valid_span"):
                assert event[key] is None


def test_candle_serialization_preserves_positive_fractional_volume_without_rounding_to_zero(tmp_path):
    from daily_stock_report.candles import is_zero_volume_source_bar
    from daily_stock_report.web_bundle import (
        WEB_BUNDLE_VERSION,
        _build_prices_candles_json,
        _closes_on_two_dates,
    )

    assert WEB_BUNDLE_VERSION == "web-bundle-v5"
    cases = [
        # (day, raw_tuple_or_None, expected_vol, expected_type, expected_source_vol, expected_is_zero)
        (date(2026, 1, 1), (10.0, 11.0, 9.0, 10.0, 0), 0, int, True, True),
        (date(2026, 1, 2), (10.0, 11.0, 9.0, 10.0, 0.0), 0, int, True, True),
        (date(2026, 1, 5), (10.0, 11.0, 9.0, 10.0, -0.0), 0, int, True, True),
        (date(2026, 1, 6), (10.0, 11.0, 9.0, 10.0, 5e-324), 5e-324, float, True, False),
        (date(2026, 1, 7), (10.0, 11.0, 9.0, 10.0, 4e-06), 4e-06, float, True, False),
        (date(2026, 1, 8), (10.0, 11.0, 9.0, 10.0, 0.000287), 0.000287, float, True, False),
        (date(2026, 1, 9), (10.0, 11.0, 9.0, 10.0, 0.031674), 0.031674, float, True, False),
        (date(2026, 1, 12), (10.0, 11.0, 9.0, 10.0, 0.499999), 0.499999, float, True, False),
        (date(2026, 1, 13), (10.0, 11.0, 9.0, 10.0, 0.5), 0.5, float, True, False),
        (date(2026, 1, 14), (10.0, 11.0, 9.0, 10.0, 0.999999), 0.999999, float, True, False),
        (date(2026, 1, 15), (10.0, 11.0, 9.0, 10.0, 1.0), 1, int, True, False),
        (date(2026, 1, 16), (10.0, 11.0, 9.0, 10.0, 2.689105), 3, int, True, False),
        (date(2026, 1, 19), (10.0, 11.0, 9.0, 10.0, 43901254.978883), 43901255, int, True, False),
        (date(2026, 1, 20), (10.0, 11.0, 9.0, 10.0, None), 0, int, False, False),
        (date(2026, 1, 21), (10.0, 11.0, 9.0, 10.0, True), 0, int, False, False),
        (date(2026, 1, 22), (10.0, 11.0, 9.0, 10.0, False), 0, int, False, False),
        (date(2026, 1, 23), (10.0, 11.0, 9.0, 10.0, -1.0), 0, int, False, False),
        (date(2026, 1, 26), (10.0, 11.0, 9.0, 10.0, float("nan")), 0, int, False, False),
        (date(2026, 1, 27), (10.0, 11.0, 9.0, 10.0, float("inf")), 0, int, False, False),
        (date(2026, 1, 28), (10.0, 11.0, 9.0, 0.0, 100.0), 0, int, False, False),
        (date(2026, 1, 29), None, 0, int, False, False),
    ]
    prices = {day: Fraction(100 + idx) for idx, (day, *_rest) in enumerate(cases)}
    raw_map = {day.isoformat(): raw for day, raw, *_rest in cases if raw is not None}
    series_json = _build_prices_candles_json(prices, set(prices), raw_map)
    parsed = {bar[0]: bar for bar in json.loads(series_json)}

    for day, _raw, exp_vol, exp_type, exp_src, exp_zero in cases:
        bar = parsed[day.isoformat()]
        assert type(bar[5]) is exp_type, (day, bar[5], type(bar[5]))
        assert bar[5] == exp_vol, (day, bar[5], exp_vol)
        assert bar[8] is exp_src, (day, bar[8], exp_src)
        assert is_zero_volume_source_bar(bar) is exp_zero, (day, bar)

    # Two-date RS accepts fractional positive volume and still rejects exact zero volume.
    assert _closes_on_two_dates(series_json, "2026-01-01", "2026-01-09", None) == (None, Fraction(106))
    assert _closes_on_two_dates(series_json, "2026-01-09", "2026-01-13", None) == (Fraction(106), Fraction(108))

    # Full bundle export + chart payload round-trip retains sub-1 volume and provenance.
    sessions = _sessions(date(2026, 1, 1), 10)
    us = _sample_market("US", "QQQ", ["RUBI"], sessions)
    snapshot = Snapshot("5", "us-frac", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (us,))
    export = build_verification_export(snapshot)
    rubi_raw = {
        sessions[0].date.isoformat(): (10.0, 11.0, 9.0, 10.0, 0.0),
        sessions[1].date.isoformat(): (10.0, 11.0, 9.0, 10.0, 0.031674),
        sessions[2].date.isoformat(): (10.0, 11.0, 9.0, 10.0, 4e-06),
        sessions[3].date.isoformat(): (10.0, 11.0, 9.0, 10.0, None),
    }
    bundle_path = tmp_path / WEB_BUNDLE_FILENAME
    export_web_bundle(
        bundle_path,
        snapshot=snapshot,
        export=export,
        metadata={"US": {"RUBI": {"name": "Rubico", "venue": "XNAS"}}},
        taxonomies={"US": SectorTaxonomy("US", "test-v1", "fixture", {}, {})},
        summaries=(),
        sample_prs=sample_rankings(export),
        raw_ohlcv_by_market={"US": {"RUBI": rubi_raw}},
    )
    payload = load_bundle_chart_payload(bundle_path, "US", symbol="RUBI", benchmark="QQQ")
    by_day = {c["date"]: c for c in payload["stock"]["candles"]}
    assert by_day[sessions[0].date.isoformat()]["volume"] == 0
    assert by_day[sessions[0].date.isoformat()]["source_volume"] is True
    assert by_day[sessions[1].date.isoformat()]["volume"] == 0.031674
    assert by_day[sessions[1].date.isoformat()]["source_volume"] is True
    assert by_day[sessions[2].date.isoformat()]["volume"] == 4e-06
    assert by_day[sessions[2].date.isoformat()]["source_volume"] is True
    assert by_day[sessions[3].date.isoformat()]["volume"] == 0
    assert by_day[sessions[3].date.isoformat()]["source_volume"] is False

    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer

    mcp = ReadOnlyStockMcpServer(output_dir=tmp_path, base_url="https://stocks.example.test")
    mcp_candles = {
        c["date"]: c["volume"]
        for c in mcp.call_tool("get_stock_candles", {"market": "US", "symbols": ["RUBI"], "bars": 10})["series"]["RUBI"]["candles"]
    }
    assert mcp_candles[sessions[0].date.isoformat()] == 0.0
    assert mcp_candles[sessions[1].date.isoformat()] == 0.031674
    assert mcp_candles[sessions[2].date.isoformat()] == 4e-06
    assert mcp_candles[sessions[3].date.isoformat()] is None
