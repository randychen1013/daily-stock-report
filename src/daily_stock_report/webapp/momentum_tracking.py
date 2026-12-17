"""Owner-scoped capture of published momentum candidates and later outcomes."""
from datetime import date
import json

from django.contrib.auth import get_user_model
from django.db import transaction

from daily_stock_report.market_data import DataSourceError
from daily_stock_report.momentum import Contraction
from daily_stock_report.momentum_journal import HORIZONS, PROFILES, changes, default_profiles, entry_block, evaluate, forward_path
from daily_stock_report.technical_indicators import INDICATOR_VERSION
from daily_stock_report.verification import PURE_EQUITY_KINDS
from daily_stock_report.web_bundle import (
    BundleSourceChangedError, _connect_readonly, _load_meta, load_bundle_contraction, load_screener_overview,
)

from .models import MomentumDay, MomentumProfile


def screen(path, overview, profile, rule):
    if overview["indicator_version"] != INDICATOR_VERSION:
        raise DataSourceError("data_unavailable", "新版行情尚未發布。")
    contraction = {"matches": {}, "known_symbols": set()}
    if profile == "setup":
        config = Contraction("range", rule["recent"], rule["prior"], 0, 0, rule["min_pct"])
        contraction = load_bundle_contraction(
            path, overview["market"], config, overview["source_id"], include_known_symbols=True,
        )
    return {
        row["symbol"]: evaluate(row, profile, rule, contraction["matches"].get(row["symbol"]),
                                contraction_known=row["symbol"] in contraction["known_symbols"])
        for row in overview["stocks"] if row["kind"] in PURE_EQUITY_KINDS
    }


def breadth(overview):
    rows = [row["indicators"] for row in overview["stocks"] if row["kind"] in PURE_EQUITY_KINDS]
    return [
        (label, sum(row.get(key) is True for row in rows), sum(row.get(key) is not None for row in rows))
        for key, label in (("breakout_20", "20 日收盤新高"), ("breakout_252", "252 日收盤新高"),
                           ("price_above_sma50", "收盤站上 50 日均線"))
    ]


def _observe_day(profile, overview, sessions, rows):
    today = date.fromisoformat(overview["as_of"])
    if (profile.effective_after and today <= profile.effective_after) or MomentumDay.objects.filter(
        profile=profile, as_of__gte=today, revision=profile.revision,
    ).exists():
        return False
    previous = MomentumDay.objects.filter(profile=profile, revision=profile.revision).first()
    contiguous = bool(previous and len(sessions) > 1 and previous.as_of.isoformat() == sessions[-2])
    before = {symbol: entry for symbol, entry in (previous.signals if previous else {}).items()
              if entry["state"] in {"new", "retained", "first_observed", "unknown"}}
    signals = changes(before, rows, contiguous=contiguous)
    _, created = MomentumDay.objects.get_or_create(
        profile=profile, revision=profile.revision, as_of=today,
        defaults={"snapshot_id": overview["source_id"], "signals": signals, "settings": profile.settings,
                  "coverage_gap": not contiguous,
                  "evaluated": not any(r["state"] in {"new", "first_observed"} for r in signals.values())},
    )
    return created


def mark_entry_blocks(path, overview, records):
    """Check the visible snapshot without writing to a member's journal on GET."""
    conn = _connect_readonly(path)
    try:
        meta = _load_meta(conn)
        if meta.get("snapshot_id") != overview["source_id"]:
            raise BundleSourceChangedError("Publication changed during entry check.")
        market = overview["market"]
        sessions = json.loads(meta[f"sessions_{market}"])
        closes = json.loads(meta.get(f"session_closes_{market}", "{}"))
        for record in records:
            block = entry_block(sessions, closes, record.as_of.isoformat(), record.confirmed_at)
            # Let persisted results stand once the signal has rolled out of the calendar.
            record.entry_block = None if block == "outside_coverage" else block
    finally:
        conn.close()


def capture_market(path, market):
    """Capture a verified published version once and update mature forward observations."""
    overview = load_screener_overview(path, market)
    if overview["is_demo"] or overview["indicator_version"] != INDICATOR_VERSION:
        return 0
    conn = _connect_readonly(path)
    try:
        meta = _load_meta(conn)
        if meta["snapshot_id"] != overview["source_id"]:
            raise BundleSourceChangedError("Publication changed during journal capture.")
        sessions = json.loads(meta[f"sessions_{market}"])
        profiles = []
        for owner_id in get_user_model().objects.filter(is_active=True).values_list("pk", flat=True):
            for name in PROFILES:
                selected, _ = MomentumProfile.objects.get_or_create(
                    owner_id=owner_id, market=market, profile=name,
                    defaults={"settings": default_profiles(market)[name]},
                )
                if selected.recording:
                    profiles.append(selected)
        cached = {}
        for profile in profiles:
            key = profile.profile, json.dumps(profile.settings, sort_keys=True)
            if key not in cached:
                cached[key] = screen(path, overview, profile.profile, profile.settings)
        stored = 0
        for profile in profiles:
            with transaction.atomic():
                current = MomentumProfile.objects.select_for_update().get(pk=profile.pk)
                if current.recording and current.revision == profile.revision:
                    stored += _observe_day(current, overview, sessions, cached[
                        profile.profile, json.dumps(profile.settings, sort_keys=True),
                    ])
        pending_actions = {row["symbol"]: row["indicators"]["pending_capital_event"]
                           for row in overview["stocks"] if row["indicators"].get("pending_capital_event")}
        closes = json.loads(meta.get(f"session_closes_{market}", "{}"))
        _update_forward_paths(conn, market, overview["benchmark"], sessions, pending_actions, closes)
        return stored
    finally:
        conn.close()


def _update_forward_paths(conn, market, benchmark, sessions, pending_actions, closes):
    open_days = MomentumDay.objects.filter(profile__market=market, evaluated=False, as_of__lt=sessions[-1]).select_related("profile")
    latest_listings = dict(conn.execute("SELECT symbol, listed_on FROM stocks WHERE market=?", (market,)))
    cached = {}

    def candles(symbol):
        if symbol not in cached:
            row = conn.execute("SELECT series_json FROM candles WHERE market=? AND symbol=?", (market, symbol)).fetchone()
            cached[symbol] = {b[0]: b for b in json.loads(row[0])} if row else {}
        return cached[symbol]

    benchmark_bars = candles(benchmark)
    for record in open_days.iterator():
        done = True
        signal_day = record.as_of.isoformat()
        blocked = entry_block(sessions, closes, signal_day, record.confirmed_at)
        for symbol, entry in record.signals.items():
            if entry["state"] not in {"new", "first_observed"}:
                continue
            if blocked and blocked != "outside_coverage":
                entry["outcomes"] = {str(h): {"status": blocked} for h in HORIZONS}
                continue
            obs = entry.setdefault("outcomes", {})
            listed = latest_listings.get(symbol)
            available = candles(symbol) if listed is None or listed <= signal_day else {}
            measurements = forward_path(
                sessions, signal_day, available, benchmark_bars, entry["close"],
                entry["prior_high"] if record.profile.profile == "breakout" else None,
                record.settings["cost_bps"],
            )
            event = pending_actions.get(symbol)
            for horizon, val in measurements.items():
                if event and signal_day < event <= val.get("exit_date", ""):
                    val = {"status": "unreconciled_capital_event"}
                if horizon not in obs or obs[horizon]["status"] == "pending":
                    obs[horizon] = val
            done &= all(item["status"] != "pending" for item in obs.values())
        record.evaluated = done
        record.save(update_fields=("signals", "evaluated"))
