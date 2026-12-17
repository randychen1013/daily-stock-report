"""Acceptance 9–12 for the two independent daily momentum filters."""
from datetime import date, timedelta
from fractions import Fraction
import math
import sqlite3

import pytest
from django.contrib.auth import get_user_model

from daily_stock_report.technical_indicators import compute_daily_indicators
from tests.test_screener_web import _write_test_bundle


PARAMS = dict(metric="range", recent=2, prior=2, gap=0, offset=1, min_pct=30)
DAYS = [date(2026, 1, 1) + timedelta(days=i) for i in range(7)]
PRICES = dict.fromkeys(DAYS, Fraction(100))


def test_high_spans_respect_exact_ties_gaps_zero_volume_and_listing():
    prices = PRICES.copy()
    prices[DAYS[-1]] += Fraction(1, 10**12)
    out = compute_daily_indicators(DAYS, prices, {})
    assert (out["close_high_span"], out["close_valid_span"]) == (7, 7)
    prices[DAYS[-4]] = prices[DAYS[-1]]
    out = compute_daily_indicators(DAYS, prices, {})
    assert (out["close_high_span"], out["close_valid_span"]) == (3, 7)
    del prices[DAYS[-5]]
    assert compute_daily_indicators(DAYS, prices, {})["close_valid_span"] == 4
    assert compute_daily_indicators(DAYS, prices, {}, listed_on=DAYS[-2])["close_high_span"] == 2
    raw = {DAYS[-2].isoformat(): (100, 101, 99, 100, 0)}
    assert compute_daily_indicators(DAYS, prices, raw)["close_valid_span"] == 1
    del prices[DAYS[-1]]
    assert compute_daily_indicators(DAYS, prices, {})["close_high_span"] == 0
    assert compute_daily_indicators([], {}, {})["close_valid_span"] == 0


def test_fixed_breakouts_and_custom_spans_agree_for_traded_and_zero_bars():
    days = [DAYS[0] + timedelta(days=i) for i in range(260)]
    prices = {d: Fraction(i + 1) for i, d in enumerate(days)}
    raw = {days[-22].isoformat(): (200, 201, 199, 200, 0)}
    out = compute_daily_indicators(days, prices, raw)
    assert out["close_valid_span"] == out["close_high_span"] == 21
    assert out["breakout_20"] is True
    assert out["breakout_60"] is out["breakout_252"] is None


def test_window_offsets_gap_exact_threshold_missing_and_zero_baseline():
    from daily_stock_report.momentum import Contraction, daily_volatility
    raw = {d.isoformat(): (100, 100 + width, 100, 100, 10)
           for d, width in zip(DAYS, (4, 10, 10, 65, 6, 8, 100))}
    del raw[DAYS[3].isoformat()]  # gap is outside both windows
    ranges, returns = daily_volatility(DAYS, PRICES, raw)
    assert len(ranges) == len(returns) == 7
    rule = Contraction(**(PARAMS | {"gap": 1}))
    assert rule.compare(ranges) == (True, 10.0, 7.0, 30.0)
    assert Contraction(**(PARAMS | {"gap": 1, "min_pct": 31})).compare(ranges)[0] is False
    assert Contraction(**PARAMS).compare(ranges) is None
    assert rule.compare(ranges[-5:]) is None
    assert rule.compare([0] * 7) is None
    assert rule.compare([2, 1, 1, None, 0, 0, 0])[0] is True
    assert Contraction(**(PARAMS | {"offset": 0})).compare([2, 2, 10, 10, 6, 8, 100])[0] is False
    raw[DAYS[-2].isoformat()] = (100, 102, 99, 100, 0)
    ranges, returns = daily_volatility(DAYS, PRICES, raw)
    assert rule.compare(ranges) is None
    assert returns[-2:] == [None, None]
    assert daily_volatility(DAYS, PRICES, {}, listed_on=DAYS[-2])[1][-2:] == [None, 0]


def test_log_return_sample_deviation_uses_adjusted_closes_and_previous_day():
    from daily_stock_report.momentum import Contraction, daily_volatility
    prices = dict(zip(DAYS, map(Fraction, [50, 100, 200, 100, 100, 100, 105])))
    ranges, returns = daily_volatility(DAYS, prices, {})
    assert ranges == [None] * 7 and returns[0] is None
    rule = Contraction(**(PARAMS | {"metric": "log_std", "min_pct": 100}))
    matched, prior, recent, reduction = rule.compare(returns)
    assert matched and prior == pytest.approx(math.log(2) * 100 * math.sqrt(2))
    assert (recent, reduction) == (0, 100)
    del prices[DAYS[1]]
    assert rule.compare(daily_volatility(DAYS, prices, {})[1]) is None
    assert rule.compare([0, 0, 1, 1, 2, 2, 0]) is None
    assert rule.compare([0, 0, -10, 10, -7, 7, 0])[0] is False


@pytest.mark.django_db
def test_contraction_endpoint_is_private_snapshot_bound_and_isolated(client, tmp_path, settings):
    url = "/screener/contraction/"
    assert client.get(url).status_code == 302
    client.force_login(get_user_model().objects.create_user("momentum"), backend="django.contrib.auth.backends.ModelBackend")
    assert client.post(url).status_code == 405
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path)
    q = dict(PARAMS, market="TW", source_id="daily-tw-web-test")
    assert client.get(url, q).status_code == 503
    path = _write_test_bundle(tmp_path)
    for patch in ({"market": "XX"}, {"extra": 1}, {"recent": 1}, {"gap": -1}, {"offset": 252},
                  {"metric": "bad"}, {"min_pct": 0}, {"min_pct": 101}, {"prior": "2.5"},
                  {"source_id": ""}, {"gap": [0, 1]}):
        assert client.get(url, q | patch).status_code == 400
    assert client.get(url, q | {"source_id": "old"}).status_code == 409
    assert client.get(url, {"market": "US"}).status_code == 400
    overview = client.get("/screener/data/?market=TW").json()
    assert overview["stocks"][0]["indicators"]["close_high_span"] == 320
    assert "ranges_json" not in str(overview)
    empty = client.get(url, q).json()
    assert empty["known_count"] == 0 and empty["matches"] == {}
    for market in ("TW", "US"):
        resp = client.get(url, q | {"market": market, "metric": "log_std", "min_pct": 1, "gap": 100})
        assert resp.status_code == 200 and "no-store" in resp["Cache-Control"]
        result = resp.json()
        assert result["market"] == market and result["source_id"] == q["source_id"]
        assert result["known_count"] == len(result["matches"]) == 7
        assert result["prior_dates"][1] < result["recent_dates"][0] < result["recent_dates"][1]
        assert result["recent_dates"][1] < overview["as_of"]
    with sqlite3.connect(path) as db:
        db.execute("UPDATE volatility SET ranges_json = ? WHERE symbol='2330'", ("[0]",))
        db.execute("UPDATE volatility SET ranges_json = ? WHERE symbol='2344'", ("invalid",))
    assert client.get(url, q).json()["known_count"] == 0
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE volatility")
    assert client.get(url, q).status_code == 503
    assert client.get("/screener/data/?market=TW").status_code == 200


@pytest.mark.django_db
def test_momentum_presets_and_demo(client):
    client.force_login(get_user_model().objects.create_user("momentum-owner"), backend="django.contrib.auth.backends.ModelBackend")
    cfg = {"high_days": 37, "contraction": PARAMS}
    url = "/api/v1/screener/presets/"
    data = {"market": "ALL", "name": "Setup", "config": cfg, "is_default": False}
    resp = client.post(url, data, content_type="application/json")
    assert resp.status_code == 201
    saved = resp.json()["preset"]["config"]
    assert saved["high_days"] == 37 and saved["contraction"] == PARAMS
    for patch in ({"high_days": True}, {"high_days": 1001}, {"high_days": 1.5}, {"contraction": {}},
                  {"contraction": PARAMS | {"gap": False}}, {"contraction": PARAMS | {"other": 4}},
                  {"contraction": PARAMS | {"recent": 250}}, {"contraction": PARAMS | {"min_pct": 0}}):
        assert client.post(url, data | {"config": patch}, content_type="application/json").status_code == 400
    source = client.get("/screener/data/?market=US").json()
    result = client.get("/screener/contraction/", dict(PARAMS, market="US", source_id=source["source_id"]))
    assert result.status_code == 200
    assert result.json()["known_count"] > 0
    html = client.get("/screener/").content.decode()
    assert "收盤創近" in html and "波動收縮" in html
    assert html.count("63 日內 RS 創年高") >= 2


def test_high_spans_match_reference_for_every_lookback_and_cap():
    days = [DAYS[0] + timedelta(days=i) for i in range(1005)]
    prices = {d: Fraction(i + 1) for i, d in enumerate(days)}
    from daily_stock_report.momentum import close_spans
    assert close_spans(days, prices, {}) == (1000, 1000)
    prices[days[-39]] = prices[days[-1]]
    del prices[days[-311]]
    valid, high = close_spans(days, prices, {})
    for k in range(2, 1001):
        window = days[-k:]
        expected = None if not all(day in prices for day in window) else prices[days[-1]] > max(prices[d] for d in window[:-1])
        assert (high >= k if valid >= k else None) is expected


@pytest.mark.parametrize("metric", ["range", "log_std"])
def test_longest_volatility_window_preserves_the_first_return_and_matches_reference(metric):
    from statistics import mean, stdev
    from daily_stock_report.momentum import Contraction, daily_volatility, SCALE
    days = [DAYS[0] + timedelta(days=i) for i in range(253)]
    prices = {d: Fraction(100 + i % 4) for i, d in enumerate(days)}
    raw = {d.isoformat(): (100, 100 + i % 5, 99, 100, None) for i, d in enumerate(days)}
    ranges, returns = daily_volatility(days, prices, raw)
    assert len(ranges) == len(returns) == 252
    assert returns[0] == round(100 * SCALE * math.log(1.01))
    rule = Contraction(metric, 5, 240, 5, 2, 30)
    values, measure = (ranges, mean) if metric == "range" else (returns, stdev)
    _, before, after, _ = rule.compare(values)
    assert before == pytest.approx(measure(values[:240]) / SCALE)
    assert after == pytest.approx(measure(values[-7:-2]) / SCALE)
    other = Contraction(metric, 2, 2, 0, 0, 30)
    assert other.compare([0, 10, 0, 7])[0] is True
    assert other.compare([0, 10, 0, 8])[0] is False


def test_true_range_gaps_adjustment_and_missing_previous_close():
    from daily_stock_report.momentum import daily_price_windows, Contraction, SCALE
    raw = {d.isoformat(): (50, 51, 49, 50, 10) for d in DAYS}
    prices = PRICES | {DAYS[0]: Fraction(90)}
    tr, bounds = daily_price_windows(DAYS, prices, raw)
    assert tr == [None, 12 * SCALE] + [4 * SCALE] * 5
    assert bounds[1] == ["102", "98"]
    rule = Contraction("true_range", 2, 2, 0, 0, 30)
    assert rule.compare([10, 10, 6, 8])[0]
    assert rule.compare([10, 10, -1, 8]) is None
    raw[DAYS[1].isoformat()] = (50, 51, 49, 50, 0)
    del raw[DAYS[4].isoformat()]
    tr, bounds = daily_price_windows(DAYS, prices, raw, DAYS[1])
    assert tr[:3] == [None] * 3 and bounds[:2] == [None, None]
    assert bounds[4] is None and tr[4] is None and tr[5] == 4 * SCALE
    days = [DAYS[0] + timedelta(days=i) for i in range(253)]
    prices = dict.fromkeys(days, Fraction(100))
    raw = {day.isoformat(): (100, 101, 99, 100, 1) for day in days}
    assert daily_price_windows(days, prices, raw)[0] == [2 * SCALE] * 252


def test_width_inclusive_exact_adjusted_extremes_skip_and_bad_bars():
    from daily_stock_report.momentum import RangeLimit
    dates = [day.isoformat() for day in DAYS]
    values = [None] * 4 + [["105", "102"], ["103", "100"], ["250", "100"]]
    rule = RangeLimit(days=2, offset=1, max_pct=5)
    result = rule.screen(dates, [("A", values), ("B", values[:4] + [None] + values[5:]),
                                ("C", values[:-1]), ("D", [None] * 4 + [["0", "0"]] * 3)])
    assert result["known_count"] == 1 and result["matches"] == {"A": {"width": 5}}
    assert result["recent_dates"] == dates[-3:-1]
    assert not RangeLimit(2, 0, 5).screen(dates, [("A", values)])["matches"]
    values[4][0] = "1050000000001/10000000000"
    assert not rule.screen(dates, [("A", values)])["matches"]
    assert rule.screen(dates[:2], [("A", values)])["known_count"] == 0
    for bad in [(1,0,5), (2,-1,5), (252,1,5), (2,0,0), (2,0,101), (2,False,5)]:
        with pytest.raises(ValueError):
            RangeLimit(*bad)


@pytest.mark.django_db
def test_width_and_true_range_presets_demo_bundle_and_legacy(client, tmp_path, settings):
    import json
    url = "/screener/contraction/"
    limit = dict(days=5, offset=1, max_pct=5)
    tr = PARAMS | {"metric": "true_range"}
    assert client.get(url, dict(metric="width", **limit)).status_code == 302
    client.force_login(get_user_model().objects.create_user("width"), backend="django.contrib.auth.backends.ModelBackend")
    cfg = {"contraction": tr, "range_limit": limit}
    data = {"market": "ALL", "name": "Width", "config": cfg, "is_default": False}
    presets = "/api/v1/screener/presets/"
    saved = client.post(presets, data, content_type="application/json").json()["preset"]["config"]
    assert saved["range_limit"] == limit and saved["contraction"] == tr
    for bad in ({"days": True}, {"offset": -1}, {"max_pct": 0}, {"other": 1}):
        assert client.post(presets, data | {"config": {"range_limit": limit | bad}}, content_type="application/json").status_code == 400
    source = client.get("/screener/data/?market=US").json()["source_id"]
    for rule in (dict(metric="width", **limit), tr):
        assert client.get(url, dict(rule, market="US", source_id=source)).json()["known_count"] > 0
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.STOCK_REPORT_OUTPUT_DIR = str(tmp_path)
    path = _write_test_bundle(tmp_path)
    common = dict(market="TW", source_id="daily-tw-web-test")
    q = dict(common, metric="width", **limit)
    for patch in ({"days": 1}, {"offset": [0, 1]}, {"days": 252}, {"max_pct": "1.1"}, {"gap": 1}):
        assert client.get(url, q | patch).status_code == 400
    assert client.get(url, q | {"source_id": "old"}).status_code == 409
    assert client.get(url, q).json()["known_count"] == 0
    with sqlite3.connect(path) as db:
        db.execute("UPDATE volatility SET bounds_json=?, true_ranges_json=? WHERE symbol='2330'",
                   (json.dumps([["105", "100"]] * 252), json.dumps([10] * 249 + [7, 7, 99])))
        db.execute("UPDATE volatility SET bounds_json='bad' WHERE symbol='2344'")
    assert client.get(url, q).json()["matches"] == {"2330": {"width": 5}}
    assert client.get(url, common | tr).json()["matches"]["2330"]["reduction"] == 30
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE volatility DROP COLUMN bounds_json")
    assert client.get(url, q).status_code == 503
    assert client.get(url, common | PARAMS).status_code == 200
