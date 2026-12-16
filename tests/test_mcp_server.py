"""TDD tests for the zero-dependency, 100% read-only MCP server core and stdio CLI."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from daily_stock_report.models import Bar, Filters, Instrument, Market, PriceSeries, Session, Snapshot
from daily_stock_report.sectors import SectorTaxonomy, rank_market_sectors
from daily_stock_report.verification import build_verification_export, sample_rankings
from daily_stock_report.web_bundle import WEB_BUNDLE_FILENAME, _connect_readonly, export_web_bundle


def _make_sessions(start: date, count: int) -> tuple[Session, ...]:
    cur = start
    out: list[Session] = []
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(Session(cur, datetime(cur.year, cur.month, cur.day, 13, 30, tzinfo=timezone.utc)))
        cur += timedelta(days=1)
    return tuple(out)


@pytest.fixture()
def mcp_bundle_dir(tmp_path: Path) -> Path:
    """Build a deterministic TW + US bundle including a short-history (<200 bars) listing."""
    sessions = _make_sessions(date(2025, 6, 2), 280)
    tw_universe = [Instrument("IX0001", "index", None, history_start=sessions[0].date)]
    tw_series = [
        PriceSeries(
            "IX0001",
            "split-adjusted-price-v1",
            tuple(
                Bar(s.date, Fraction(20000 + (i * 10 if i < 240 else (2400 - (i - 240) * 15))), s.closed_at)
                for i, s in enumerate(sessions)
            ),
        )
    ]
    tw_specs = [
        ("2330", "台積電", "TWSE", 0, Fraction(800), Fraction(3, 1)),
        ("3491", "昇達科", "TPEx", 0, Fraction(200), Fraction(5, 2)),
        ("2313", "華通", "TWSE", 0, Fraction(60), Fraction(6, 5)),
        ("6285", "啟碁", "TWSE", 0, Fraction(120), Fraction(4, 5)),
        ("2454", "聯發科", "TWSE", 0, Fraction(1100), Fraction(2, 1)),
        ("3017", "奇鋐", "TWSE", 0, Fraction(500), Fraction(9, 4)),
        # Newly listed stock with 100 trading sessions (>=63 for partial-rs-v1, <150/200 so SMA150/200 & aligned are None!)
        ("6999", "百日新掛牌股", "TPEx", 180, Fraction(150), Fraction(3, 2)),
        # Ultra-new stock with 45 trading sessions (<50 & <63 so SMA50, PR, sample_pr, eff_pr are ALL None!)
        ("6998", "剛掛牌未滿季股", "TPEx", 235, Fraction(150), Fraction(3, 2)),
    ]
    tw_meta = {}
    tw_raw_ohlcv: dict[str, dict[str, tuple[float, float, float, float, float | None]]] = {}
    for sym, name, venue, start_idx, base_price, slope in tw_specs:
        listed = sessions[start_idx].date if start_idx > 0 else None
        tw_universe.append(Instrument(sym, "stock", listed, history_start=sessions[start_idx].date))
        bars = tuple(
            Bar(s.date, base_price + slope * (i - start_idx), s.closed_at)
            for i, s in enumerate(sessions)
            if i >= start_idx
        )
        tw_series.append(PriceSeries(sym, "split-adjusted-price-v1", bars))
        tw_meta[sym] = {"name": name, "venue": venue, **({"market_cap": 25_000_000_000_000} if sym == "2330" else {})}
        if sym != "6285":  # Leave 6285 close-only (no source volume) to test volume=None preservation!
            tw_raw_ohlcv[sym] = {
                b.date.isoformat(): (
                    float(b.close) * 0.99,
                    float(b.close) * 1.01,
                    float(b.close) * 0.98,
                    float(b.close),
                    1500000.0 + idx * 1000.0,
                )
                for idx, b in enumerate(bars)
            }

    us_universe = [
        Instrument("QQQ", "index", None, history_start=sessions[0].date),
        Instrument("NVDA", "common_stock", None, history_start=sessions[0].date),
        Instrument("ASTS", "common_stock", None, history_start=sessions[0].date),
    ]
    us_series = [
        PriceSeries(
            "QQQ",
            "split-adjusted-price-v1",
            tuple(Bar(s.date, Fraction(450 + i // 2), s.closed_at) for i, s in enumerate(sessions)),
        ),
        PriceSeries(
            "NVDA",
            "split-adjusted-price-v1",
            tuple(Bar(s.date, Fraction(100) + Fraction(3, 2) * i, s.closed_at) for i, s in enumerate(sessions)),
        ),
        PriceSeries(
            "ASTS",
            "split-adjusted-price-v1",
            tuple(Bar(s.date, Fraction(20) + Fraction(1, 2) * i, s.closed_at) for i, s in enumerate(sessions)),
        ),
    ]

    tw_m = Market(
        "TW",
        sessions[-1].date,
        "tw-cal",
        "1",
        "tw-u",
        "1",
        sessions,
        tuple(tw_universe),
        tuple(tw_series),
        "IX0001",
        Filters(None, ">=", False, None),
        sessions[-1].closed_at,
        "split-adjusted-price-v1",
        "ibd-custom-rs-v1",
    )
    us_m = Market(
        "US",
        sessions[-1].date,
        "us-cal",
        "1",
        "us-u",
        "1",
        sessions,
        tuple(us_universe),
        tuple(us_series),
        "QQQ",
        Filters(None, ">=", False, None),
        sessions[-1].closed_at,
        "split-adjusted-price-v1",
        "ibd-custom-rs-v1",
    )
    snap = Snapshot(
        "4",
        "daily-tw-2026-test-bundle",
        False,
        "split-adjusted-price-v1",
        "ibd-custom-rs-v1",
        sessions[-1].closed_at,
        (tw_m, us_m),
    )
    export = build_verification_export(snap)
    s_prs = sample_rankings(export)
    tw_tax = SectorTaxonomy(
        market="TW",
        version="v3",
        source="test",
        symbol_sectors={
            "2330": ("tw_foundry",),
            "3491": ("tw_aerospace_def", "tw_optical_comm"),
            "2313": ("tw_pcb_ccl",),
            "6285": ("tw_optical_comm",),
            "2454": ("tw_ic_design",),
            "3017": ("tw_thermal",),
            "6999": ("tw_ic_design",),
            "6998": ("tw_ic_design",),
        },
        sector_names={
            "tw_foundry": "晶圓製造與代工",
            "tw_aerospace_def": "航太軍工與無人機衛星",
            "tw_optical_comm": "光通訊與網通設備",
            "tw_pcb_ccl": "PCB／CCL／銅箔基板",
            "tw_ic_design": "IC設計",
            "tw_thermal": "散熱與熱管理",
        },
    )
    us_tax = SectorTaxonomy(
        market="US",
        version="v4",
        source="test",
        symbol_sectors={"NVDA": ("us_ai_compute",), "ASTS": ("us_telecom",)},
        sector_names={"us_ai_compute": "AI 與高速運算半導體", "us_telecom": "電信與通訊服務"},
    )
    summaries = (
        rank_market_sectors(export.markets[0], tw_tax, sample_prs=s_prs["TW"], min_members=1),
        rank_market_sectors(export.markets[1], us_tax, sample_prs=s_prs["US"], min_members=1),
    )
    out_dir = tmp_path / "outputs"
    out_dir.mkdir()
    export_web_bundle(
        out_dir / WEB_BUNDLE_FILENAME,
        snapshot=snap,
        export=export,
        metadata={"TW": tw_meta, "US": {"NVDA": {"name": "NVIDIA Corp", "venue": "XNAS"}, "ASTS": {"name": "AST SpaceMobile", "venue": "XNAS"}}},
        taxonomies={"TW": tw_tax, "US": us_tax},
        summaries=summaries,
        sample_prs=s_prs,
        raw_ohlcv_by_market={"TW": tw_raw_ohlcv, "US": {}},
        is_full_market_complete=True,
    )
    return out_dir


def test_mcp_protocol_lifecycle_and_strictly_readonly_tool_list(mcp_bundle_dir: Path):
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir, base_url="https://stocks.example.test")

    init_resp = server.handle_message(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "clientInfo": {"name": "hermes", "version": "1.0"}}}
    )
    assert init_resp is not None
    assert init_resp["id"] == 1
    assert "tools" in init_resp["result"]["capabilities"]

    # JSON-RPC notifications return None (for HTTP 202 / silent stdio)
    notif_resp = server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert notif_resp is None

    tools_resp = server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tools = tools_resp["result"]["tools"]
    names = [t["name"] for t in tools]
    assert names == [
        "get_pipeline_status",
        "describe_screener_schema",
        "get_top_sectors",
        "resolve_stocks",
        "get_stock_detail",
        "screen_stocks",
        "compare_relative_strength",
        "get_stock_candles",
    ]
    # Every tool annotation explicitly declares readOnlyHint=True and destructiveHint=False
    for tool in tools:
        assert tool["annotations"]["readOnlyHint"] is True
        assert tool["annotations"]["destructiveHint"] is False

    # Underlying SQLite connection physically rejects writes (?mode=ro)
    conn = _connect_readonly(mcp_bundle_dir / WEB_BUNDLE_FILENAME)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM stocks")
    finally:
        conn.close()


def test_pipeline_status_and_regression_rca_never_leaks_paths(mcp_bundle_dir: Path):
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer

    status_file = mcp_bundle_dir / "daily-update-status.json"
    status_file.write_text(
        json.dumps(
            {
                "schema": "daily-update-status-v1",
                "status": "attention_required",
                "stage": "finished",
                "started_at": "2026-11-30T01:30:00Z",
                "finished_at": "2026-11-30T01:35:00Z",
                "secret_token": "MUST_NOT_LEAK_12345",
                "local_host_path": "/Users/private/secret/path",
                "website": {
                    "status": "held_history_regression",
                    "snapshot_id": "daily-tw-2026-test-bundle",
                    "regression_summary": {
                        "markets": {
                            "US": {
                                "truncated_count": 1,
                                "dropped_count": 0,
                                "missing_benchmarks": [],
                                "sample_symbols": ["IVEA"],
                            }
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir, base_url="https://stocks.example.test")
    payload = server.call_tool("get_pipeline_status", {})
    raw_text = json.dumps(payload, ensure_ascii=False)
    assert "MUST_NOT_LEAK_12345" not in raw_text
    assert "/Users/private" not in raw_text
    assert str(mcp_bundle_dir) not in raw_text
    assert payload["source_id"] == "daily-tw-2026-test-bundle"
    assert payload["daily_update"]["status"] == "attention_required"
    assert payload["daily_update"]["website"]["status"] == "held_history_regression"
    assert payload["daily_update"]["website"]["regression_summary"]["markets"]["US"]["sample_symbols"] == ["IVEA"]
    assert "recent_turning_points" in payload["markets"]["TW"]


def test_resolve_detail_and_tri_state_null_preservation(mcp_bundle_dir: Path):
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir, base_url="https://stocks.example.test")

    resolved = server.call_tool("resolve_stocks", {"market": "TW", "queries": ["昇達科", "2313", "不存在的假股票XYZ"]})
    assert resolved["results"]["昇達科"][0]["symbol"] == "3491"
    assert resolved["results"]["2313"][0]["symbol"] == "2313"
    assert resolved["results"]["不存在的假股票XYZ"] == []

    detail = server.call_tool("get_stock_detail", {"market": "TW", "symbols": ["3491", "6999", "6998"]})
    by_sym = {item["symbol"]: item for item in detail["stocks"]}
    assert "航太軍工與無人機衛星" in by_sym["3491"]["sector_names"]
    assert "光通訊與網通設備" in by_sym["3491"]["sector_names"]

    # 6999 has 100 bars: SMA50 is known, while SMA150/SMA200, close_above_sma200, and aligned MUST stay None (never False!)
    short_100 = by_sym["6999"]
    assert isinstance(short_100["sma50"], float)
    assert short_100["close_above_sma50"] is True
    assert short_100["sma150"] is None
    assert short_100["sma200"] is None
    assert short_100["close_above_sma200"] is None
    assert short_100["aligned"] is None

    # 6998 has only 45 bars (<50 and <63): SMA50, PR, sample_pr, and eff_pr MUST all stay None (never 0!)
    short_45 = by_sym["6998"]
    assert short_45["sma50"] is None
    assert short_45["pr"] is None
    assert short_45["sample_pr"] is None
    assert short_45["eff_pr"] is None


def test_screen_stocks_generic_filters_dynamic_theme_symbols_and_deep_link(mcp_bundle_dir: Path):
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir, base_url="https://stocks.example.test")

    schema = server.call_tool("describe_screener_schema", {"market": "TW"})
    field_keys = {f["key"] for f in schema["filter_fields"]}
    assert {"eff_pr", "equity_eff_pr", "distance_sma50", "atr14_pct", "volume_ratio20", "rsi14"}.issubset(field_keys)

    res = server.call_tool(
        "screen_stocks",
        {
            "market": "TW",
            "symbols": ["3491", "2313", "6285", "6999"],
            "label": "低軌衛星",
            "mode": "aligned",
            "filters": [{"key": "eff_pr", "op": "gte", "value": 50}],
            "sort_by": "pr_desc",
            "limit": 10,
        },
    )
    matched_syms = [s["symbol"] for s in res["stocks"]]
    # 6999 has aligned=None (insufficient history for SMA200), so mode="aligned" must NOT include it
    assert "6999" not in matched_syms
    assert set(matched_syms).issubset({"3491", "2313", "6285"})
    assert "https://stocks.example.test/screener/?" in res["deep_link"]
    assert "symbols=3491%2C2313%2C6285%2C6999" in res["deep_link"] or "symbols=3491,2313,6285,6999" in res["deep_link"]
    assert "%E4%BD%8E%E8%BB%8C%E8%A1%9B%E6%98%9F" in res["deep_link"]


def test_compare_relative_strength_custom_benchmark_subset_and_cache(mcp_bundle_dir: Path):
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir, base_url="https://stocks.example.test")

    # Omit dates -> returns candidate turning-point dates for benchmark
    anchors = server.call_tool("compare_relative_strength", {"market": "TW", "benchmark": "IX0001", "lookback_days": 60})
    assert anchors["mode"] == "turning_points_preview"
    assert len(anchors["available_sessions_tail"]) > 10
    first_d = anchors["available_sessions_tail"][0]
    second_d = anchors["available_sessions_tail"][-1]

    # Compare against custom stock benchmark (2454) on a theme symbol subset (fast path)
    sub_res = server.call_tool(
        "compare_relative_strength",
        {
            "market": "TW",
            "benchmark": "2454",
            "first_date": first_d,
            "second_date": second_d,
            "symbols": ["2330", "3491", "3017"],
            "limit": 10,
        },
    )
    assert sub_res["benchmark"] == "2454"
    assert set(s["symbol"] for s in sub_res["stocks"]).issubset({"2330", "3491", "3017"})
    assert "rs_bench=2454" in sub_res["deep_link"]

    # Full-market path populates and hits LRU cache cleanly
    full_1 = server.call_tool(
        "compare_relative_strength",
        {"market": "TW", "benchmark": "IX0001", "first_date": first_d, "second_date": second_d, "limit": 5},
    )
    full_2 = server.call_tool(
        "compare_relative_strength",
        {"market": "TW", "benchmark": "IX0001", "first_date": first_d, "second_date": second_d, "limit": 5},
    )
    assert full_1["match_count"] == full_2["match_count"]
    assert full_2["cache_hit"] is True


def test_get_stock_candles_bounds_and_null_volume_preservation(mcp_bundle_dir: Path):
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir, base_url="https://stocks.example.test")

    candles = server.call_tool("get_stock_candles", {"market": "TW", "symbols": ["3491", "6285"], "bars": 30})
    assert len(candles["series"]["3491"]["candles"]) == 30
    assert candles["series"]["3491"]["candles"][-1]["volume"] is not None
    # 6285 had no source OHLCV volume -> volume MUST stay None, never fabricated 0!
    assert candles["series"]["6285"]["candles"][-1]["volume"] is None

    # > 200 symbols rejected cleanly via JSON-RPC tool error
    too_many = [f"S{i:04d}" for i in range(201)]
    err_resp = server.handle_message(
        {"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": {"name": "get_stock_candles", "arguments": {"market": "TW", "symbols": too_many, "bars": 30}}}
    )
    assert err_resp["result"]["isError"] is True


def test_stdio_cli_demo_mode_runs_offline_without_touching_local_data():
    env = {
        "PATH": "/usr/bin:/bin",
        "PYTHONPATH": str((Path(__file__).resolve().parents[1] / "src")),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    requests_lines = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_pipeline_status", "arguments": {}}}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "screen_stocks", "arguments": {"market": "TW", "limit": 3}}}),
        ]
    ) + "\n"
    proc = subprocess.run(
        [sys.executable, "-m", "daily_stock_report.mcp_server", "--demo"],
        input=requests_lines,
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
        check=True,
    )
    lines = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
    assert [msg["id"] for msg in lines] == [1, 2, 3]
    status_content = json.loads(lines[1]["result"]["content"][0]["text"])
    assert status_content["is_demo"] is True
    screen_content = json.loads(lines[2]["result"]["content"][0]["text"])
    assert screen_content["market"] == "TW"
    assert "deep_link" in screen_content


VALID_TEST_MCP_TOKEN = "mcp-secret-token-0123456789abcdef0123456789"


@pytest.mark.django_db
def test_mcp_http_fail_closed_auth_cookie_rejection_and_methods(client, django_user_model, monkeypatch, settings, mcp_bundle_dir: Path):
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.PRIVATE_OWNER_USE = True
    settings.STOCK_REPORT_OUTPUT_DIR = mcp_bundle_dir

    init_body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})

    # 1. Fail-closed 404 when token unset or shorter than 32 chars
    monkeypatch.delenv("STOCK_REPORT_MCP_TOKEN", raising=False)
    r_unset = client.post("/mcp/", data=init_body, content_type="application/json")
    assert r_unset.status_code == 404

    monkeypatch.setenv("STOCK_REPORT_MCP_TOKEN", "too-short-token")
    r_short = client.post("/mcp/", data=init_body, content_type="application/json")
    assert r_short.status_code == 404

    # 2. Valid token configured -> missing/wrong token or cookie-only session MUST return 401
    monkeypatch.setenv("STOCK_REPORT_MCP_TOKEN", VALID_TEST_MCP_TOKEN)
    r_no_auth = client.post("/mcp/", data=init_body, content_type="application/json")
    assert r_no_auth.status_code == 401
    assert "Bearer" in r_no_auth.headers.get("WWW-Authenticate", "")

    r_bad_auth = client.post(
        "/mcp/",
        data=init_body,
        content_type="application/json",
        HTTP_AUTHORIZATION="Bearer wrong-token-0123456789abcdef0123456789",
    )
    assert r_bad_auth.status_code == 401

    user = django_user_model.objects.create_user(username="member1", password="StrongPassword!12345")
    client.force_login(user)
    r_cookie_only = client.post("/mcp/", data=init_body, content_type="application/json")
    assert r_cookie_only.status_code == 401

    # 3. Non-POST methods return 405 with Allow: POST (per MCP Stateless Streamable HTTP spec)
    r_get = client.get("/mcp/", HTTP_AUTHORIZATION=f"Bearer {VALID_TEST_MCP_TOKEN}")
    assert r_get.status_code == 405
    assert r_get.headers.get("Allow") == "POST"

    # 4. Both /mcp (no trailing slash) and /mcp/ succeed with 200 without 301 redirect
    for path in ("/mcp", "/mcp/"):
        r_ok = client.post(
            path,
            data=init_body,
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {VALID_TEST_MCP_TOKEN}",
        )
        assert r_ok.status_code == 200
        assert r_ok.headers.get("Cache-Control") == "private, no-store"
        assert r_ok.json()["result"]["serverInfo"]["name"] == "daily-stock-report-mcp"

    # 5. JSON-RPC notification returns 202 Accepted with empty body
    r_notif = client.post(
        "/mcp/",
        data=json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {VALID_TEST_MCP_TOKEN}",
    )
    assert r_notif.status_code == 202
    assert r_notif.content == b""


def test_mcp_http_demo_mode_payload_guards_and_rate_limiting(client, monkeypatch, settings):
    from daily_stock_report.webapp import mcp_views

    mcp_views.reset_mcp_rate_limits_for_test()
    monkeypatch.setenv("STOCK_REPORT_MCP_TOKEN", VALID_TEST_MCP_TOKEN)
    auth = {"HTTP_AUTHORIZATION": f"Bearer {VALID_TEST_MCP_TOKEN}"}

    # Demo mode (STOCK_REPORT_SOURCE='demo', STOCK_REPORT_OUTPUT_DIR=None) never throws 500!
    settings.STOCK_REPORT_SOURCE = "demo"
    settings.STOCK_REPORT_OUTPUT_DIR = None
    r_demo = client.post(
        "/mcp/",
        data=json.dumps({"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "get_pipeline_status", "arguments": {}}}),
        content_type="application/json",
        **auth,
    )
    assert r_demo.status_code == 200
    demo_payload = json.loads(r_demo.json()["result"]["content"][0]["text"])
    assert demo_payload["is_demo"] is True

    # Unsupported media type -> 415; oversized body -> 413; duplicate key / NaN -> 400 parse error
    assert client.post("/mcp/", data="{}", content_type="text/plain", **auth).status_code == 415
    assert client.post("/mcp/", data="{" + (" " * 66000) + "}", content_type="application/json", **auth).status_code == 413
    r_dup = client.post("/mcp/", data='{"jsonrpc":"2.0","id":1,"id":2,"method":"ping"}', content_type="application/json", **auth)
    assert r_dup.status_code == 400
    assert r_dup.json()["error"]["code"] == -32700

    # Sliding-window rate limit triggers 429 Too Many Requests with Retry-After
    monkeypatch.setattr(mcp_views, "MCP_MAX_REQUESTS_PER_MINUTE", 3)
    mcp_views.reset_mcp_rate_limits_for_test()
    ping_body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
    for _ in range(3):
        assert client.post("/mcp/", data=ping_body, content_type="application/json", **auth).status_code == 200
    r_limited = client.post("/mcp/", data=ping_body, content_type="application/json", **auth)
    assert r_limited.status_code == 429
    assert int(r_limited.headers["Retry-After"]) >= 1


@pytest.mark.django_db
def test_mcp_generated_deep_link_renders_cleanly_on_authenticated_screener(client, django_user_model, monkeypatch, settings, mcp_bundle_dir: Path):
    from daily_stock_report.webapp import mcp_views
    from urllib.parse import urlsplit

    mcp_views.reset_mcp_rate_limits_for_test()
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.PRIVATE_OWNER_USE = True
    settings.STOCK_REPORT_OUTPUT_DIR = mcp_bundle_dir
    monkeypatch.setenv("STOCK_REPORT_MCP_TOKEN", VALID_TEST_MCP_TOKEN)

    rpc_resp = client.post(
        "/mcp/",
        data=json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {
                    "name": "screen_stocks",
                    "arguments": {
                        "market": "TW",
                        "symbols": ["3491", "2313", "6285"],
                        "label": "低軌衛星",
                        "mode": "aligned",
                        "filters": [{"key": "eff_pr", "op": "gte", "value": 60}],
                    },
                },
            }
        ),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {VALID_TEST_MCP_TOKEN}",
    )
    assert rpc_resp.status_code == 200
    result_obj = json.loads(rpc_resp.json()["result"]["content"][0]["text"])
    parsed_link = urlsplit(result_obj["deep_link"])

    user = django_user_model.objects.create_user(username="viewer", password="StrongPassword!12345")
    client.force_login(user)
    page_resp = client.get(f"{parsed_link.path}?{parsed_link.query}")
    assert page_resp.status_code == 200
    html = page_resp.content.decode("utf-8")
    assert 'id="external-filter-banner"' in html
    assert 'id="clear-external-filter"' in html


def test_every_schema_catalog_field_resolves_on_real_overview_rows_and_strict_string_params(mcp_bundle_dir: Path):
    import pytest
    from daily_stock_report.mcp_server import FILTER_SCHEMA_CATALOG, McpToolInputError, ReadOnlyStockMcpServer, screener_value
    from daily_stock_report.web_bundle import load_screener_overview

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir, base_url="https://stocks.example.test")
    overview = load_screener_overview(mcp_bundle_dir / "daily-web-bundle.sqlite3", "TW")
    full_row = next(r for r in overview["stocks"] if r["symbol"] == "2330")

    # Every single key advertised in FILTER_SCHEMA_CATALOG must exist on row or row["indicators"] (never an unmapped typo!)
    for field_spec in FILTER_SCHEMA_CATALOG:
        key = field_spec["key"]
        assert (
            key in full_row
            or key in full_row.get("indicators", {})
            or key in ("rs_new_high", "close_above_sma50", "close_above_sma150", "close_above_sma200")
        ), f"Catalog field {key!r} is missing from overview stock row and indicators!"
        # For 2330 (full 260-session stock with OHLCV and market_cap), non-sample-only fields resolve cleanly
        val = screener_value(full_row, key)
        if key not in ("sample_pr", "equity_sample_pr"):
            assert val is not None, f"Expected known value on full-history stock 2330 for {key!r}, got None"

    # Friendly alias rs_today_high maps to rs_today_at_high
    assert screener_value(full_row, "rs_today_high") == full_row["indicators"]["rs_today_at_high"]

    # Non-string or control-character sector_id / kind / mode / sort_by / level rejected cleanly
    with pytest.raises(McpToolInputError):
        server.call_tool("screen_stocks", {"market": "TW", "kind": 123})
    with pytest.raises(McpToolInputError):
        server.call_tool("screen_stocks", {"market": "TW", "sector_id": ["not-a-string"]})
    with pytest.raises(McpToolInputError):
        server.call_tool("compare_relative_strength", {"market": "TW", "first_date": "2025-11-10", "second_date": "2025-11-12", "sector_id": "bad\x00sec"})
    with pytest.raises(McpToolInputError):
        server.call_tool("get_top_sectors", {"market": "TW", "level": 999})


@pytest.mark.django_db
def test_audit_pass1_security_redaction_axes_isolation_heavy_rs_limit_and_ro_invariance(
    client, django_user_model, monkeypatch, settings, mcp_bundle_dir: Path, tmp_path: Path
):
    import hashlib
    from concurrent.futures import ThreadPoolExecutor
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer, _RS_COMPARE_CACHE
    from daily_stock_report.webapp import mcp_views

    mcp_views.reset_mcp_rate_limits_for_test()
    _RS_COMPARE_CACHE.clear()
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.PRIVATE_OWNER_USE = True
    settings.STOCK_REPORT_OUTPUT_DIR = mcp_bundle_dir
    monkeypatch.setenv("STOCK_REPORT_MCP_TOKEN", VALID_TEST_MCP_TOKEN)

    # 1. Repeated invalid Bearer tokens on /mcp/ must NOT lock out member web login via django-axes
    user = django_user_model.objects.create_user(username="owner_audit", password="StrongPassword!12345")
    ping_body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
    for _ in range(8):
        r = client.post("/mcp/", data=ping_body, content_type="application/json", HTTP_AUTHORIZATION="Bearer wrong-token-value-12345678901234567890")
        assert r.status_code == 401
    login_resp = client.post("/login/", {"username": "owner_audit", "password": "StrongPassword!12345"})
    assert login_resp.status_code == 302
    client.logout()

    # 2. _sanitize_daily_update_status strips paths, channels, unknown fields, and symlinked status files
    status_file = mcp_bundle_dir / "daily-update-status.json"
    status_file.write_text(
        json.dumps(
            {
                "schema": "daily-update-status-v1",
                "status": "attention_required",
                "error_code": "/Users/secret/path/must-not-leak",
                "reason_code": "C:\\Windows\\secret\\leak",
                "private_token": "super-secret-value",
                "channels": {"gmail": {"recipient": "private@example.com"}, "telegram": {"bot_token": "secret-bot"}},
                "website": {
                    "status": "held_history_regression",
                    "snapshot_id": "/var/data/secret",
                    "regression_summary": {
                        "markets": {
                            "US": {
                                "truncated_count": 1,
                                "dropped_count": 0,
                                "missing_benchmarks": ["../etc/passwd"],
                                "sample_symbols": ["PBT", "/bad/symbol"],
                            }
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir, base_url="https://stocks.example.test")
    pipe = server.call_tool("get_pipeline_status", {})
    dumped = json.dumps(pipe)
    for forbidden in ("secret", "private@example.com", "passwd", "/Users", "C:\\"):
        assert forbidden not in dumped
    assert pipe["daily_update"]["website"]["regression_summary"]["markets"]["US"]["sample_symbols"] == ["PBT"]

    status_file.unlink()
    secret_target = tmp_path / "outside-secret.json"
    secret_target.write_text('{"status": "complete"}', encoding="utf-8")
    status_file.symlink_to(secret_target)
    assert server.call_tool("get_pipeline_status", {})["daily_update"] is None
    status_file.unlink()

    # 3. Heavy uncached full-market RS rate limit (429) vs subset fast-path & cached hits
    monkeypatch.setattr(mcp_views, "MCP_MAX_FULL_RS_PER_MINUTE", 1)
    monkeypatch.setattr(mcp_views, "MCP_MAX_REQUESTS_PER_MINUTE", 50)
    mcp_views.reset_mcp_rate_limits_for_test()
    _RS_COMPARE_CACHE.clear()
    anchors = server.call_tool("compare_relative_strength", {"market": "TW"})
    d1, d2, d3 = anchors["available_sessions_tail"][0], anchors["available_sessions_tail"][-2], anchors["available_sessions_tail"][-1]
    auth = {"HTTP_AUTHORIZATION": f"Bearer {VALID_TEST_MCP_TOKEN}"}

    # Subset RS call does NOT consume heavy full-market RS quota
    r_sub = client.post(
        "/mcp/",
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "compare_relative_strength", "arguments": {"market": "TW", "first_date": d1, "second_date": d3, "symbols": ["2330", "3491"]}}}),
        content_type="application/json",
        **auth,
    )
    assert r_sub.status_code == 200

    # 1st uncached full-market RS succeeds (quota=1); repeated identical call hits cache and still succeeds!
    full_req_1 = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "compare_relative_strength", "arguments": {"market": "TW", "first_date": d1, "second_date": d3}}})
    assert client.post("/mcp/", data=full_req_1, content_type="application/json", **auth).status_code == 200
    assert client.post("/mcp/", data=full_req_1, content_type="application/json", **auth).status_code == 200

    # 2nd distinct uncached full-market RS within 60s hits 429 heavy-RS rate limit!
    full_req_2 = json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "compare_relative_strength", "arguments": {"market": "TW", "first_date": d1, "second_date": d2}}})
    assert client.post("/mcp/", data=full_req_2, content_type="application/json", **auth).status_code == 429

    # 4. Concurrent multi-thread tool execution leaves SQLite bundle byte-for-byte untouched
    bundle_file = mcp_bundle_dir / "daily-web-bundle.sqlite3"
    sha_before = hashlib.sha256(bundle_file.read_bytes()).hexdigest()
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [
            pool.submit(server.call_tool, "screen_stocks", {"market": "TW", "limit": 5}),
            pool.submit(server.call_tool, "get_top_sectors", {"market": "TW", "level": "small"}),
            pool.submit(server.call_tool, "resolve_stocks", {"market": "TW", "queries": ["2330", "昇達科"]}),
            pool.submit(server.call_tool, "get_stock_detail", {"market": "TW", "symbols": ["2330", "6999"]}),
            pool.submit(server.call_tool, "get_stock_candles", {"market": "TW", "symbols": ["2330", "3491"], "bars": 20}),
            pool.submit(server.call_tool, "compare_relative_strength", {"market": "TW", "first_date": d1, "second_date": d3}),
        ]
        for fut in futures:
            assert isinstance(fut.result(), dict)
    assert hashlib.sha256(bundle_file.read_bytes()).hexdigest() == sha_before






def test_screen_stocks_deep_link_carries_exclude_symbols_so_web_view_matches_mcp_result(mcp_bundle_dir: Path):
    from urllib.parse import parse_qs, urlsplit
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir, base_url="https://stocks.example.test")
    res = server.call_tool("screen_stocks", {"market": "TW", "exclude_symbols": ["2330", "2454"], "limit": 50})
    syms = {s["symbol"] for s in res["stocks"]}
    assert not syms & {"2330", "2454"}
    query = parse_qs(urlsplit(res["deep_link"]).query)
    assert query["exclude"] == ["2330,2454"]
    # Without exclude_symbols the parameter is omitted entirely
    plain = server.call_tool("screen_stocks", {"market": "TW", "limit": 5})
    assert "exclude" not in parse_qs(urlsplit(plain["deep_link"]).query)


@pytest.mark.parametrize("selection", ["filtered", "default", "sector", "unknown_sector", "unknown_exchange", "absent_kind"])
def test_audit_c_cross_runtime_python_mcp_to_nodejs_screener_deep_link_exact_parity(mcp_bundle_dir: Path, selection: str):
    import shutil
    from urllib.parse import urlsplit
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer
    from daily_stock_report.web_bundle import load_screener_overview

    repo_root = Path(__file__).resolve().parents[1]
    pinned_ver = (repo_root / ".node-version").read_text(encoding="utf-8").strip()
    local_node = repo_root / f".local-tools/node-v{pinned_ver}/bin/node"
    node_bin = str(local_node) if local_node.is_file() else shutil.which("node")
    if node_bin is None:
        pytest.skip("node runtime unavailable")

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir, base_url="https://stocks.example.test")
    overview = load_screener_overview(mcp_bundle_dir / "daily-web-bundle.sqlite3", "TW")

    arguments = {"market": "TW", "limit": 50}
    if selection == "filtered":
        arguments.update({
            "symbols": ["3491", "2313", "6285", "3017", "2330", "6999"],
            "exclude_symbols": ["2330"],
            "mode": "aligned",
            "filters": [
                {"key": "eff_pr", "op": "gt", "value": 40},
                {"key": "atr14_pct", "op": "lt", "value": 20},
                {"key": "sma200", "op": "known"},
            ],
            "sort_by": "ret20_desc",
            "label": "低軌與散熱",
        })
    elif selection == "sector":
        arguments["sector_id"] = overview["sectors"][0]["sector_id"]
    elif selection == "unknown_sector":
        arguments["sector_id"] = "tw_unavailable"
    elif selection == "unknown_exchange":
        arguments["filters"] = [{"key": "exchange", "op": "eq", "value": "unavailable"}]
    elif selection == "absent_kind":
        arguments["kind"] = "emerging"
    mcp_res = server.call_tool("screen_stocks", arguments)
    py_symbols = [row["symbol"] for row in mcp_res["stocks"]]
    if selection.startswith("unknown_") or selection == "absent_kind":
        assert py_symbols == []
    else:
        assert py_symbols
    if selection == "filtered":
        assert len(py_symbols) >= 2 and "2330" not in py_symbols and "6999" not in py_symbols

    query_str = "?" + urlsplit(mcp_res["deep_link"]).query
    js_probe = """
import fs from 'node:fs';
import {
  adaptConfigForMarket,
  filterScreenerStocks,
  parseScreenerUrlOverrides,
  partitionConfigFiltersForDom,
  sortScreenerStocks,
} from './src/daily_stock_report/webapp/static/webapp/chart-model.mjs';
import { hydrateInitialScreenerView } from './src/daily_stock_report/webapp/static/webapp/screener.mjs';

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const overrides = parseScreenerUrlOverrides(input.query);
const validExchanges = new Set(input.stocks.map(stock => stock.exchange).filter(Boolean));
let config;
let fromUrl;
await hydrateInitialScreenerView({
  explicitSector: new URLSearchParams(input.query).get('sector') || '',
  draft: { presetId: 'p1', config: { mode: 'minervini', scale_mode: 'log', lower_symbol: '2313', bars: 252, filters: [{ key: 'eff_pr', op: 'gte', value: 99 }] } },
  defaultPreset: null,
  urlOverrides: overrides,
  setActivePresetId() {},
  renderPresetSelect() {},
  setPresetStatus() {},
  renderFallback() {},
  applyConfig(rawConfig, options) {
    fromUrl = options.fromUrl;
    config = adaptConfigForMarket(rawConfig, {
      validSectorIds: new Set(input.sectorIds),
      validExchanges,
      preserveUrlFilters: fromUrl,
    });
    return {applied: true, listUpdated: true};
  },
});
const part = partitionConfigFiltersForDom(config, {
  booleanKeys: new Set(['aligned', 'rs_new_high', 'rs_today_at_high', 'rs_today_breakout']),
  numericKeys: new Set(['eff_pr', 'distance_sma50', 'atr14_pct', 'return_1', 'return_20']),
  validExchanges,
});
const domFilters = [];
for (const [k, op] of Object.entries(part.booleanSelects)) domFilters.push({ key: k, op });
for (const [slot, val] of Object.entries(part.numericInputs)) {
  const [k, rawOp] = slot.split(':');
  domFilters.push({ key: k, op: k === 'eff_pr' && rawOp === 'gte' ? part.prMinOperator : rawOp, value: Number(val) });
}
const effectiveFilters = [...domFilters, ...part.extraFilters];
const filtered = filterScreenerStocks(input.stocks, {
  kind: config.kind,
  mode: config.mode,
  sectorId: config.sector_id,
  filters: effectiveFilters,
  symbols: overrides?.symbols,
  excludeSymbols: overrides?.excludeSymbols,
});
const sorted = sortScreenerStocks(filtered, config.sort_by, null, { fromUrl });
process.stdout.write(JSON.stringify({
  fromUrl,
  symbols: sorted.map(r => r.symbol),
  scale_mode: config.scale_mode,
  lower_symbol: config.lower_symbol,
}));
"""
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", js_probe],
        input=json.dumps({
            "query": query_str,
            "stocks": overview["stocks"],
            "sectorIds": [sector["sector_id"] for sector in overview["sectors"]],
        }),
        text=True,
        capture_output=True,
        cwd=str(repo_root),
        timeout=10,
        check=True,
    )
    js_out = json.loads(proc.stdout)
    assert js_out["fromUrl"] is True
    assert js_out["symbols"] == py_symbols
    assert js_out["scale_mode"] == "log"
    assert js_out["lower_symbol"] == "2313"


def test_detail_link_does_not_turn_on_stateless_filtering(mcp_bundle_dir: Path):
    from urllib.parse import parse_qs, urlsplit
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir)
    result = server.call_tool("get_stock_detail", {"market": "TW", "symbols": ["2330"]})
    query = parse_qs(urlsplit(result["stocks"][0]["deep_link"]).query)
    assert query == {"market": ["TW"], "symbol": ["2330"]}


@pytest.mark.django_db
def test_mcp_rs_link_preserves_small_threshold_in_website_request(client, django_user_model, settings, mcp_bundle_dir):
    from urllib.parse import parse_qs, urlsplit
    from daily_stock_report.mcp_server import ReadOnlyStockMcpServer

    server = ReadOnlyStockMcpServer(output_dir=mcp_bundle_dir)
    dates = server.call_tool("compare_relative_strength", {"market": "TW"})["available_sessions_tail"]
    result = server.call_tool("compare_relative_strength", {
        "market": "TW",
        "first_date": dates[0],
        "second_date": dates[-1],
        "min_gain_pct": 1e-7,
        "limit": 50,
    })
    query = parse_qs(urlsplit(result["deep_link"]).query)
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.PRIVATE_OWNER_USE = True
    settings.STOCK_REPORT_OUTPUT_DIR = mcp_bundle_dir
    client.force_login(django_user_model.objects.create_user(username="rs-link-viewer"))
    response = client.get("/screener/rs-compare/", {
        "market": query["market"][0],
        "benchmark": query["rs_bench"][0],
        "first": query["rs_first"][0],
        "second": query["rs_second"][0],
        "min_gain_pct": query["rs_min_gain"][0],
        "source_id": result["source_id"],
    })
    assert response.status_code == 200
    assert response.json()["match_count"] == result["match_count"] > 0
    assert {symbol for symbol, matches in response.json()["matches"].items() if matches} == {
        row["symbol"] for row in result["stocks"]
    }


def test_rs_comparison_breaks_ties_by_strength_then_pr():
    from daily_stock_report.mcp_server import sort_screener_rows

    rows = [
        {"symbol": "PR90", "strong_match": False, "eff_pr": 90},
        {"symbol": "PR60B", "strong_match": True, "eff_pr": 60},
        {"symbol": "PR50", "strong_match": True, "eff_pr": 50},
        {"symbol": "PR60A", "strong_match": True, "eff_pr": 60},
        {"symbol": "BIGGEST", "strong_match": False, "eff_pr": 40},
        {"symbol": "UNKNOWN", "strong_match": True, "eff_pr": 100},
    ]
    gains = dict.fromkeys(("PR90", "PR60B", "PR50", "PR60A"), 10.0)
    gains["BIGGEST"] = 12.0
    ordered = sort_screener_rows(rows, sort_by="rs_gain_desc", rs_gains=gains)
    assert [row["symbol"] for row in ordered] == ["BIGGEST", "PR60A", "PR60B", "PR50", "PR90", "UNKNOWN"]


def test_unknown_filter_key_cannot_match_the_whole_market():
    from daily_stock_report.mcp_server import McpToolInputError, _validate_filters
    with pytest.raises(McpToolInputError, match="volume_raito20"):
        _validate_filters([{"key": "volume_raito20", "op": "unknown"}])
    assert _validate_filters([{"key": "rs_today_high", "op": "unknown"}])
