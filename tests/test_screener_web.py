"""Tests for authenticated quick-scan screener views and verification-daily chart bundle integration."""

from datetime import date
import pytest
from django.contrib.auth import get_user_model

from daily_stock_report.models import Snapshot
from daily_stock_report.sectors import SectorTaxonomy, rank_market_sectors
from daily_stock_report.verification import build_verification_export, sample_rankings
from daily_stock_report.web_bundle import WEB_BUNDLE_FILENAME, export_web_bundle
from tests.test_web_bundle import _sample_market, _sessions
from tests.test_web_environments import inspect_settings, production_values


def _write_test_bundle(root_dir):
    sessions = _sessions(date(2025, 4, 1), 320)
    tw_m = _sample_market("TW", "IX0001", ["2330", "2344", "3017", "2303", "2454", "2317", "2308"], sessions)
    us_m = _sample_market("US", "QQQ", ["AVGO", "MU", "FSLR", "ALAB", "AAOI", "AMKR", "ON"], sessions)
    snapshot = Snapshot("4", "daily-tw-web-test", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (tw_m, us_m))
    export = build_verification_export(snapshot)
    sample_prs = sample_rankings(export)
    tw_tax = SectorTaxonomy(
        market="TW",
        version="tw-v2",
        source="test",
        symbol_sectors={"2330": ("tw_foundry",), "2344": ("tw_memory",), "3017": ("tw_thermal",),
                        "2303": ("tw_foundry",), "2454": ("tw_foundry",), "2317": ("tw_foundry",), "2308": ("tw_foundry",)},
        sector_names={"tw_foundry": "晶圓製造與代工", "tw_memory": "記憶體", "tw_thermal": "散熱與熱管理"},
    )
    us_tax = SectorTaxonomy(
        market="US",
        version="us-v3",
        source="test",
        symbol_sectors={"AVGO": ("us_ai_compute",), "MU": ("us_memory_storage",), "FSLR": ("us_clean_energy",),
                        "ALAB": ("us_ai_compute", "us_optical_net"), "AAOI": ("us_optical_net",),
                        "AMKR": ("us_semi_equip",), "ON": ("us_power_semi",)},
        sector_names={"us_ai_compute": "AI運算與邏輯晶片", "us_memory_storage": "記憶體與儲存晶片",
                      "us_clean_energy": "綠能再生與儲能電池", "us_optical_net": "光通訊與高速網路",
                      "us_semi_equip": "半導體封測、設備與材料", "us_power_semi": "功率半導體與類比／電源IC"},
    )
    summaries = (
        rank_market_sectors(export.markets[0], tw_tax, sample_prs=sample_prs["TW"], min_members=1),
        rank_market_sectors(export.markets[1], us_tax, sample_prs=sample_prs["US"], min_members=1),
    )
    metadata = {
        "TW": {"2330": {"name": "台積電", "venue": "TSE"}, "2344": {"name": "華邦電", "venue": "TSE"}},
        "US": {"AVGO": {"name": "Broadcom Inc.", "venue": "XNAS"}, "MU": {"name": "Micron", "venue": "XNAS"}},
    }
    out_dir = root_dir / "20261114"
    bundle_path = export_web_bundle(
        out_dir / WEB_BUNDLE_FILENAME,
        snapshot=snapshot,
        export=export,
        metadata=metadata,
        taxonomies={"TW": tw_tax, "US": us_tax},
        summaries=summaries,
        sample_prs=sample_prs,
        is_full_market_complete=False,
    )
    return bundle_path


@pytest.mark.django_db
def test_screener_requires_login_and_works_in_demo_mode(client):
    assert client.get("/screener/").status_code == 302
    assert client.get("/screener/data/").status_code == 302
    user = get_user_model().objects.create_user("screener-user")
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")

    page = client.get("/screener/?market=US")
    assert page.status_code == 200
    body = page.content.decode()
    assert "screener-app" in body
    assert "族群分類" in body

    resp = client.get("/screener/data/?market=US")
    assert resp.status_code == 200
    assert "no-store" in resp["Cache-Control"]
    data = resp.json()
    assert data["market"] == "US"
    assert data["stock_count"] > 0
    assert {s["level"] for s in data["sectors"]} == {"major", "middle", "small"}
    assert "close_above_sma50" in data["stocks"][0]
    assert "indicators" in data["stocks"][0]
    for level in ("major", "middle", "small"):
        stats = client.get("/sectors/", {"market": "US", "level": level})
        assert stats.status_code == 200
        assert stats.context["sectors"]


@pytest.mark.django_db
def test_screener_and_chart_serve_verification_daily_bundle_when_debug(client, tmp_path, settings):
    _write_test_bundle(tmp_path)
    user = get_user_model().objects.create_user("bundle-viewer")
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")

    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path)

    page = client.get("/screener/?market=TW")
    assert page.status_code == 200
    assert "每日驗證快照" in page.content.decode()

    overview = client.get("/screener/data/?market=TW").json()
    assert overview["source_id"] == "daily-tw-web-test"
    assert any(s["sector_id"] == "tw_foundry" for s in overview["sectors"])
    row_2330 = next(r for r in overview["stocks"] if r["symbol"] == "2330")
    assert row_2330["name"] == "台積電"
    assert row_2330["strong_match"] is True

    chart = client.get("/charts/TW/data/", {"symbol": "2330", "benchmark": "IX0001"})
    assert chart.status_code == 200
    cjson = chart.json()
    assert cjson["chart_version"] == "1"
    assert cjson["stock"]["symbol"] == "2330"
    assert cjson["stock_meta"]["sector_names"] == ["晶圓製造與代工"]
    assert cjson["stock_meta"]["strong_match"] is True

    stale = client.get("/charts/TW/data/", {"symbol": "2330", "source_id": "stale"})
    assert stale.status_code == 409

    bad = client.get("/charts/TW/data/", {"symbol": "NOTFOUND"})
    assert bad.status_code == 400


@pytest.mark.django_db
def test_screener_returns_503_when_verification_bundle_missing(client, tmp_path, settings):
    user = get_user_model().objects.create_user("missing-viewer")
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path / "empty")

    assert client.get("/screener/").status_code == 503
    assert client.get("/screener/data/?market=TW").status_code == 503
    assert client.get("/charts/TW/data/").status_code == 503


def test_production_settings_never_enable_verification_daily(tmp_path):
    values = production_values(tmp_path)
    values.update(STOCK_REPORT_SOURCE="verification-daily", STOCK_REPORT_OUTPUT_DIR=str(tmp_path))
    result = inspect_settings("daily_stock_report.webapp.settings.production", values)
    assert result.returncode == 0, result.stderr
    assert '"source": "demo"' in result.stdout


@pytest.mark.django_db
def test_statistics_are_private_and_support_every_hierarchy_level(client, tmp_path, settings):
    assert client.get('/sectors/').status_code == 302
    _write_test_bundle(tmp_path)
    user = get_user_model().objects.create_user('statistics-viewer')
    client.force_login(user, backend='django.contrib.auth.backends.ModelBackend')
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = 'verification-daily'
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path)
    for level in ('major', 'middle', 'small'):
        response = client.get('/sectors/', {'market':'TW','level':level})
        assert response.status_code == 200
        body = response.content.decode()
        assert '強勢族群觀察' in body
        assert '樣本' in body
        assert '綜合分數' in body
        assert response.context['level'] == level
        assert all(s['level'] == level for s in response.context['sectors'])
    assert client.get('/sectors/?level=invalid').status_code == 404
    assert client.post('/sectors/').status_code == 405


@pytest.mark.django_db
def test_responsive_workspace_exposes_independent_panes_and_filters(client):
    user = get_user_model().objects.create_user('workspace-viewer')
    client.force_login(user, backend='django.contrib.auth.backends.ModelBackend')
    response = client.get('/screener/')
    body = response.content.decode()
    for identifier in ('mobile-show-chart','mobile-show-list','mobile-show-filters',
                       'sector-major','sector-middle','sector-select','kind-filters',
                       'upper-symbol','lower-symbol','mode-single','mode-dual',
                       'scale-linear','scale-log','toggle-volume',
                       'filter-controls-panel','swing-first','swing-second'):
        assert f'id="{identifier}"' in body
    assert 'RS 創 3M 新高' not in body
    assert '收盤資料，非盤中報價' in body


@pytest.mark.django_db
def test_low_comparison_rejects_bad_parameters_and_returns_unknown_for_synthetic_ohlc(client, tmp_path, settings):
    assert client.get('/screener/lows/').status_code == 302
    _write_test_bundle(tmp_path)
    user = get_user_model().objects.create_user('low-viewer')
    client.force_login(user, backend='django.contrib.auth.backends.ModelBackend')
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = 'verification-daily'
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path)
    chart = client.get('/charts/TW/data/', {'symbol':'2330','benchmark':'IX0001'}).json()
    valid = {'market':'TW','benchmark':'IX0001','first':chart['sessions'][-40],
             'second':chart['sessions'][-10],'left':'2','right':'2','radius':'3',
             'source_id':chart['source_id']}
    response = client.get('/screener/lows/', valid)
    assert response.status_code == 200, response.content
    result = response.json()
    assert result['source_id'] == chart['source_id']
    assert result['matches']
    assert all(value is None for value in result['matches'].values())
    assert result['status'] == 'incomplete'
    assert client.get('/screener/lows/', {**valid, 'left':'0'}).status_code == 400
    assert client.get('/screener/lows/', {**valid, 'right':'21'}).status_code == 400
    assert client.get('/screener/lows/', {**valid, 'first':'20260101'}).status_code == 400
    assert client.get('/screener/lows/', {**valid, 'source_id':'old'}).status_code == 409
    assert client.get('/screener/lows/?market=TW&market=US').status_code == 400
    assert client.post('/screener/lows/', valid).status_code == 405


@pytest.mark.django_db
def test_either_comparison_pane_can_use_a_stock_symbol(client, tmp_path, settings):
    _write_test_bundle(tmp_path)
    user = get_user_model().objects.create_user('stock-pair-viewer')
    client.force_login(user, backend='django.contrib.auth.backends.ModelBackend')
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = 'verification-daily'
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path)
    for upper, lower in (('2330','2344'), ('2344','2330')):
        response = client.get('/charts/TW/data/', {'symbol':upper, 'benchmark':lower})
        assert response.status_code == 200
        data = response.json()
        assert data['stock']['symbol'] == upper
        assert data['benchmark']['symbol'] == lower
        assert data['sessions']


@pytest.mark.django_db
def test_screener_serves_etfs_and_emerging_with_kind_and_chart_support(client, tmp_path, settings):
    from fractions import Fraction
    from pathlib import Path
    from daily_stock_report.web_bundle import ExtraInstrument

    sessions = _sessions(date(2025, 4, 1), 320)
    tw_m = _sample_market("TW", "IX0001", ["2330", "2344", "3017", "2303", "2454"], sessions)
    us_m = _sample_market("US", "QQQ", ["AVGO", "MU"], sessions)
    snapshot = Snapshot("4", "daily-tw-etf-web-test", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (tw_m, us_m))
    export = build_verification_export(snapshot)
    sample_prs = sample_rankings(export)
    tw_tax = SectorTaxonomy("TW", "tw-v2", "test", {s: ("tw_foundry",) for s in ("2330", "2344", "3017", "2303", "2454")}, {"tw_foundry": "晶圓製造與代工"})
    us_tax = SectorTaxonomy("US", "us-v3", "test", {"AVGO": ("us_ai_compute",), "MU": ("us_memory_storage",)}, {"us_ai_compute": "AI運算與邏輯晶片", "us_memory_storage": "記憶體與儲存晶片"})
    summaries = (
        rank_market_sectors(export.markets[0], tw_tax, sample_prs=sample_prs["TW"], min_members=1),
        rank_market_sectors(export.markets[1], us_tax, sample_prs=sample_prs["US"], min_members=1),
    )
    out_dir = tmp_path / "20261114"
    raw_ohlcv = {
        "TW": {
            "0050": {
                s.date.isoformat(): (100.0 + i, 100.0 + i, 100.0 + i, 100.0 + i, 1000.0)
                for i, s in enumerate(sessions)
            }
        }
    }
    export_web_bundle(
        out_dir / WEB_BUNDLE_FILENAME,
        snapshot=snapshot,
        export=export,
        metadata={"TW": {"2330": {"name": "台積電", "venue": "TSE"}}, "US": {"AVGO": {"name": "Broadcom", "venue": "XNAS"}}},
        taxonomies={"TW": tw_tax, "US": us_tax},
        summaries=summaries,
        sample_prs=sample_prs,
        raw_ohlcv_by_market=raw_ohlcv,
        extra_instruments_by_market={
            "TW": [
                ExtraInstrument("0050", "etf", "元大台灣50", "TWSE", None, {s.date: Fraction(100 + i) for i, s in enumerate(sessions)}, ("tw_etf_listed",), {"tw_etf_listed": "上市 ETF"}),
                ExtraInstrument("7924", "emerging", "TLC-KY", "ESB", sessions[-60].date, {s.date: Fraction(200 + i) for i, s in enumerate(sessions[-60:])}, ("tw_foundry",), {"tw_foundry": "晶圓製造與代工"}),
            ],
            "US": [
                ExtraInstrument("SPY", "etf", "SPDR S&P 500 ETF Trust", "ARCX", None, {s.date: Fraction(500 + i) for i, s in enumerate(sessions)}, ("us_etf_arca",), {"us_etf_arca": "NYSE Arca ETF"}),
            ],
        },
        is_full_market_complete=False,
    )

    user = get_user_model().objects.create_user("etf-viewer")
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path)

    tw_data = client.get("/screener/data/?market=TW").json()
    by_tw = {r["symbol"]: r for r in tw_data["stocks"]}
    assert by_tw["0050"]["kind"] == "etf" and by_tw["0050"]["eff_pr"] is not None and by_tw["0050"]["equity_eff_pr"] is None
    assert by_tw["0050"]["indicators"]["sma200_rising_1m"] is True
    assert by_tw["0050"]["indicators"]["above_52w_low_25pct"] is True
    assert by_tw["0050"]["indicators"]["within_52w_high_25pct"] is True
    assert by_tw["7924"]["kind"] == "emerging" and by_tw["7924"]["exchange"] == "興櫃" and by_tw["7924"]["equity_eff_pr"] is None
    assert by_tw["7924"]["indicators"]["sma200_rising_1m"] is None
    assert by_tw["7924"]["indicators"]["above_52w_low_25pct"] is None
    assert by_tw["7924"]["indicators"]["within_52w_high_25pct"] is None
    assert client.get("/charts/TW/data/", {"symbol": "7924", "benchmark": "0050"}).status_code == 200
    assert client.get("/charts/US/data/", {"symbol": "SPY", "benchmark": "QQQ"}).status_code == 200
    assert client.get("/screener/?market=TW").status_code == 200
    assert client.get("/watchlists/?market=TW").status_code == 200


@pytest.mark.django_db
def test_rs_compare_endpoint_validates_inputs_and_computes_exact_gains(client, tmp_path, settings):
    assert client.get("/screener/rs-compare/").status_code == 302
    _write_test_bundle(tmp_path)
    user = get_user_model().objects.create_user("rs-compare-viewer")
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path)

    chart = client.get("/charts/TW/data/", {"symbol": "2330", "benchmark": "IX0001"}).json()
    first, second = chart["sessions"][-30], chart["sessions"][-1]
    valid = {
        "market": "TW",
        "benchmark": "IX0001",
        "first": first,
        "second": second,
        "source_id": chart["source_id"],
    }
    resp = client.get("/screener/rs-compare/", valid)
    assert resp.status_code == 200, resp.content
    payload = resp.json()
    assert payload["status"] == "complete"
    assert payload["source_id"] == chart["source_id"]
    assert payload["benchmark"] == "IX0001"
    assert payload["known_count"] > 0
    assert payload["matches"]["2330"] is not None
    assert isinstance(payload["rs_gains"]["2330"], float)
    assert isinstance(payload["stock_changes"]["2330"], float)

    # Filtering with huge min_gain_pct filters out ordinary moves without turning unknown into False
    strict_resp = client.get("/screener/rs-compare/", {**valid, "min_gain_pct": "5000", "non_decline": "1"})
    assert strict_resp.status_code == 200
    assert strict_resp.json()["match_count"] == 0

    # Number.toString() uses exponent notation for small MCP URL thresholds.
    decimal_resp = client.get("/screener/rs-compare/", {**valid, "min_gain_pct": "0.0000001"})
    exponent_resp = client.get("/screener/rs-compare/", {**valid, "min_gain_pct": "1e-7"})
    assert decimal_resp.status_code == exponent_resp.status_code == 200
    assert decimal_resp.json() == exponent_resp.json()
    smallest_resp = client.get("/screener/rs-compare/", {**valid, "min_gain_pct": "5e-324"})
    assert smallest_resp.status_code == 200
    assert smallest_resp.json()["matches"] == payload["matches"]
    precise_resp = client.get("/screener/rs-compare/", {**valid, "min_gain_pct": "-0.0000010000000000000002"})
    assert precise_resp.status_code == 200

    # Validation / security checks
    assert client.get("/screener/rs-compare/", {**valid, "first": second}).status_code == 400
    assert client.get("/screener/rs-compare/", {**valid, "first": "bad-date"}).status_code == 400
    assert client.get("/screener/rs-compare/", {**valid, "min_gain_pct": "NaN"}).status_code == 400
    assert client.get("/screener/rs-compare/", {**valid, "min_gain_pct": "1e-325"}).status_code == 400
    assert client.get("/screener/rs-compare/", {**valid, "min_gain_pct": "1e-10000000"}).status_code == 400
    assert client.get("/screener/rs-compare/", {**valid, "min_gain_pct": "999999999999999999999"}).status_code == 400
    assert client.get("/screener/rs-compare/", {**valid, "min_gain_pct": "-101"}).status_code == 400
    assert client.get("/screener/rs-compare/", {**valid, "non_decline": "maybe"}).status_code == 400
    assert client.get("/screener/rs-compare/", {**valid, "source_id": "stale"}).status_code == 409
    assert client.get("/screener/rs-compare/?market=TW&market=US").status_code == 400
    assert client.post("/screener/rs-compare/", valid).status_code == 405


@pytest.mark.django_db
def test_screener_version_endpoint_shell_avoids_full_scan_and_overview_cache_invalidates(client, tmp_path, settings, monkeypatch):
    import os
    from daily_stock_report import web_bundle
    from daily_stock_report.webapp import screener_views

    assert client.get("/screener/version/?market=TW").status_code == 302
    bundle_path = _write_test_bundle(tmp_path)
    user = get_user_model().objects.create_user("version-viewer")
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path)

    # 1. /screener/ HTML render must NOT call full-market load_screener_overview_for_web in bundle mode.
    monkeypatch.setattr(
        screener_views,
        "load_screener_overview_for_web",
        lambda *_: pytest.fail("HTML shell render should use lightweight summary"),
    )
    page = client.get("/screener/?market=TW")
    assert page.status_code == 200
    assert 'data-version-url="/screener/version/?market=TW"' in page.content.decode()

    # 2. /screener/version/ returns minimal metadata with no-store.
    ver_resp = client.get("/screener/version/?market=TW")
    assert ver_resp.status_code == 200
    assert "no-store" in ver_resp["Cache-Control"]
    ver = ver_resp.json()
    assert ver["market"] == "TW" and ver["source_id"] == "daily-tw-web-test"
    assert "stocks" not in ver and "sectors" not in ver

    # 3. Overview cache reuses parsed result and drops duplicate sector_nodes key, then invalidates on atomic replace.
    web_bundle.clear_screener_overview_cache()
    connect_calls = []
    real_connect = web_bundle._connect_readonly

    def spy_connect(path):
        connect_calls.append(path)
        return real_connect(path)

    monkeypatch.setattr(web_bundle, "_connect_readonly", spy_connect)
    first = web_bundle.load_screener_overview(bundle_path, "TW")
    second = web_bundle.load_screener_overview(bundle_path, "TW")
    assert len(connect_calls) == 1
    assert "sector_nodes" not in first and first["sectors"]
    assert first["source_id"] == second["source_id"]

    # Atomic replace with a new inode invalidates cache immediately.
    replacement = bundle_path.parent / "replacement.sqlite3"
    replacement.write_bytes(bundle_path.read_bytes())
    os.replace(replacement, bundle_path)
    web_bundle.load_screener_overview(bundle_path, "TW")
    assert len(connect_calls) == 2


def test_validate_preset_config_accepts_minervini_mode_and_expanded_sorts():
    from daily_stock_report.webapp.api_common import ApiInputError
    from daily_stock_report.webapp.screener_presets import ALLOWED_SORTS, validate_preset_config

    for sort_by in ALLOWED_SORTS:
        cfg = validate_preset_config({"mode": "minervini", "sort_by": sort_by})
        assert cfg["mode"] == "minervini"
        assert cfg["sort_by"] == sort_by

    with pytest.raises(ApiInputError):
        validate_preset_config({"mode": "invalid_mode"})
    with pytest.raises(ApiInputError):
        validate_preset_config({"sort_by": "invalid_sort"})
