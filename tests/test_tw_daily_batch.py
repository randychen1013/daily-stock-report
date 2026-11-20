"""TDD tests for fast Taiwan 3-table daily market-data batches and base+overlay snapshots."""

from __future__ import annotations

import base64
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.market_data.daily_sync import refresh_tw_source
from daily_stock_report.market_data.tw_daily_batch import (
    TPEX_ESB_LATEST_URL,
    TPEX_MAINBOARD_QUOTES_URL,
    TWSE_STOCK_DAY_ALL_URL,
    fetch_tw_daily_batch,
    parse_tpex_esb_latest_statistics,
    parse_tpex_mainboard_quotes,
    parse_twse_stock_day_all_csv,
)
from daily_stock_report.market_data.tw_verification_fetch import requests_for
from daily_stock_report.market_data.tw_verification_snapshot import load_tw_verification_snapshot
from daily_stock_report.web_bundle import extract_tw_raw_ohlcv


def _b64_source(url: str, payload: dict, retrieved_at: str = "2026-11-16T08:00:00+00:00") -> dict:
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
    return {
        "request_url": url,
        "retrieved_at": retrieved_at,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "raw_base64": base64.b64encode(raw).decode("ascii"),
    }


def _build_complete_tw_fixture(
    tmp_path: Path,
    *,
    sessions: list[str],
    symbols: list[dict],
    closes_by_sym: dict[str, dict[str, float]],
    raw_events: dict | None = None,
) -> dict[str, str]:
    as_of = sessions[-1]
    src = tmp_path / "base-source"
    prices = tmp_path / "base-prices"
    events = tmp_path / "base-events"
    src.mkdir(mode=0o700)
    prices.mkdir(mode=0o700)
    events.mkdir(mode=0o700)

    plan = {
        "schema": "tw-source-candidate-plan-v1",
        "as_of": as_of,
        "calendar": list(sessions),
        "benchmark": "IX0001",
        "universe": symbols,
        "full_market_verified": False,
    }
    plan["plan_sha256"] = hashlib.sha256(
        json.dumps(plan, sort_keys=True, ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    save_private_json(src / "plan.json", plan)

    taiex_payload = {
        "symbol": "IX0001",
        "data": [{"date": d, "close": 22500.0 + idx * 10} for idx, d in enumerate(sessions)],
    }
    save_private_json(src / "taiex-first.json", taiex_payload)
    save_private_json(
        src / "manifest.json",
        {
            "records": [
                {
                    "request": "taiex-first",
                    "sha256": hashlib.sha256((src / "taiex-first.json").read_bytes()).hexdigest(),
                }
            ]
        },
    )
    stock_info = [
        {"stock_id": u["symbol"], "type": u.get("venue", "twse"), "date": u["listed_on"], "stock_name": u["name"]}
        for u in symbols
    ]
    save_private_json(src / "stock-info.json", {"data": stock_info})
    save_private_json(src / "twse-companies.json", [])
    save_private_json(src / "tpex-companies.json", [])
    save_private_json(src / "tib-list.json", [])

    for req in requests_for(plan, "prices"):
        sym = req["symbol"]
        q = parse_qs(urlsplit(req["url"]).query)
        start, end = q["from"][0], q["to"][0]
        rows = []
        for d in sessions:
            if start <= d <= end and d in closes_by_sym.get(sym, {}):
                c = closes_by_sym[sym][d]
                rows.append(
                    {
                        "date": d,
                        "open": c,
                        "high": c,
                        "low": c,
                        "close": c,
                        "volume": 1000,
                        "change": 0,
                    }
                )
        payload = {"symbol": sym, "data": rows}
        save_private_json(prices / req["file"], _b64_source(req["url"], payload, f"{as_of}T08:00:00+00:00"))

    if raw_events:
        for name, content in raw_events.items():
            save_private_json(events / f"{name}.json", content)

    return {
        "tw_source_dir": str(src),
        "tw_prices_dir": str(prices),
        "tw_events_dir": str(events),
    }


def test_parsers_handle_roc_dates_zero_trade_and_reject_stale():
    twse_csv = (
        '"日期","證券代號","證券名稱","成交股數","成交金額","開盤價","最高價","最低價","收盤價","漲跌價差","成交筆數"\n'
        '"1151116","2330","台積電","52,604,545","118,000,000","2,340.00","2,350.00","2,215.00","2,215.00","-125.00","99,000"\n'
        '"1151116","00999","冷門ETF","0","0","--","--","--","--","0.00","0"\n'
    ).encode("utf-8")
    twse_bars = parse_twse_stock_day_all_csv(twse_csv, "2026-11-16")
    assert twse_bars["2330"]["status"] == "ok"
    assert twse_bars["2330"]["close"] == "2215"
    assert twse_bars["2330"]["volume"] == 52604545
    assert twse_bars["00999"] == {"status": "zero", "source": "twse_stock_day_all"}

    with pytest.raises(ValueError, match="date"):
        parse_twse_stock_day_all_csv(twse_csv, "2026-11-17")

    bad_ohlc_csv = (
        '"日期","證券代號","證券名稱","成交股數","成交金額","開盤價","最高價","最低價","收盤價","漲跌價差","成交筆數"\n'
        '"1151116","2330","台積電","1000","1000","100","105","102","99","0","1"\n'
    ).encode("utf-8")
    with pytest.raises(ValueError, match="OHLC"):
        parse_twse_stock_day_all_csv(bad_ohlc_csv, "2026-11-16")

    tpex_json = json.dumps(
        [
            {
                "Date": "1151116",
                "SecuritiesCompanyCode": "1240",
                "Close": "53.70",
                "Open": "53.80",
                "High": "53.90",
                "Low": "53.50",
                "TradingShares": "13000",
            },
            {
                "Date": "1151116",
                "SecuritiesCompanyCode": "6999",
                "Close": "----",
                "Open": "----",
                "High": "----",
                "Low": "----",
                "TradingShares": "0",
            },
        ]
    ).encode("utf-8")
    tpex_bars = parse_tpex_mainboard_quotes(tpex_json, "2026-11-16")
    assert tpex_bars["1240"]["close"] == "53.7"
    assert tpex_bars["1240"]["volume"] == 13000
    assert tpex_bars["6999"] == {"status": "zero", "source": "tpex_mainboard_quotes"}

    with pytest.raises(ValueError, match="date"):
        parse_tpex_mainboard_quotes(tpex_json, "2026-11-17")

    esb_json = json.dumps(
        [
            {
                "Date": "1151116",
                "SecuritiesCompanyCode": "7924",
                "Highest": "92.50",
                "Lowest": "88.00",
                "Average": "90.12",
                "LatestPrice": "91.80",
                "TransactionVolume": "15000",
            },
            {
                "Date": "1151116",
                "SecuritiesCompanyCode": "7999",
                "Highest": "0",
                "Lowest": "0",
                "Average": "0",
                "LatestPrice": "0",
                "TransactionVolume": "0",
            },
        ]
    ).encode("utf-8")
    esb_bars = parse_tpex_esb_latest_statistics(esb_json, "2026-11-16")
    assert esb_bars["7924"]["close"] == "91.8"
    assert esb_bars["7924"]["high"] == "92.5"
    assert esb_bars["7924"]["low"] == "88"
    assert esb_bars["7999"] == {"status": "zero", "source": "tpex_esb_latest_statistics"}


def test_fetch_tw_daily_batch_uses_three_tables_plus_selective_fugle_only(tmp_path):
    calls: list[str] = []

    def transport(url: str, headers: dict[str, str]) -> bytes:
        calls.append(url)
        if url == TWSE_STOCK_DAY_ALL_URL:
            return (
                '"日期","證券代號","證券名稱","成交股數","成交金額","開盤價","最高價","最低價","收盤價","漲跌價差","成交筆數"\n'
                '"1151116","2330","台積電","1000","1000","2300","2350","2215","2215","0","1"\n'
                '"1151116","0050","元大台灣50","2000","1000","190","192","189","191","1","2"\n'
            ).encode("utf-8")
        if url == TPEX_MAINBOARD_QUOTES_URL:
            return json.dumps(
                [
                    {
                        "Date": "1151116",
                        "SecuritiesCompanyCode": "1240",
                        "Close": "53.70",
                        "Open": "53.80",
                        "High": "53.90",
                        "Low": "53.50",
                        "TradingShares": "13000",
                    }
                ]
            ).encode("utf-8")
        if url == TPEX_ESB_LATEST_URL:
            return json.dumps(
                [
                    {
                        "Date": "1151116",
                        "SecuritiesCompanyCode": "7924",
                        "Highest": "92.5",
                        "Lowest": "88.0",
                        "Average": "90.0",
                        "LatestPrice": "91.8",
                        "TransactionVolume": "15000",
                    }
                ]
            ).encode("utf-8")
        if url.startswith("https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/1589"):
            return json.dumps(
                {
                    "symbol": "1589",
                    "data": [
                        {
                            "date": "2026-11-16",
                            "open": 41.0,
                            "high": 42.0,
                            "low": 40.5,
                            "close": 41.5,
                            "volume": 500,
                        }
                    ],
                }
            ).encode("utf-8")
        if url in ("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"):
            raise ValueError("offline")
        raise AssertionError(f"Unexpected URL: {url}")

    dest = tmp_path / "daily"
    dest.mkdir(mode=0o700)
    post_close = datetime(2026, 11, 16, 14, 0, tzinfo=timezone.utc).timestamp()

    batch_path = fetch_tw_daily_batch(
        date(2026, 11, 16),
        ["2330", "1240", "1589", "0050", "7924", "IX0001"],
        "fugle-secret-token",
        dest,
        transport=transport,
        sleep=lambda _: None,
        clock=lambda: post_close,
    )

    assert batch_path == dest / "day-2026-11-16.json"
    assert (batch_path.stat().st_mode & 0o077) == 0
    assert calls == [
        TWSE_STOCK_DAY_ALL_URL,
        TPEX_MAINBOARD_QUOTES_URL,
        TPEX_ESB_LATEST_URL,
        (
            "https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/1589"
            "?from=2026-11-16&to=2026-11-16&timeframe=D&adjusted=false&sort=asc&fields=open%2Chigh%2Clow%2Cclose%2Cvolume%2Cchange"
        ),
    ]
    saved = json.loads(batch_path.read_text(encoding="utf-8"))
    assert saved["schema"] == "tw-daily-batch-v1"
    assert saved["date"] == "2026-11-16"
    assert saved["bars"]["2330"]["close"] == "2215"
    assert saved["bars"]["1240"]["close"] == "53.7"
    assert saved["bars"]["0050"]["close"] == "191"
    assert saved["bars"]["7924"]["close"] == "91.8"
    assert saved["bars"]["1589"]["close"] == "41.5"
    assert saved["bars"]["1589"]["source"] == "fugle_fallback"
    assert "fugle-secret-token" not in batch_path.read_text(encoding="utf-8")


def test_fetch_tw_daily_batch_rejects_pre_close_clock(tmp_path):
    dest = tmp_path / "daily"
    dest.mkdir(mode=0o700)
    pre_close = datetime(2026, 11, 16, 4, 0, tzinfo=timezone.utc).timestamp()  # 12:00 Asia/Taipei
    with pytest.raises(ValueError, match="close"):
        fetch_tw_daily_batch(
            date(2026, 11, 16),
            ["2330"],
            "fugle-secret-token",
            dest,
            transport=lambda *_: b"",
            sleep=lambda _: None,
            clock=lambda: pre_close,
        )


def test_multi_day_overlay_with_adjustment_and_ohlcv(tmp_path, monkeypatch):
    # Past dates (11-10/11-11 -> 11-12 -> 11-13) so local wall-clock st_mtime is >= tw_session_close
    sources = _build_complete_tw_fixture(
        tmp_path,
        sessions=["2026-11-10", "2026-11-11"],
        symbols=[
            {"symbol": "2330", "listed_on": "1994-09-05", "name": "TSMC", "venue": "twse"},
            {"symbol": "2317", "listed_on": "1991-06-18", "name": "ZeroCo", "venue": "twse"},
        ],
        closes_by_sym={
            "2330": {"2026-11-10": 100.0, "2026-11-11": 100.0},
            "2317": {"2026-11-10": 50.0, "2026-11-11": 50.0},
        },
        raw_events={
            # 1-for-1 stock dividend (1000 shares per 1000 held -> 2x factor) effective 2026-11-12
            "twse_twt49u": {
                "data": [
                    ["115年11月12日", "2330", "台積電", "100", "50", "0", "權", "", "", "", "", "20261112,2330"]
                ]
            },
            "twse_twt49u_details": {
                "20261112,2330": {
                    "data": [["20261112", "2330", "台積電", "100", "1000", "0", "0"]]
                }
            },
        },
    )

    monkeypatch.setattr(
        "daily_stock_report.market_data.daily_sync.collect_tw",
        lambda *a, **kw: pytest.fail("fast daily batch must not invoke full collect_tw"),
    )

    def make_transport(day_iso: str, roc_day: str, prices_by_sym: dict[str, tuple[str, str]]):
        def _transport(url: str, headers: dict[str, str]) -> bytes:
            if "candles/IX0001" in url:
                q = parse_qs(urlsplit(url).query)
                all_days = ["2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13"]
                rows = [{"date": d, "close": 22500.0 + idx * 10} for idx, d in enumerate(all_days) if q["from"][0] <= d <= q["to"][0] and d <= day_iso]
                return json.dumps({"symbol": "IX0001", "data": rows}).encode("utf-8")
            if url == TWSE_STOCK_DAY_ALL_URL:
                lines = ['"日期","證券代號","證券名稱","成交股數","成交金額","開盤價","最高價","最低價","收盤價","漲跌價差","成交筆數"']
                for sym, (close_s, vol_s) in prices_by_sym.items():
                    if vol_s == "0":
                        lines.append(f'"{roc_day}","{sym}","{sym}","0","0","--","--","--","--","0","0"')
                    else:
                        lines.append(f'"{roc_day}","{sym}","{sym}","{vol_s}","1000","{close_s}","{close_s}","{close_s}","{close_s}","0","1"')
                return ("\n".join(lines) + "\n").encode("utf-8")
            if url == TPEX_MAINBOARD_QUOTES_URL:
                return json.dumps(
                    [{"Date": roc_day, "SecuritiesCompanyCode": "006201", "Close": "10.0", "Open": "10.0", "High": "10.0", "Low": "10.0", "TradingShares": "100"}]
                ).encode("utf-8")
            if url == TPEX_ESB_LATEST_URL:
                return json.dumps(
                    [{"Date": roc_day, "SecuritiesCompanyCode": "7924", "Highest": "91", "Lowest": "89", "Average": "90", "LatestPrice": "90", "TransactionVolume": "1000"}]
                ).encode("utf-8")
            if url in ("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"):
                raise ValueError("offline")
            raise AssertionError(f"Unexpected URL: {url}")

        return _transport

    # Day 1: 2026-11-12 (2330 ex-rights -> close 52.0; 2317 zero-trade)
    t1 = make_transport("2026-11-12", "1151112", {"2330": ("52", "1000"), "2317": ("0", "0")})
    clk1 = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc).timestamp()  # 18:00 Taipei
    s1 = refresh_tw_source(
        sources, tmp_path / "TW-2026-11-12", date(2026, 11, 12), "fugle-key",
        transport=t1, sleep=lambda _: None, clock=lambda: clk1,
    )
    assert s1["tw_prices_dir"] == sources["tw_prices_dir"]
    assert Path(s1["tw_daily_dir"], "day-2026-11-12.json").is_file()
    assert json.loads((Path(s1["tw_source_dir"]) / "base-plan.json").read_text())["as_of"] == "2026-11-11"

    # Day 2: 2026-11-13 (2330 close 55.0; 2317 close 51.0)
    t2 = make_transport("2026-11-13", "1151113", {"2330": ("55", "2000"), "2317": ("51", "500")})
    clk2 = datetime(2026, 11, 13, 10, 0, tzinfo=timezone.utc).timestamp()
    s2 = refresh_tw_source(
        s1, tmp_path / "TW-2026-11-13", date(2026, 11, 13), "fugle-key",
        transport=t2, sleep=lambda _: None, clock=lambda: clk2,
    )
    assert s2["tw_prices_dir"] == sources["tw_prices_dir"]
    assert Path(s2["tw_daily_dir"], "day-2026-11-12.json").is_file()
    assert Path(s2["tw_daily_dir"], "day-2026-11-13.json").is_file()

    payload = load_tw_verification_snapshot(
        s2["tw_source_dir"],
        s2["tw_prices_dir"],
        events_dir=s2["tw_events_dir"],
        daily_dir=s2["tw_daily_dir"],
    )
    tw_series = {
        row["symbol"]: {b["date"]: b["close"] for b in row["bars"]}
        for row in payload["payload"]["markets"][0]["series"]
    }
    # 2026-11-10/11 unadjusted 100 halved by 2026-11-12 100% stock dividend -> "50"; post-ex days untouched!
    assert tw_series["2330"] == {
        "2026-11-10": "50",
        "2026-11-11": "50",
        "2026-11-12": "52",
        "2026-11-13": "55",
    }
    # Zero-trade day 2026-11-12 for 2317 is NOT fabricated, omitted from bars, and recorded in quality!
    assert "2026-11-12" not in tw_series["2317"]
    assert tw_series["2317"]["2026-11-13"] == "51"
    assert payload["quality"]["rows"]["2317"]["nonpositive_bar_sessions"] == ["2026-11-12"]
    assert payload["quality"]["rows"]["2317"]["missing_bar_sessions"] == []

    # Raw OHLCV extraction includes daily batch bars (including ETF/ESB)
    raw = extract_tw_raw_ohlcv(s2["tw_prices_dir"], s2["tw_daily_dir"])
    assert raw["2330"]["2026-11-12"][3] == 52.0
    assert raw["2330"]["2026-11-13"] == (55.0, 55.0, 55.0, 55.0, 2000.0)
    assert raw["7924"]["2026-11-13"][3] == 90.0
    assert "2026-11-12" not in raw["2317"]


def test_multi_day_gap_fills_intermediate_missed_session_via_selective_fugle(tmp_path, monkeypatch):
    sources = _build_complete_tw_fixture(
        tmp_path,
        sessions=["2026-11-11"],
        symbols=[{"symbol": "2330", "listed_on": "1994-09-05", "name": "TSMC", "venue": "twse"}],
        closes_by_sym={"2330": {"2026-11-11": 2100.0}},
    )
    monkeypatch.setattr(
        "daily_stock_report.market_data.daily_sync.collect_tw",
        lambda *a, **kw: pytest.fail("gap fill must use daily batch, not full collect_tw"),
    )
    calls: list[str] = []

    def transport(url: str, headers: dict[str, str]) -> bytes:
        calls.append(url)
        if "candles/IX0001" in url:
            rows = [{"date": d, "close": 22500.0 + i} for i, d in enumerate(["2026-11-11", "2026-11-12", "2026-11-13"])]
            return json.dumps({"symbol": "IX0001", "data": rows}).encode("utf-8")
        if "candles/2330" in url:
            q = parse_qs(urlsplit(url).query)
            assert q["from"] == ["2026-11-12"] and q["to"] == ["2026-11-12"]
            return json.dumps(
                {"symbol": "2330", "data": [{"date": "2026-11-12", "open": 2110, "high": 2120, "low": 2100, "close": 2115, "volume": 100}]}
            ).encode("utf-8")
        if url == TWSE_STOCK_DAY_ALL_URL:
            return (
                '"日期","證券代號","證券名稱","成交股數","成交金額","開盤價","最高價","最低價","收盤價","漲跌價差","成交筆數"\n'
                '"1151113","2330","台積電","200","1000","2120","2130","2110","2125","10","2"\n'
            ).encode("utf-8")
        if url == TPEX_MAINBOARD_QUOTES_URL:
            return json.dumps([{"Date": "1151113", "SecuritiesCompanyCode": "1240", "Close": "50", "Open": "50", "High": "50", "Low": "50", "TradingShares": "10"}]).encode("utf-8")
        if url == TPEX_ESB_LATEST_URL:
            return json.dumps([{"Date": "1151113", "SecuritiesCompanyCode": "7924", "Highest": "91", "Lowest": "89", "Average": "90", "LatestPrice": "90", "TransactionVolume": "10"}]).encode("utf-8")
        if url in ("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"):
            raise ValueError("offline")
        raise AssertionError(f"Unexpected URL: {url}")

    clk = datetime(2026, 11, 13, 10, 0, tzinfo=timezone.utc).timestamp()
    updated = refresh_tw_source(
        sources, tmp_path / "TW-2026-11-13", date(2026, 11, 13), "fugle-key",
        transport=transport, sleep=lambda _: None, clock=lambda: clk,
    )
    payload = load_tw_verification_snapshot(
        updated["tw_source_dir"],
        updated["tw_prices_dir"],
        daily_dir=updated["tw_daily_dir"],
    )
    series_2330 = {
        b["date"]: b["close"]
        for b in next(s["bars"] for s in payload["payload"]["markets"][0]["series"] if s["symbol"] == "2330")
    }
    assert series_2330 == {"2026-11-11": "2100", "2026-11-12": "2115", "2026-11-13": "2125"}


def test_run_daily_verification_wires_tw_daily_dir_and_feeds_extras(tmp_path, monkeypatch):
    import sqlite3
    from datetime import timedelta
    from daily_stock_report.models import Snapshot
    from daily_stock_report.snapshot import BASIS, RULE, UNRESOLVED_SCHEMA
    from daily_stock_report.verification_runner import run_daily_verification
    from tests.test_verification_runner import _make_market, _make_sessions, _write_us_details_fixtures

    # 260 sessions ending on or just before 2026-11-13 (base = first 259; last day = daily batch)
    us_session_objs = _make_sessions(2025, 11, 17, 260, 21)
    sessions = [s.date.isoformat() for s in us_session_objs]
    final_day_str = sessions[-1]
    roc_day = f"{int(final_day_str[:4]) - 1911}{final_day_str[5:7]}{final_day_str[8:10]}"

    base_sessions = sessions[:-1]
    tw_sources = _build_complete_tw_fixture(
        tmp_path,
        sessions=base_sessions,
        symbols=[{"symbol": "2330", "listed_on": "1994-09-05", "name": "TSMC", "venue": "twse"}],
        closes_by_sym={"2330": {d: 1000.0 + i for i, d in enumerate(base_sessions)}},
    )
    tw_src = Path(tw_sources["tw_source_dir"])
    tw_extras = tmp_path / "tw-extras"
    tw_extras.mkdir(mode=0o700)
    tw_events = Path(tw_sources["tw_events_dir"])
    save_private_json(
        tw_src / "stock-info.json",
        {
            "data": [
                {"stock_id": "2330", "type": "twse", "date": final_day_str, "stock_name": "TSMC"},
                {"stock_id": "0050", "type": "twse", "industry_category": "ETF", "date": final_day_str, "stock_name": "Yuanta 50"},
            ]
        },
        replace=True,
    )
    save_private_json(
        tw_src / "twse-companies.json",
        [{"公司代號": "0050", "公司名稱": "元大台灣50", "上市日期": "20030630", "產業別": "ETF"}],
        replace=True,
    )
    save_private_json(
        tw_events / "tpex_esb_companies.json",
        [{"SecuritiesCompanyCode": "7924", "CompanyName": "雅辰創新", "ListingDate": "20240101", "SecuritiesIndustryCode": "01"}],
        replace=True,
    )
    for sym, base_p in (("0050", 180.0), ("7924", 88.0)):
        url = (
            f"https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/{sym}"
            f"?from={base_sessions[0]}&to={base_sessions[-1]}&timeframe=D&adjusted=false&sort=asc&fields=open%2Chigh%2Clow%2Cclose%2Cvolume%2Cchange"
        )
        payload = {"symbol": sym, "data": [{"date": d, "open": base_p, "high": base_p, "low": base_p, "close": base_p, "volume": 100} for d in base_sessions]}
        save_private_json(tw_extras / f"prices-{sym}-00.json", _b64_source(url, payload, f"{base_sessions[-1]}T08:00:00+00:00"))
    tw_sources["tw_extras_dir"] = str(tw_extras)

    def tw_transport(url: str, headers: dict[str, str]) -> bytes:
        if "candles/IX0001" in url:
            q = parse_qs(urlsplit(url).query)
            rows = [{"date": d, "close": 22500.0 + i} for i, d in enumerate(sessions) if q["from"][0] <= d <= q["to"][0]]
            return json.dumps({"symbol": "IX0001", "data": rows}).encode("utf-8")
        if url == TWSE_STOCK_DAY_ALL_URL:
            return (
                '"日期","證券代號","證券名稱","成交股數","成交金額","開盤價","最高價","最低價","收盤價","漲跌價差","成交筆數"\n'
                f'"{roc_day}","2330","台積電","1000","1000","1050","1060","1045","1055","5","1"\n'
                f'"{roc_day}","0050","元大台灣50","2000","1000","191","192","190","191.5","1","2"\n'
            ).encode("utf-8")
        if url == TPEX_MAINBOARD_QUOTES_URL:
            return json.dumps([{"Date": roc_day, "SecuritiesCompanyCode": "1240", "Close": "50", "Open": "50", "High": "50", "Low": "50", "TradingShares": "10"}]).encode("utf-8")
        if url == TPEX_ESB_LATEST_URL:
            return json.dumps([{"Date": roc_day, "SecuritiesCompanyCode": "7924", "Highest": "96", "Lowest": "93", "Average": "94", "LatestPrice": "95", "TransactionVolume": "3000"}]).encode("utf-8")
        if url in ("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"):
            raise ValueError("offline")
        raise AssertionError(f"Unexpected URL: {url}")

    final_day_obj = date.fromisoformat(final_day_str)
    clk = datetime(final_day_obj.year, final_day_obj.month, final_day_obj.day, 10, 0, tzinfo=timezone.utc).timestamp()
    tw_updated = refresh_tw_source(
        tw_sources, tmp_path / f"TW-{final_day_str}", final_day_obj, "fugle-key",
        transport=tw_transport, sleep=lambda _: None, clock=lambda: clk,
    )

    us_symbols = ["AAPL", "MSFT"]
    us_market = _make_market("US", "QQQ", us_symbols, us_session_objs)
    us_snap = Snapshot(UNRESOLVED_SCHEMA, "us-snap-1", False, BASIS, RULE, us_session_objs[-1].closed_at, (us_market,))
    us_dir = tmp_path / "us-dir"
    _write_us_details_fixtures(us_dir, us_market.as_of, us_symbols)
    us_meta = {"US": {s: {"name": f"US Corp {s}", "venue": "XNAS", "notes": []} for s in us_symbols}}
    monkeypatch.setattr(
        "daily_stock_report.verification_runner.load_us_verification_snapshot",
        lambda *args, **kwargs: {"snapshot": us_snap, "metadata": us_meta, "quality": {"candidate_count": len(us_symbols)}},
    )

    out_dir = tmp_path / "outputs"
    result = run_daily_verification(
        tw_source_dir=tw_updated["tw_source_dir"],
        tw_prices_dir=tw_updated["tw_prices_dir"],
        tw_events_dir=tw_updated["tw_events_dir"],
        tw_extras_dir=tw_updated["tw_extras_dir"],
        tw_daily_dir=tw_updated["tw_daily_dir"],
        us_dir=us_dir,
        output_dir=out_dir,
    )
    bundle = Path(result["web_bundle_path"])
    assert bundle.is_file()
    conn = sqlite3.connect(bundle)
    try:
        rows = dict(conn.execute("SELECT symbol, close FROM stocks WHERE market='TW'").fetchall())
        assert rows["2330"] == pytest.approx(1055.0)
        assert rows["0050"] == pytest.approx(191.5)
        assert rows["7924"] == pytest.approx(95.0)
        candles_0050 = json.loads(
            conn.execute("SELECT series_json FROM candles WHERE market='TW' AND symbol='0050'").fetchone()[0]
        )
        assert candles_0050[-1][0] == final_day_str and float(candles_0050[-1][4]) == pytest.approx(191.5)
        assert candles_0050[-1][5] == 2000 and candles_0050[-1][6] is True
    finally:
        conn.close()


def test_tw_daily_batch_skips_prior_consecutive_delisted_404_without_burning_fugle_quota(tmp_path):
    from daily_stock_report.market_data.daily_sync import _known_delisted_tw_symbols
    from daily_stock_report.market_data.tw_daily_batch import (
        DAILY_BATCH_SCHEMA,
        TPEX_ESB_LATEST_URL,
        TPEX_MAINBOARD_QUOTES_URL,
        TWSE_STOCK_DAY_ALL_URL,
        fetch_tw_daily_batch,
    )

    daily_dir = tmp_path / "daily"
    daily_dir.mkdir(mode=0o700)
    # 9999 returned fugle_404 on two consecutive sessions; 8888 only once.
    for day_iso, bars in (
        ("2026-11-17", {"9999": {"status": "fugle_404", "source": "fugle_fallback"}}),
        ("2026-11-18", {
            "9999": {"status": "fugle_404", "source": "fugle_fallback"},
            "8888": {"status": "fugle_404", "source": "fugle_fallback"},
        }),
    ):
        save_private_json(daily_dir / f"day-{day_iso}.json", {
            "schema": DAILY_BATCH_SCHEMA, "date": day_iso, "retrieved_at": "2026-11-18T10:00:00+00:00",
            "bars": bars,
        })

    known = _known_delisted_tw_symbols(daily_dir)
    assert known == {"9999"}

    fugle_calls = []

    def transport(url, headers):
        if url == TWSE_STOCK_DAY_ALL_URL:
            return (
                "日期,證券代號,證券名稱,成交股數,成交金額,開盤價,最高價,最低價,收盤價,漲跌價差,成交筆數\n"
                '"1151119","2330","台積電","1000","1000000","1000","1010","995","1005","5","100"\n'
            ).encode("utf-8")
        if url == TPEX_MAINBOARD_QUOTES_URL:
            return json.dumps([{"Date": "1151119", "SecuritiesCompanyCode": "006201", "Close": "10", "Open": "10", "High": "10", "Low": "10", "TradingShares": "100"}]).encode("utf-8")
        if url == TPEX_ESB_LATEST_URL:
            return json.dumps([{"Date": "1151119", "SecuritiesCompanyCode": "7924", "Highest": "91", "Lowest": "89", "LatestPrice": "90", "TransactionVolume": "100"}]).encode("utf-8")
        if "api.fugle.tw" in url:
            fugle_calls.append(url)
            return json.dumps({"symbol": "8888", "data": []}).encode("utf-8")
        if url in ("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"):
            raise ValueError("offline")
        raise AssertionError(f"Unexpected URL: {url}")

    clk = datetime(2026, 11, 19, 10, 0, tzinfo=timezone.utc).timestamp()
    out = fetch_tw_daily_batch(
        date(2026, 11, 19),
        {"2330", "9999", "8888"},
        "fugle-key",
        daily_dir,
        transport=transport,
        sleep=lambda _: None,
        clock=lambda: clk,
        known_delisted=known,
    )
    doc = json.loads(out.read_text())
    assert len(fugle_calls) == 1 and "/8888?" in fugle_calls[0]
    assert doc["bars"]["9999"] == {"status": "fugle_404", "source": "prior_delisted"}
    assert "9999" not in doc["fugle_fallback_symbols"]
