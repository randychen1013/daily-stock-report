"""The signed-in momentum workspace and prospective journal."""
from collections import Counter
from datetime import date
import json
from pathlib import Path
from statistics import mean

from django.conf import settings
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from daily_stock_report.market_data import DataSourceError
from daily_stock_report.momentum_journal import HORIZONS, PROFILES, default_profiles, validate_profile
from daily_stock_report.web_bundle import BundleSourceChangedError, load_screener_overview, resolve_bundle_path

from .api_common import require_member
from .chart_source import bundle_mode_enabled
from .models import MomentumDay, MomentumProfile
from .momentum_tracking import breadth, mark_entry_blocks, screen

LABELS = {"setup": "整理觀察池", "breakout": "今日突破股"}
CHECKS = {"price": "價位", "volume": "量比", "pr": "純個股 PR", "liquidity": "成交額",
          "contraction": "波動收縮", "universe": "股票母體", "corporate_action": "股本事件核對"}
STATES = {"first_observed": "首次觀察", "new": "新入選", "retained": "續留",
          "removed": "退出", "unknown": "資料不足"}
FIELDS = {
    "pr_min": ("純個股最低 PR", 1, 99, 1), "turnover_min": ("20 日最低日均成交額", 0, 10**12, 1),
    "volume_limit": ("量比門檻", 0.1, 20, 0.1), "distance_max": ("距前高最多 (%)", 1, 50, 1),
    "recent": ("收縮近期天數", 2, 100, 1), "prior": ("收縮前期天數", 2, 150, 1),
    "min_pct": ("最低收縮 (%)", 1, 100, 1), "cost_bps": ("估計來回成本（基點）", 0, 1000, 1),
}


def _update_status(path):
    status_file = path.with_name("daily-update-status.json")
    try:
        if status_file.is_symlink() or status_file.stat().st_size > 100_000:
            return ""
        status = json.loads(status_file.read_text())
        if not isinstance(status, dict):
            return ""
        website = status.get("website") or {}
        if not isinstance(website, dict):
            return ""
        if status.get("status") == "running":
            return "更新進行中"
        return {"published_local": "已發布快照", "unchanged_retained": "保留同一快照",
                "held_history_regression": "行情回退，保留上版", "held_older_data": "來源日期落後，保留上版",
                "held_incomplete": "來源不完整，保留上版", "held_insufficient_storage": "空間不足，保留上版", "previous_result_retained": "保留上次已發布快照"}.get(
                    website.get("status"), "")
    except (OSError, ValueError, TypeError):
        return ""


def _outcomes(records):
    output = []
    for horizon in HORIZONS:
        trials = [{"status": record.entry_block} if getattr(record, "entry_block", None)
                  else signal.get("outcomes", {}).get(str(horizon), {"status": "pending"})
                  for record in records for signal in record.signals.values()
                  if signal["state"] in {"new", "first_observed"}]
        complete = [trial for trial in trials if trial["status"] == "complete"]
        done = len(complete)
        pending = sum(trial["status"] == "pending" for trial in trials)
        relative = [row["relative_pct"] for row in complete if row["relative_pct"] is not None]
        adverse = [row["mae_pct"] for row in complete if row["mae_pct"] is not None]
        failed = [row["lost_breakout"] for row in complete if row["lost_breakout"] is not None]
        output.append((horizon, done, pending, len(trials) - done - pending,
                       mean(row["net_pct"] for row in complete) if done else None,
                       mean(relative) if relative else None,
                       mean(adverse) if adverse else None,
                       100 * sum(failed) / len(failed) if failed else None))
    return output


@require_http_methods(["GET", "POST"])
def momentum_view(request):
    user = require_member(request.user)
    market = request.GET.get("market", "TW")
    profile = request.GET.get("profile", "setup")
    if market not in ("TW", "US") or profile not in PROFILES:
        raise Http404
    selected = MomentumProfile.objects.filter(owner=user, market=market, profile=profile).first()
    rule = selected.settings if selected else default_profiles(market)[profile]
    context = {"market": market, "profile": profile, "heading": LABELS[profile], "choices": (20, 60, 252),
               "currency": "TWD" if market == "TW" else "USD", "rule": rule}
    path = overview = None
    try:
        if bundle_mode_enabled():
            path = resolve_bundle_path(settings.STOCK_REPORT_OUTPUT_DIR)
            overview = load_screener_overview(path, market)
    except DataSourceError:
        pass
    context["overview"] = overview
    context["update_status"] = _update_status(Path(path)) if path else ""

    if request.method == "POST":
        try:
            raw = {key: (float(request.POST[key]) if key == "volume_limit" else int(request.POST[key]))
                   for key in rule}
            validate_profile(market, profile, raw)
            recording = request.POST.get("recording") == "on"
            if not overview or overview["is_demo"]:
                raise ValueError("verified source unavailable")
        except (KeyError, ValueError, OverflowError):
            context["error"] = "請檢查參數和行情快照。"
        else:
            with transaction.atomic():
                current, created = MomentumProfile.objects.select_for_update().get_or_create(
                    owner=user, market=market, profile=profile,
                    defaults={"settings": raw, "effective_after": date.fromisoformat(overview["as_of"]),
                              "recording": recording},
                )
                if not created and (current.settings != raw or current.recording != recording):
                    current.settings = raw
                    current.recording = recording
                    current.revision += 1
                    current.effective_after = date.fromisoformat(overview["as_of"])
                    current.save(update_fields=("settings", "recording", "revision", "effective_after"))
            return redirect(f"{reverse('momentum')}?market={market}&profile={profile}&saved=1")

    context["fields"] = [(key, *FIELDS[key], value) for key, value in rule.items() if key in FIELDS]
    context["revision"] = selected.revision if selected else 1
    context["recording"] = selected.recording if selected else True
    context["effective_after"] = selected.effective_after if selected else None
    context["saved"] = request.GET.get("saved") == "1"
    if overview:
        context["breadth"] = breadth(overview)
        context["pending_actions"] = sum(bool(row["indicators"].get("pending_capital_event")) for row in overview["stocks"])
        try:
            rows = screen(path, overview, profile, rule)
        except (DataSourceError, BundleSourceChangedError):
            context["error"] = "新版行情準備中，暫時無法計算名單。"
        else:
            matches = sorted((row for row in rows.values() if row["state"] == "pass"),
                             key=lambda row: (-row["pr"], -row["turnover"], row["symbol"]))
            context["matches"] = matches[:150]
            context["count"] = len(matches)
            context["unknown"] = sum(row["state"] == "unknown" for row in rows.values())
            context["sector_counts"] = Counter(row["sector"] for row in matches if row["sector"]).most_common(6)
    records = list(MomentumDay.objects.filter(profile=selected)[:60]) if selected else []
    if records and not overview:
        context["timing_unavailable"] = True
    elif records:
        try:
            mark_entry_blocks(path, overview, records)
        except (DataSourceError, BundleSourceChangedError, KeyError, ValueError, TypeError):
            context["timing_unavailable"] = True
    for record in records[:15]:
        counts = Counter(row["state"] for row in record.signals.values())
        record.summary = [(label, counts[state]) for state, label in STATES.items()]
        record.entries = [
            (row["symbol"], STATES[row["state"]],
             "、".join(CHECKS[key] + ("不足" if outcome is None else "未通過")
                      for key, outcome in row["checks"].items() if outcome is not True))
            for row in record.signals.values() if row["state"] in ("removed", "unknown", "new", "first_observed")
        ][:25]
    context["records"] = records[:15]
    context["outcomes"] = [] if context.get("timing_unavailable") else _outcomes(records)
    return render(request, "webapp/momentum.html", context, status=400 if request.method == "POST" else 200)
