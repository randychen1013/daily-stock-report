"""TDD suite for full TW Emerging, US Yuanta sub-brokerage universe, and dual Mixed + Pure-Equity PR."""

import base64
from datetime import date, datetime, timezone
from fractions import Fraction
import hashlib
import json

import openpyxl
import pytest
from django.contrib.auth import get_user_model

from daily_stock_report.market_data.extras import (
    discover_tw_extra_targets,
    fetch_us_subbrokerage_metadata,
    is_prohibited_us_leveraged_etp,
    load_tw_extras,
    load_us_etf_extras,
)
from daily_stock_report.market_data.sector_taxonomy import build_tw_sector_taxonomy
from daily_stock_report.models import Bar, Filters, Instrument, Market, PriceSeries, Session, Snapshot
from daily_stock_report.sectors import SectorTaxonomy, rank_market_sectors
from daily_stock_report.verification import PURE_EQUITY_KINDS, build_verification_export
from daily_stock_report.verification_mvp import sample_rankings
from daily_stock_report.web_bundle import (
    WEB_BUNDLE_FILENAME,
    ExtraInstrument,
    export_web_bundle,
    extract_tw_raw_ohlcv,
    load_screener_overview,
)
from daily_stock_report.workbook_xlsx import export_verification_xlsx


def _write_private_json(path, obj) -> None:
    path.write_text(json.dumps(obj), encoding="utf-8")
    path.chmod(0o600)


def _cached_payload(url: str, body: dict) -> str:
    raw = json.dumps(body).encode("utf-8")
    return json.dumps(
        {
            "request_url": url,
            "retrieved_at": "2026-11-15T00:00:00+00:00",
            "sha256": hashlib.sha256(raw).hexdigest(),
            "raw_base64": base64.b64encode(raw).decode("ascii"),
        }
    )


def _sessions(count: int = 260) -> list[Session]:
    from datetime import timedelta

    out: list[Session] = []
    cur = date(2025, 6, 1)
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(Session(cur, datetime(cur.year, cur.month, cur.day, 13, 30, tzinfo=timezone.utc)))
        cur += timedelta(days=1)
    return out


def _make_bars(sessions: list[Session], base: float, slope: float, *, skip_dates: set[date] = frozenset()) -> tuple[Bar, ...]:
    bars: list[Bar] = []
    for idx, sess in enumerate(sessions):
        if sess.date in skip_dates:
            continue
        bars.append(Bar(sess.date, Fraction(str(round(base + slope * idx, 4))), sess.closed_at))
    return tuple(bars)


def test_is_prohibited_us_leveraged_etp_enforces_yuanta_limits_without_false_blocking_ultrashort_bonds():
    # Prohibited: >2x long and >1x inverse
    for sym, name, asset_type in [
        ("TQQQ", "ProShares  UltraPro QQQ", "ETF"),
        ("SOXL", "Direxion Daily Semiconductor Bull 3X ETF", "ETF"),
        ("SQQQ", "ProShares UltraPro Short QQQ", "ETF"),
        ("QID", "ProShares UltraShort QQQ", "ETF"),
        ("PST", "ProShares Trust UltraShort Lehman 7-10 Year Treasury", "ETF"),
        ("AIBD", "Direxion Daily AI and Big Data Bear 2X ETF", "ETF"),
        ("AAOZ", "Tradr 2X Short AAOI Daily ETF", "ETF"),
        ("NVDS", "Investment Managers Series Trust II Tradr 1.5X Short NVDA Daily ETF", "ETF"),
        ("BNKU", "MicroSectors U.S. Big Banks Index 3X Leveraged ETNs", "ETN"),
        ("HYGD", "MicroSectors -3x Short High Yield Corporate Bond (HYG) ETNs", "ETN"),
        ("CORD", "T-REX 2X Inverse CRWV Daily Target ETF", "ETF"),
        ("SDOW", "ProShares UltraPro Short Dow30", "ETF"),
        ("KOLD", "ProShares UltraShort Bloomberg Natural Gas", "ETV"),
    ]:
        blocked, reason = is_prohibited_us_leveraged_etp(sym, name, asset_type)
        assert blocked is True, f"Expected {sym} ({name}) to be blocked, got reason={reason}"

    # Allowed: <=2x long, <=1x inverse, plain ETFs/ETVs/PFD, ultrashort fixed income, and common stocks
    for sym, name, asset_type in [
        ("SPY", "State Street SPDR S&P 500 ETF Trust", "ETF"),
        ("QLD", "ProShares Ultra QQQ", "ETF"),
        ("SSO", "ProShares Ultra S&P500", "ETF"),
        ("UVXY", "ProShares Ultra VIX Short-Term Futures ETF", "ETF"),
        ("TSL", "GraniteShares 1.25x Long TSLA Daily ETF", "ETF"),
        ("SH", "ProShares Short S&P500", "ETF"),
        ("AAPD", "Direxion Shares ETF Trust Direxion Daily AAPL Bear 1X ETF", "ETF"),
        ("DLUX", "DoubleLine Ultrashort Income ETF", "ETF"),
        ("FUSD", "Federated Hermes Ultrashort Bond ETF", "ETF"),
        ("DUSB", "Dimensional Ultrashort Fixed Income ETF", "ETF"),
        ("AMUN", "abrdn Ultra Short Municipal Income Active ETF", "ETF"),
        ("RBIL", "F/m Ultrashort Treasury Inflation-Protected Security (TIPS) ETF", "ETF"),
        ("GLD", "SPDR Gold Trust", "ETV"),
        ("UCTT", "Ultra Clean Holdings, Inc.", "CS"),
    ]:
        blocked, reason = is_prohibited_us_leveraged_etp(sym, name, asset_type)
        assert blocked is False, f"Expected {sym} ({name}) to be allowed, got reason={reason}"

    # Override allow / deny takes precedence
    assert is_prohibited_us_leveraged_etp(
        "TQQQ", "ProShares UltraPro QQQ", "ETF", overrides={"allow": {"TQQQ"}, "deny": set()}
    )[0] is False
    assert is_prohibited_us_leveraged_etp(
        "QLD", "ProShares Ultra QQQ", "ETF", overrides={"allow": set(), "deny": {"QLD"}}
    ) == (True, "user_denied")


def test_discover_and_load_all_tw_emerging_from_tpex_esb_and_taxonomy(tmp_path):
    tw_src = tmp_path / "tw-src"
    tw_events = tmp_path / "tw-events"
    tw_extras = tmp_path / "tw-extras"
    tw_src.mkdir(mode=0o700)
    tw_events.mkdir(mode=0o700)
    tw_extras.mkdir(mode=0o700)

    # stock-info contains a delisted emerging ticker 4150 (must NOT be rediscovered when tpex_esb_companies exists)
    # plus listed 2330, ETF 0050, and ESB 7924.
    _write_private_json(tw_src / "twse-companies.json", [{"公司代號": "2330", "公司簡稱": "台積電", "產業別": "24"}])
    _write_private_json(tw_src / "tpex-companies.json", [])
    _write_private_json(tw_src / "tib-list.json", [])
    _write_private_json(
        tw_src / "stock-info.json",
        {
            "data": [
                {"date": "2026-11-13", "stock_id": "2330", "stock_name": "台積電", "type": "twse", "industry_category": "半導體業"},
                {"date": "2026-11-13", "stock_id": "0050", "stock_name": "元大台灣50", "type": "twse", "industry_category": "ETF"},
                {"date": "2026-11-13", "stock_id": "7924", "stock_name": "TLC-KY", "type": "emerging", "industry_category": "生技醫療業"},
                {"date": "2026-11-13", "stock_id": "4150", "stock_name": "舊興櫃下市", "type": "emerging", "industry_category": "生技醫療業"},
            ]
        },
    )
    _write_private_json(
        tw_events / "tpex_esb_companies.json",
        [
            {
                "SecuritiesCompanyCode": "7924",
                "CompanyAbbreviation": "台微體-KY",
                "DateOfListing": "20260626",
                "SecuritiesIndustryCode": "22",
            },
            {
                "SecuritiesCompanyCode": "7967",
                "CompanyAbbreviation": "新興櫃測試",
                "DateOfListing": "20240115",
                "SecuritiesIndustryCode": "24",
            },
        ],
    )

    by_sym = discover_tw_extra_targets(tw_src, events_dir=tw_events)
    assert "7924" in by_sym and by_sym["7924"]["kind"] == "emerging"
    assert "7967" in by_sym and by_sym["7967"]["kind"] == "emerging"
    assert "0050" in by_sym and by_sym["0050"]["kind"] == "etf"
    assert "4150" not in by_sym

    sessions = _sessions(80)[-10:]
    # Write cached Fugle chunk for 7967 & 0050
    for sym, close_base in (("7967", 50.0), ("0050", 180.0)):
        url = (
            f"https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/{sym}"
            f"?from={sessions[0].date.isoformat()}&to={sessions[-1].date.isoformat()}"
            "&timeframe=D&adjusted=false&sort=asc&fields=open%2Chigh%2Clow%2Cclose%2Cvolume%2Cchange"
        )
        rows = [{"date": s.date.isoformat(), "open": close_base, "high": close_base + 1, "low": close_base - 1, "close": close_base + idx, "volume": 1000} for idx, s in enumerate(sessions)]
        p = tw_extras / f"prices-{sym}-00.json"
        p.write_text(_cached_payload(url, {"symbol": sym, "data": rows}))
        p.chmod(0o600)

    tax = build_tw_sector_taxonomy(
        universe_symbols=["2330", "7967", "0050"],
        ic_pages_dir=tw_events / "missing_ic",
        twse_companies=json.loads((tw_src / "twse-companies.json").read_text()),
        tpex_companies=json.loads((tw_events / "tpex_esb_companies.json").read_text()),
    )
    assert tax.resolve_sectors("7967") == ("tw_exchange_22",) or tax.resolve_sectors("7967") == ("tw_exchange_24",)
    assert "tw_exchange_24" in tax.resolve_sectors("7967")

    extras = load_tw_extras(
        tw_src,
        tw_extras,
        [s.date for s in sessions],
        extract_tw_raw_ohlcv(tw_extras),
        existing_symbols={"2330"},
        events_dir=tw_events,
    )
    loaded = {item.symbol: item for item in extras}
    assert loaded["7967"].kind == "emerging"
    assert loaded["7967"].name == "新興櫃測試"
    assert loaded["7967"].exchange == "ESB"
    assert loaded["7967"].listed_on == date(2024, 1, 15)
    assert loaded["7967"].sector_ids == ("tw_exchange_24",)
    assert loaded["0050"].kind == "etf"


def test_us_subbrokerage_fetch_and_load_all_yuanta_exchanges_and_exclude_leveraged(tmp_path):
    us_dir = tmp_path / "us-dir"
    us_etf_dir = tmp_path / "us-etf"
    us_dir.mkdir(mode=0o700)
    us_etf_dir.mkdir(mode=0o700)
    sessions = _sessions(5)

    # Mock Massive transport for fetch_us_subbrokerage_metadata: type=ETF + exchange=ARCX + exchange=BATS
    seen_urls: list[str] = []

    def fake_transport(url: str, headers: dict):
        seen_urls.append(url)
        if "type=ETF" in url:
            return json.dumps(
                {
                    "status": "OK",
                    "results": [
                        {"ticker": "QQQ", "name": "Invesco QQQ Trust", "primary_exchange": "XNAS", "type": "ETF", "active": True},
                        {"ticker": "TQQQ", "name": "ProShares  UltraPro QQQ", "primary_exchange": "XNAS", "type": "ETF", "active": True},
                        {"ticker": "SQQQ", "name": "ProShares UltraPro Short QQQ", "primary_exchange": "XNAS", "type": "ETF", "active": True},
                        {"ticker": "DLUX", "name": "DoubleLine Ultrashort Income ETF", "primary_exchange": "ARCX", "type": "ETF", "active": True},
                    ],
                }
            ).encode("utf-8")
        if "exchange=ARCX" in url:
            return json.dumps(
                {
                    "status": "OK",
                    "results": [
                        {"ticker": "GLD", "name": "SPDR Gold Trust", "primary_exchange": "ARCX", "type": "ETV", "active": True},
                        {"ticker": "CLM", "name": "Cornerstone Strategic Fund", "primary_exchange": "ARCX", "type": "FUND", "active": True},
                    ],
                }
            ).encode("utf-8")
        if "exchange=BATS" in url:
            return json.dumps(
                {
                    "status": "OK",
                    "results": [
                        {"ticker": "BNKU", "name": "MicroSectors Big Banks 3X Leveraged ETNs", "primary_exchange": "BATS", "type": "ETN", "active": True},
                        {"ticker": "FNGS", "name": "MicroSectors FANG+ ETNs", "primary_exchange": "BATS", "type": "ETN", "active": True},
                    ],
                }
            ).encode("utf-8")
        raise AssertionError(f"Unexpected URL {url}")

    fetch_us_subbrokerage_metadata(
        us_etf_dir,
        "test-key",
        transport=fake_transport,
        exchanges=("ARCX", "BATS"),
    )
    assert any("exchange=ARCX" in u for u in seen_urls)
    assert any("exchange=BATS" in u for u in seen_urls)

    # Write us_dir XNAS/XNYS tickers containing PFD, SP, FUND, WARRANT, UNIT, RIGHT
    xnas_url = "https://api.massive.com/v3/reference/tickers?exchange=XNAS&market=stocks&locale=us&active=true&limit=1000&sort=ticker&order=asc"
    xnas_file = us_dir / "tickers-XNAS-0001.json"
    xnas_file.write_text(
        _cached_payload(
            xnas_url,
            {
                "status": "OK",
                "results": [
                    {"ticker": "AAPL", "name": "Apple Inc.", "primary_exchange": "XNAS", "type": "CS", "active": True},
                    {"ticker": "PCGpA", "name": "Pacific Gas Preferred", "primary_exchange": "XNYS", "type": "PFD", "active": True},
                    {"ticker": "AFGB", "name": "American Financial Senior Notes", "primary_exchange": "XNYS", "type": "SP", "active": True},
                    {"ticker": "WARR", "name": "Test Warrant", "primary_exchange": "XNAS", "type": "WARRANT", "active": True},
                    {"ticker": "UNITX", "name": "Test Unit", "primary_exchange": "XNAS", "type": "UNIT", "active": True},
                    {"ticker": "RGHTX", "name": "Test Right", "primary_exchange": "XNAS", "type": "RIGHT", "active": True},
                    {"ticker": "OTC1", "name": "OTC Pink", "primary_exchange": "OTCM", "type": "ETF", "active": True},
                ],
            },
        )
    )
    xnas_file.chmod(0o600)

    raw_us = {
        sym: {s.date.isoformat(): (10.0, 11.0, 9.0, 10.0 + idx, 1000.0) for idx, s in enumerate(sessions)}
        for sym in ("QQQ", "TQQQ", "SQQQ", "DLUX", "GLD", "CLM", "BNKU", "FNGS", "PCGpA", "AFGB", "WARR", "UNITX", "RGHTX", "OTC1")
    }

    extras = load_us_etf_extras(
        us_dir,
        [s.date for s in sessions],
        raw_us,
        existing_symbols={"AAPL"},
        extra_metadata_dirs=[us_etf_dir],
    )
    by_sym = {item.symbol: item for item in extras}

    # Included sub-brokerage assets
    assert set(by_sym) == {"QQQ", "DLUX", "GLD", "CLM", "FNGS", "PCGpA", "AFGB"}
    assert by_sym["GLD"].kind == "etv" and by_sym["GLD"].sector_ids == ("us_etp_commodity",)
    assert by_sym["CLM"].kind == "fund" and by_sym["CLM"].sector_ids == ("us_cef_fund",)
    assert by_sym["FNGS"].kind == "etn" and by_sym["FNGS"].sector_ids == ("us_etn",)
    assert by_sym["PCGpA"].kind == "pfd" and by_sym["PCGpA"].sector_ids == ("us_preferred_stock",)
    assert by_sym["AFGB"].kind == "sp" and by_sym["AFGB"].sector_ids == ("us_structured_note",)

    # Excluded instruments
    for excluded in ("AAPL", "TQQQ", "SQQQ", "BNKU", "WARR", "UNITX", "RGHTX", "OTC1"):
        assert excluded not in by_sym


@pytest.mark.django_db
def test_mixed_primary_pr_and_equity_reference_pr_align_across_export_xlsx_bundle_and_web(client, tmp_path, settings):
    sessions = _sessions(265)
    benchmark_bars = _make_bars(sessions, 1000.0, 0.5)

    # Equities: S1 climbs slower (+0.2/day -> 63d ret lower), S2 climbs medium (+0.8/day)
    # Mixed extras: 0050 ETF climbs fastest (+2.0/day -> highest PR in mixed!), 7924 Emerging climbs +1.2/day
    # 7999 Emerging misses one recent bar -> PR stays None without breaking market sample_pr!
    tw_m = Market(
        market="TW",
        as_of=sessions[-1].date,
        calendar_id="tw-cal",
        calendar_version="1",
        universe_id="tw-u",
        universe_version="1",
        sessions=tuple(sessions),
        universe=(
            Instrument("IX0001", "index", None, history_start=sessions[0].date),
            Instrument("2330", "common_stock", sessions[0].date, history_start=sessions[0].date),
            Instrument("2303", "common_stock", sessions[0].date, history_start=sessions[0].date),
            Instrument("0050", "etf", sessions[0].date, history_start=sessions[0].date),
            Instrument("7924", "emerging", sessions[-80].date, history_start=sessions[-80].date),
            Instrument("7999", "emerging", sessions[-80].date, history_start=sessions[-80].date),
        ),
        series=(
            PriceSeries("IX0001", "split-adjusted-price-v1", benchmark_bars),
            PriceSeries("2330", "split-adjusted-price-v1", _make_bars(sessions, 100.0, 0.8)),
            PriceSeries("2303", "split-adjusted-price-v1", _make_bars(sessions, 100.0, 0.2)),
            PriceSeries("0050", "split-adjusted-price-v1", _make_bars(sessions, 100.0, 2.5)),
            PriceSeries("7924", "split-adjusted-price-v1", _make_bars(sessions[-80:], 100.0, 1.5)),
            PriceSeries("7999", "split-adjusted-price-v1", _make_bars(sessions[-80:], 100.0, 1.5, skip_dates={sessions[-5].date})),
        ),
        benchmark="IX0001",
        filters=Filters(None, ">=", False, None),
        cutoff=sessions[-1].closed_at,
        price_basis="split-adjusted-price-v1",
        rule_version="ibd-custom-rs-v1",
    )

    us_m = Market(
        market="US",
        as_of=sessions[-1].date,
        calendar_id="us-cal",
        calendar_version="1",
        universe_id="us-u",
        universe_version="1",
        sessions=tuple(sessions),
        universe=(
            Instrument("QQQ", "etf", sessions[0].date, history_start=sessions[0].date),
            Instrument("NVDA", "common_stock", sessions[0].date, history_start=sessions[0].date),
            Instrument("AAPL", "common_stock", sessions[0].date, history_start=sessions[0].date),
            Instrument("GLD", "etv", sessions[0].date, history_start=sessions[0].date),
        ),
        series=(
            PriceSeries("QQQ", "split-adjusted-price-v1", _make_bars(sessions, 400.0, 0.4)),
            PriceSeries("NVDA", "split-adjusted-price-v1", _make_bars(sessions, 100.0, 1.0)),
            PriceSeries("AAPL", "split-adjusted-price-v1", _make_bars(sessions, 100.0, 0.2)),
            PriceSeries("GLD", "split-adjusted-price-v1", _make_bars(sessions, 200.0, 3.0)),
        ),
        benchmark="QQQ",
        filters=Filters(None, ">=", False, None),
        cutoff=sessions[-1].closed_at,
        price_basis="split-adjusted-price-v1",
        rule_version="ibd-custom-rs-v1",
    )

    snapshot = Snapshot("4", "mixed-pr-test", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (tw_m, us_m))
    export = build_verification_export(snapshot, excluded_kinds=("index",))

    # All non-index instruments are scored for mixed sample PR; equity subset gives pure-equity PR!
    mixed_prs = sample_rankings(export)
    equity_prs = sample_rankings(export, kinds=PURE_EQUITY_KINDS)

    # Verify mixed PR includes ETF (0050, QQQ, GLD) and complete emerging (7924), while halted 7999 stays None!
    assert "0050" in mixed_prs["TW"] and "7924" in mixed_prs["TW"]
    assert "7999" not in mixed_prs["TW"]
    assert mixed_prs["TW"]["0050"] > mixed_prs["TW"]["2330"] > mixed_prs["TW"]["2303"]

    # Pure-equity PR ONLY ranks pure equities (2330, 2303 in TW; NVDA, AAPL in US)
    assert set(equity_prs["TW"]) == {"2330", "2303"}
    assert equity_prs["TW"]["2330"] == 99 and equity_prs["TW"]["2303"] == 1
    assert set(equity_prs["US"]) == {"NVDA", "AAPL"}
    assert equity_prs["US"]["NVDA"] == 99 and equity_prs["US"]["AAPL"] == 1
    assert "GLD" in mixed_prs["US"] and "QQQ" in mixed_prs["US"]

    tw_tax = SectorTaxonomy("TW", "tw-v2", "test", {"2330": ("tw_foundry",), "2303": ("tw_foundry",), "7924": ("tw_biopharma",), "7999": ("tw_biopharma",), "0050": ("tw_etf_listed",)}, {"tw_foundry": "晶圓製造與代工", "tw_biopharma": "生技與新藥研發", "tw_etf_listed": "上市 ETF"})
    us_tax = SectorTaxonomy("US", "us-v3", "test", {"NVDA": ("us_ai_compute",), "AAPL": ("us_ai_compute",), "GLD": ("us_etp_commodity",), "QQQ": ("us_etf_nasdaq",)}, {"us_ai_compute": "AI運算", "us_etp_commodity": "商品／其他 ETP", "us_etf_nasdaq": "Nasdaq ETF"})
    by_mkt = {m.market: m for m in export.markets}
    summaries = (
        rank_market_sectors(by_mkt["TW"], tw_tax, sample_prs=mixed_prs["TW"], min_members=1),
        rank_market_sectors(by_mkt["US"], us_tax, sample_prs=mixed_prs["US"], min_members=1),
    )

    # Check .xlsx export preserves BOTH Mixed Primary PR and Pure-Equity Reference PR
    xlsx_path = tmp_path / "mixed.xlsx"
    export_verification_xlsx(
        export,
        xlsx_path,
        metadata={"TW": {"0050": {"name": "元大台灣50", "venue": "TSE"}, "7924": {"name": "台微體-KY", "venue": "ESB"}}, "US": {"GLD": {"name": "SPDR Gold", "venue": "ARCX"}}},
        taxonomies={"TW": tw_tax, "US": us_tax},
        sector_summaries=summaries,
        sample_prs=mixed_prs,
        equity_sample_prs=equity_prs,
    )
    wb = openpyxl.load_workbook(xlsx_path, data_only=False)
    tw_ws = wb["台股"]
    headers = [c.value for c in tw_ws[1]]
    assert "類型" in headers and "純個股 PR（對照）" in headers
    col_type = headers.index("類型") + 1
    col_sample_pr = headers.index("樣本PR（僅供參考）") + 1
    col_eq_pr = headers.index("純個股 PR（對照）") + 1
    xlsx_tw = {tw_ws.cell(r, 1).value: tw_ws[r] for r in range(2, tw_ws.max_row + 1)}
    assert xlsx_tw["0050"][col_sample_pr - 1].value == mixed_prs["TW"]["0050"]
    assert xlsx_tw["0050"][col_type - 1].value == "ETF"
    assert xlsx_tw["0050"][col_eq_pr - 1].value in ("—", "非純個股", "資料不足")
    assert xlsx_tw["2330"][col_sample_pr - 1].value == mixed_prs["TW"]["2330"]
    assert xlsx_tw["2330"][col_eq_pr - 1].value == 99

    # Check SQLite bundle + Django /screener/data/ + /sectors/ match identically
    out_dir = tmp_path / "bundle" / "20261114"
    bundle_path = export_web_bundle(
        out_dir / WEB_BUNDLE_FILENAME,
        snapshot=snapshot,
        export=export,
        metadata={"TW": {"0050": {"name": "元大台灣50", "venue": "TSE"}, "7924": {"name": "台微體-KY", "venue": "ESB"}}, "US": {"GLD": {"name": "SPDR Gold", "venue": "ARCX"}}},
        taxonomies={"TW": tw_tax, "US": us_tax},
        summaries=summaries,
        sample_prs=mixed_prs,
        equity_sample_prs=equity_prs,
        is_full_market_complete=False,
    )
    tw_ov = load_screener_overview(bundle_path, "TW")
    by_tw = {r["symbol"]: r for r in tw_ov["stocks"]}
    assert by_tw["0050"]["eff_pr"] == mixed_prs["TW"]["0050"]
    assert by_tw["0050"]["equity_eff_pr"] is None
    assert by_tw["7924"]["eff_pr"] == mixed_prs["TW"]["7924"]
    assert by_tw["7924"]["equity_eff_pr"] is None
    assert by_tw["7999"]["eff_pr"] is None
    assert by_tw["2330"]["eff_pr"] == mixed_prs["TW"]["2330"]
    assert by_tw["2330"]["equity_eff_pr"] == 99

    user = get_user_model().objects.create_user("mixed-pr-viewer")
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path / "bundle")

    api_us = client.get("/screener/data/?market=US").json()
    by_us = {r["symbol"]: r for r in api_us["stocks"]}
    assert by_us["GLD"]["eff_pr"] == mixed_prs["US"]["GLD"]
    assert by_us["GLD"]["equity_eff_pr"] is None
    assert by_us["NVDA"]["eff_pr"] == mixed_prs["US"]["NVDA"]
    assert by_us["NVDA"]["equity_eff_pr"] == 99

    # Sector hierarchy counts ETF / ETP active PR into sector rankings
    etf_sec = next(s for s in api_us["sectors"] if s["sector_id"] == "us_etp_commodity")
    assert etf_sec["active_count"] == 1
    assert etf_sec["avg_pr"] == float(mixed_prs["US"]["GLD"])
