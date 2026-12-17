"""Prospective momentum lists and reproducible day-to-day transitions."""
from collections import Counter
from datetime import date, timedelta

import pytest


def test_profile_checks_and_transition_reasons():
    from daily_stock_report.momentum_journal import default_profiles, evaluate, changes
    config = default_profiles("US")
    row = {"symbol": "AAA", "kind": "common_stock", "close": 100, "equity_sample_pr": 85,
           "indicators": {"close_valid_span": 100, "close_prior_high_60": 102, "close_vs_prior_high_pct_60": -1.960784,
                          "breakout_60": False, "atr14_pct": 2, "volume_ratio20": .7,
                          "avg_turnover20": 5_000_000}}
    evidence = {"prior": 4, "recent": 2.5, "reduction": 37.5}
    setup = evaluate(row, "setup", config["setup"], evidence)
    assert setup["state"] == "pass" and setup["pr_scope"] == "sample"
    assert setup["distance_pct"] == pytest.approx(-1.96, abs=.01)
    assert evaluate(row, "breakout", config["breakout"])["state"] == "fail"
    row["indicators"]["close_valid_span"] = 0
    unknown = evaluate(row, "setup", config["setup"], evidence)
    assert unknown["state"] == "unknown"
    out = changes({"AAA": setup, "BBB": setup}, {"AAA": unknown, "CCC": setup}, contiguous=True)
    assert Counter(e["state"] for e in out.values()) == {"new": 1, "unknown": 2}
    assert changes({}, {"CCC": setup}, contiguous=False)["CCC"]["state"] == "first_observed"
    assert changes({"CCC": unknown}, {"CCC": setup}, contiguous=True)["CCC"]["state"] == "first_observed"


def test_forward_uses_next_session_exit_and_costs_and_preserves_missing_outcomes():
    from daily_stock_report.momentum_journal import forward_path
    days = [(date(2026, 1, 1) + timedelta(days=n)).isoformat() for n in range(25)]
    def bar(close, low):
        return [None, close, close, low, close, 50, True, str(low), True]
    b = {day: bar(100, 99) for day in days}
    s = {day: bar(100 + n, 98 + n) for n, day in enumerate(days)}
    result = forward_path(days, days[0], s, b, 100, 99, 25)
    assert result["5"]["entry_date"] == days[1]
    assert result["5"]["exit_date"] == days[6]
    assert result["5"]["net_pct"] == pytest.approx((106 / 101 - 1) * 100 - .25, abs=1e-5)
    assert result["5"]["mae_pct"] < 0
    assert forward_path(days[:6], days[0], s, b, 100, 99, 25)["5"]["status"] == "pending"
    del s[days[1]]
    assert forward_path(days, days[0], s, b, 100, 99, 25)["5"]["status"] == "missing_entry"


@pytest.mark.django_db
def test_capture_is_owner_version_and_session_bound(client, tmp_path, settings):
    import sqlite3

    from django.contrib.auth import get_user_model
    from daily_stock_report.webapp.models import MomentumDay, MomentumProfile
    from daily_stock_report.webapp.momentum_tracking import capture_market
    from tests.test_screener_web import _write_test_bundle

    pack = _write_test_bundle(tmp_path)
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.STOCK_REPORT_OUTPUT_DIR = tmp_path
    first = get_user_model().objects.create_user("journal-owner")
    second = get_user_model().objects.create_user("journal-friend")
    assert client.get("/momentum/").status_code == 302
    client.force_login(first)
    assert client.get("/").url == "/momentum/"
    assert client.get("/momentum/?market=bad").status_code == 404
    assert capture_market(pack, "TW") == 4
    assert capture_market(pack, "TW") == 0
    selected = MomentumProfile.objects.get(owner=first, market="TW", profile="setup")
    assert selected.momentumday_set.count() == 1
    assert client.get("/momentum/").status_code == 200
    patch = {**selected.settings, "pr_min": 75, "recording": "on"}
    assert client.post("/momentum/", patch | {"volume_limit": "inf"}).status_code == 400
    assert client.post("/momentum/", patch).status_code == 302
    selected.refresh_from_db()
    assert selected.revision == 2
    assert capture_market(pack, "TW") == 0
    assert list(selected.momentumday_set.values_list("revision", flat=True)) == [1]
    assert selected.momentumday_set.first().settings["pr_min"] == 70
    client.force_login(second)
    page = client.get("/momentum/")
    assert page.context["revision"] == 1
    assert page.context["rule"]["pr_min"] == 70
    assert all(row.profile.owner == second for row in page.context["records"])
    with sqlite3.connect(pack) as con:
        con.execute("UPDATE meta SET value='stale' WHERE key='indicator_version'")
    assert capture_market(pack, "TW") == 0
    assert MomentumDay.objects.count() == 4
