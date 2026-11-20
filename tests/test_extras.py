"""Tests for private US ETF and TW ETF/emerging/TAIEX extras acquisition and loading."""

from datetime import date, timedelta
from fractions import Fraction
import json
import stat
from urllib.parse import parse_qs, urlsplit

import pytest

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.market_data.extras import (
    copy_matching_tw_extras,
    discover_tw_extra_targets,
    fetch_tw_extras,
    fetch_us_etf_metadata,
    load_tw_extras,
    load_us_etf_extras,
)
from daily_stock_report.web_bundle import extract_tw_raw_ohlcv, extract_us_raw_ohlcv


def test_fetch_and_load_us_etf_metadata(tmp_path):
    etf_dir = tmp_path / "us-etf-metadata"
    calls: list[str] = []

    def transport(url, headers):
        calls.append(url)
        if "cursor=" not in url:
            return json.dumps(
                {
                    "results": [
                        {"ticker": "QQQ", "name": "Invesco QQQ Trust", "primary_exchange": "XNAS", "type": "ETF", "active": True},
                        {"ticker": "AVGO", "name": "Broadcom", "primary_exchange": "XNAS", "type": "CS", "active": True},
                    ],
                    "next_url": "https://api.massive.com/v3/reference/tickers?cursor=page2",
                }
            ).encode("utf-8")
        return json.dumps(
            {
                "results": [
                    {"ticker": "SPY", "name": "SPDR S&P 500 ETF Trust", "primary_exchange": "ARCX", "type": "ETF", "active": True},
                    {"ticker": "NEWX", "name": "New Thematic ETF", "primary_exchange": "BATS", "type": "ETF", "active": True},
                    {"ticker": "DEAD", "name": "Inactive ETF", "primary_exchange": "XNYS", "type": "ETF", "active": False},
                ],
            }
        ).encode("utf-8")

    pages = fetch_us_etf_metadata(etf_dir, "test-key", as_of="2026-11-13", transport=transport, sleep=lambda _: None)
    assert len(pages) == 2
    assert stat.S_IMODE(etf_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(pages[0].stat().st_mode) == 0o600
    # Resuming once completed makes zero additional requests.
    pages_cached = fetch_us_etf_metadata(etf_dir, "test-key", as_of="2026-11-13", transport=lambda *_: pytest.fail("should use cache"), sleep=lambda _: None)
    assert pages_cached == pages

    us_dir = tmp_path / "us-daily"
    us_dir.mkdir(mode=0o700)
    sessions = [date(2026, 11, 11), date(2026, 11, 12), date(2026, 11, 13)]
    for day, rows in (
        (
            "2026-11-11",
            [
                {"T": "QQQ", "o": 500.0, "h": 505.0, "l": 499.0, "c": 504.0, "v": 1000000},
                {"T": "SPY", "o": 600.0, "h": 605.0, "l": 599.0, "c": 604.0, "v": 2000000},
            ],
        ),
        (
            "2026-11-12",
            [
                {"T": "QQQ", "o": 504.0, "h": 508.0, "l": 502.0, "c": 507.0, "v": 1100000},
                {"T": "SPY", "o": 604.0, "h": 606.0, "l": 601.0, "c": 605.0, "v": 2100000},
                {"T": "NEWX", "o": 25.0, "h": 26.0, "l": 24.5, "c": 25.5, "v": 50000},
            ],
        ),
        (
            "2026-11-13",
            [
                {"T": "QQQ", "o": 507.0, "h": 510.0, "l": 505.0, "c": 509.0, "v": 1200000},
                {"T": "SPY", "o": 605.0, "h": 608.0, "l": 603.0, "c": 607.0, "v": 2200000},
                {"T": "NEWX", "o": 25.5, "h": 26.5, "l": 25.0, "c": 26.0, "v": 60000},
            ],
        ),
    ):
        save_private_json(us_dir / f"day-{day}.json", {"results": rows})

    raw_us = extract_us_raw_ohlcv(us_dir)
    extras = load_us_etf_extras(
        us_dir,
        sessions,
        raw_us,
        existing_symbols={"AVGO"},
        extra_metadata_dirs=[etf_dir],
    )
    by_sym = {item.symbol: item for item in extras}
    assert set(by_sym) == {"QQQ", "SPY", "NEWX"}
    assert by_sym["QQQ"].sector_ids == ("us_etf_us_equity",)
    assert by_sym["QQQ"].listed_on is None
    assert by_sym["SPY"].sector_ids == ("us_etf_us_equity",)
    assert by_sym["SPY"].exchange == "ARCX"
    assert by_sym["NEWX"].sector_ids == ("us_etf_bats",)
    # Spec invariant: never infer listed_on from first_bar when official list_date metadata is absent.
    assert by_sym["NEWX"].listed_on is None
    assert by_sym["NEWX"].closes[date(2026, 11, 13)] == Fraction("26.0")

    # When cached official ticker detail provides list_date, listed_on IS populated accurately.
    import base64 as _b64
    import hashlib as _hashlib
    detail_raw = json.dumps({"status": "OK", "results": {"ticker": "NEWX", "list_date": "2026-11-12"}}).encode("utf-8")
    digest = _hashlib.sha256(b"NEWX").hexdigest()
    save_private_json(
        etf_dir / f"details-{digest}.json",
        {"raw_base64": _b64.b64encode(detail_raw).decode("ascii")},
    )
    extras_with_detail = load_us_etf_extras(
        us_dir,
        sessions,
        raw_us,
        existing_symbols={"AVGO"},
        extra_metadata_dirs=[etf_dir],
    )
    by_sym_detail = {item.symbol: item for item in extras_with_detail}
    assert by_sym_detail["NEWX"].listed_on == date(2026, 11, 12)


def test_fetch_and_load_tw_extras_including_7924_etf_and_taiex_ohlcv(tmp_path):
    tw_src = tmp_path / "tw-verification-source-20261113-v1"
    tw_src.mkdir(mode=0o700)
    cal = [date(2025, 7, 1) + timedelta(days=i) for i in range(4) if (date(2025, 7, 1) + timedelta(days=i)).weekday() < 5]
    # Include dates across two 364-day spans ending 2026-11-13
    sessions = [date(2025, 7, 1), date(2026, 6, 26), date(2026, 11, 12), date(2026, 11, 13)]
    save_private_json(tw_src / "plan.json", {"as_of": "2026-11-13", "calendar": [d.isoformat() for d in sessions]})
    save_private_json(
        tw_src / "stock-info.json",
        {
            "data": [
                {"stock_id": "0050", "stock_name": "元大台灣50", "type": "twse", "industry_category": "ETF", "date": "2026-11-13"},
                {"stock_id": "00679B", "stock_name": "元大美債20年", "type": "tpex", "industry_category": "上櫃ETF", "date": "2026-11-13"},
                {"stock_id": "7924", "stock_name": "TLC-KY", "type": "emerging", "industry_category": "生技醫療業", "date": "2026-11-13"},
                {"stock_id": "2330", "stock_name": "台積電", "type": "twse", "industry_category": "半導體業", "date": "2026-11-13"},
            ]
        },
    )
    events_dir = tmp_path / "events"
    events_dir.mkdir(mode=0o700)
    (events_dir / "tpex_esb_companies.json").write_text(
        json.dumps([{"SecuritiesCompanyCode": "7924", "SecuritiesIndustryCode": "22", "DateOfListing": "20260626", "CompanyAbbreviation": "TLC-KY"}]),
        encoding="utf-8",
    )

    targets = discover_tw_extra_targets(tw_src, events_dir=events_dir)
    assert list(targets) == ["7924", "0050", "00679B"]
    assert targets["7924"]["listed_on"] == date(2026, 6, 26)

    from urllib.error import HTTPError
    from io import BytesIO

    calls: list[str] = []

    def transport(url, headers):
        calls.append(url)
        sym = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
        qs = parse_qs(urlsplit(url).query)
        start, end = qs["from"][0], qs["to"][0]
        if sym == "00679B" and start == "2025-07-01":
            raise HTTPError(url, 404, "Not Found", {}, BytesIO(b"{}"))
        bars = [
            {"date": d.isoformat(), "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0, "volume": 500000}
            for d in sessions
            if start <= d.isoformat() <= end and not (sym == "7924" and d < date(2026, 6, 26))
        ]
        return json.dumps({"symbol": sym, "data": bars}).encode("utf-8")

    tw_extras = tmp_path / "tw-extras-20261113-v1"
    manifest = fetch_tw_extras(tw_extras, tw_src, "fugle-key", events_dir=events_dir, transport=transport, sleep=lambda _: None)
    assert manifest["status"] == "complete"
    assert manifest["absent_requests"] == 1
    assert (tw_extras / "taiex-first.json").is_file()
    assert (tw_extras / "prices-00679B-00.absence.json").is_file()

    # Re-running against populated cache performs 0 requests.
    prev_calls = len(calls)
    manifest2 = fetch_tw_extras(tw_extras, tw_src, "fugle-key", events_dir=events_dir, transport=lambda *_: pytest.fail("must use cache"), sleep=lambda _: None)
    assert len(calls) == prev_calls and manifest2["completed_requests"] == manifest["completed_requests"]

    # Matching chunk URL copies cleanly to next snapshot day.
    next_extras = tmp_path / "tw-extras-next"
    next_src = tmp_path / "tw-source-next"
    next_src.mkdir(mode=0o700)
    save_private_json(next_src / "plan.json", {"as_of": "2026-11-16", "calendar": [d.isoformat() for d in [*sessions, date(2026, 11, 16)]]})
    save_private_json(next_src / "stock-info.json", json.loads((tw_src / "stock-info.json").read_text()))
    copied = copy_matching_tw_extras(tw_extras, next_extras, next_src, events_dir=events_dir)
    assert copied == 3  # chunk-0 for 7924, 0050, 00679B.absence

    raw_tw = extract_tw_raw_ohlcv(tw_extras)
    assert raw_tw["IX0001"]["2026-11-13"] == (100.0, 102.0, 99.0, 101.0, 500000.0)
    loaded = load_tw_extras(tw_src, tw_extras, sessions, raw_tw, existing_symbols={"2330"}, events_dir=events_dir)
    by_sym = {item.symbol: item for item in loaded}
    assert set(by_sym) == {"7924", "0050", "00679B"}
    assert by_sym["0050"].kind == "etf" and by_sym["0050"].sector_ids == ("tw_etf_broad",)
    assert by_sym["00679B"].kind == "etf" and by_sym["00679B"].sector_ids == ("tw_etf_bond",)
    assert by_sym["7924"].kind == "emerging"
    assert by_sym["7924"].exchange == "ESB"
    assert by_sym["7924"].listed_on == date(2026, 6, 26)
    assert by_sym["7924"].sector_ids == ("tw_exchange_22",)


def test_discover_tw_extra_targets_ignores_literal_none_dates_when_plan_advances(tmp_path):
    tw_src = tmp_path / "tw-source"
    tw_src.mkdir(mode=0o700)
    save_private_json(tw_src / "plan.json", {"as_of": "2026-11-16", "calendar": ["2026-11-13", "2026-11-16"]})
    save_private_json(
        tw_src / "stock-info.json",
        {
            "data": [
                {"stock_id": "0050", "stock_name": "元大台灣50", "industry_category": "ETF", "type": "twse", "date": "2026-11-13"},
                {"stock_id": "9998", "stock_name": "NullDate", "industry_category": "金融", "type": "twse", "date": None},
                {"stock_id": "9999", "stock_name": "StrNoneDate", "industry_category": "金融", "type": "twse", "date": "None"},
            ]
        },
    )
    targets = discover_tw_extra_targets(tw_src)
    assert "0050" in targets and targets["0050"]["kind"] == "etf"


def test_classify_us_and_tw_etf_sectors_by_theme():
    from daily_stock_report.market_data.extras import classify_tw_etf_sector, classify_us_etf_sector

    assert classify_us_etf_sector("AMDL", "GraniteShares 2x Long AMD Daily ETF", "XNAS")[0] == "us_etf_leveraged_inv"
    assert classify_us_etf_sector("JEPI", "JPMorgan Equity Premium Income ETF", "ARCX")[0] == "us_etf_income_options"
    assert classify_us_etf_sector("HYG", "iShares iBoxx $ High Yield Corporate Bond ETF", "ARCX")[0] == "us_etf_fixed_income"
    assert classify_us_etf_sector("GLD", "SPDR Gold Shares", "ARCX")[0] == "us_etf_commodity_fx"
    assert classify_us_etf_sector("CIBR", "First Trust NASDAQ Cybersecurity ETF", "XNAS")[0] == "us_etf_tech_thematic"
    assert classify_us_etf_sector("EFA", "iShares MSCI EAFE ETF", "ARCX")[0] == "us_etf_intl_equity"
    assert classify_us_etf_sector("VOO", "Vanguard S&P 500 ETF", "ARCX")[0] == "us_etf_us_equity"

    assert classify_tw_etf_sector("00631L", "元大台灣50正2")[0] == "tw_etf_leveraged_inv"
    assert classify_tw_etf_sector("00679B", "元大美債20年")[0] == "tw_etf_bond"
    assert classify_tw_etf_sector("0056", "元大高股息")[0] == "tw_etf_dividend"
    assert classify_tw_etf_sector("00830", "國泰費城半導體")[0] == "tw_etf_intl_thematic"
    assert classify_tw_etf_sector("0052", "富邦科技")[0] == "tw_etf_tech_sector"
    assert classify_tw_etf_sector("0050", "元大台灣50")[0] == "tw_etf_broad"
