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
    # Serialized positive fractional volume stays eligible; exact zero volume marks entry missing.
    s[days[1]] = [days[1], 101, 101, 99, 101, 0.031674, True, "99", True]
    assert forward_path(days, days[0], s, b, 100, 99, 25)["5"]["entry_date"] == days[1]
    s[days[1]] = [days[1], 101, 101, 99, 101, 0, True, "99", True]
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


@pytest.mark.parametrize(("stamp", "expected"), [
    ("2026-12-17T05:29:59+00:00", None),
    ("2026-12-17T05:30:00+00:00", "late_capture"),
    ("2026-12-17T15:49:15+08:00", "late_capture"),
])
def test_entry_requires_confirmation_strictly_before_next_close(stamp, expected):
    from datetime import datetime
    from daily_stock_report.momentum_journal import entry_block

    sessions = ["2026-12-16", "2026-12-17"]
    closes = {sessions[1]: "2026-12-17T13:30:00+08:00"}
    confirmed = datetime.fromisoformat(stamp)
    assert entry_block(sessions, closes, sessions[0], confirmed) == expected
    assert entry_block(sessions, closes, sessions[1], confirmed) is None
    for value in (None, "invalid", "2026-12-17T13:30:00"):
        assert entry_block(sessions, {sessions[1]: value}, sessions[0], confirmed) == "unverified_entry"
    assert entry_block(["2026-12-23", "2026-12-24"], {"2026-12-24": "2026-12-24T13:00:00-05:00"},
                       "2026-12-23", datetime.fromisoformat("2026-12-24T18:01:00+00:00")) == "late_capture"


@pytest.mark.django_db
def test_mature_and_late_signals_survive_replay_and_history_stays_visible(client, tmp_path, settings):
    import json
    import sqlite3
    from datetime import datetime
    from django.contrib.auth import get_user_model
    from daily_stock_report.momentum_journal import default_profiles
    from daily_stock_report.webapp.models import MomentumDay, MomentumProfile
    from daily_stock_report.webapp.momentum_tracking import capture_market
    from tests.test_screener_web import _write_test_bundle

    pack = _write_test_bundle(tmp_path)
    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    settings.STOCK_REPORT_OUTPUT_DIR = tmp_path
    with sqlite3.connect(pack) as db:
        meta = dict(db.execute("SELECT key, value FROM meta"))
    sessions = json.loads(meta["sessions_TW"])
    closes = json.loads(meta["session_closes_TW"])
    owner = get_user_model().objects.create_user("prospective")
    profile = MomentumProfile.objects.create(owner=owner, market="TW", profile="breakout",
                                             settings=default_profiles("TW")["breakout"])
    def observation(index, offset):
        return MomentumDay.objects.create(
            profile=profile, revision=1, as_of=date.fromisoformat(sessions[index]),
            confirmed_at=datetime.fromisoformat(closes[sessions[index+1]]) + timedelta(seconds=offset),
            snapshot_id="historical", settings=profile.settings, coverage_gap=True,
            signals={"2330": {"symbol": "2330", "state": "new", "close": 100, "prior_high": 99, "checks": {}}},
        )

    valid, late = observation(-24, -1), observation(-23, 1)
    client.force_login(owner)
    url = "/momentum/?market=TW&profile=breakout"
    page = client.get(url)
    assert "未能在進場收盤前確認" in page.content.decode()
    assert all(row[1:4] == (0, 1, 1) for row in page.context["outcomes"])
    assert not MomentumDay.objects.get(pk=late.pk).evaluated
    assert capture_market(pack, "TW") == 2
    assert capture_market(pack, "TW") == 0
    for record, status in ((valid, "complete"), (late, "late_capture")):
        record.refresh_from_db()
        assert record.evaluated and record.signals["2330"]["state"] == "new"
        outcomes = record.signals["2330"]["outcomes"]
        assert set(outcomes) == {"5", "10", "20"}
        assert all(o["status"] == status for o in outcomes.values())
        if status == "complete":
            assert [outcomes[str(h)]["exit_date"] for h in (5, 10, 20)] == [sessions[-23+h] for h in (5, 10, 20)]
        else:
            assert all("net_pct" not in o for o in outcomes.values())
    page = client.get(url)
    assert all(row[1] == 1 and row[3] == 1 for row in page.context["outcomes"])


@pytest.mark.django_db
def test_paused_profile_resumes_only_on_a_later_session_without_backfill(client, tmp_path, settings, monkeypatch):
    from django.contrib.auth import get_user_model
    from daily_stock_report.webapp.models import MomentumProfile
    from daily_stock_report.webapp.momentum_tracking import capture_market
    from tests import test_screener_web as fixtures

    settings.DEBUG = True
    settings.STOCK_REPORT_SOURCE = "verification-daily"
    user = get_user_model().objects.create_user("resume")
    client.force_login(user)
    original = fixtures._sessions

    def next_bundle(n):
        folder = tmp_path / str(n)
        settings.STOCK_REPORT_OUTPUT_DIR = folder
        monkeypatch.setattr(fixtures, "_sessions", lambda start, count: original(start, count+n))
        return fixtures._write_test_bundle(folder)

    first = next_bundle(0)
    assert capture_market(first, "US") == 2
    profile = MomentumProfile.objects.get(owner=user, market="US", profile="setup")
    url = "/momentum/?market=US&profile=setup"
    patch = {**profile.settings, "pr_min": 82}
    assert client.post(url, patch).status_code == 302
    second = next_bundle(1)
    assert capture_market(second, "US") == 1
    assert profile.momentumday_set.count() == 1
    assert client.post(url, {**patch, "recording": "on"}).status_code == 302
    assert capture_market(second, "US") == 0
    assert capture_market(next_bundle(2), "US") == 2
    latest, oldest = list(profile.momentumday_set.all())
    assert (latest.revision, latest.settings["pr_min"], latest.coverage_gap) == (3, 82, True)
    assert (oldest.revision, oldest.settings["pr_min"]) == (1, 70)


@pytest.mark.django_db(transaction=True)
def test_legacy_observations_confirmed_at_migration_without_rewriting_original_list():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from django.utils import timezone

    old = [("stock_web", "0009_momentumprofile_momentumday_and_more")]
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    executor.migrate(old)
    try:
        apps = executor.loader.project_state(old).apps
        owner = apps.get_model("auth", "User").objects.create(username="legacy")
        profile = apps.get_model("stock_web", "MomentumProfile").objects.create(
            owner=owner, profile="setup", market="TW", settings={"pr_min": 70})
        day = apps.get_model("stock_web", "MomentumDay").objects.create(
            profile=profile, as_of=date(2026, 12, 16), revision=1, snapshot_id="launch", coverage_gap=True,
            signals={"2330": {"state": "new"}}, settings=profile.settings)
        before = timezone.now()
    finally:
        MigrationExecutor(connection).migrate(latest)
    from daily_stock_report.webapp.models import MomentumDay
    migrated = MomentumDay.objects.get(pk=day.pk)
    assert before <= migrated.confirmed_at <= timezone.now()
    assert (migrated.signals, migrated.profile_id, migrated.settings, migrated.snapshot_id) == (
        day.signals, profile.pk, day.settings, day.snapshot_id)
