"""Session-protected, read-only quick screener views for TW + US markets and fine sectors."""

from datetime import date
from fractions import Fraction
import math
from urllib.parse import urlencode
import re

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_GET

from daily_stock_report.market_data import DataSourceError
from daily_stock_report.momentum import Contraction, RangeLimit

from .chart_source import (
    ChartSelectionError,
    bundle_mode_enabled,
    load_contraction_for_web,
    load_screener_overview_for_web,
    load_screener_shell_for_web,
    load_screener_version_for_web,
)
from daily_stock_report.web_bundle import (
    BundleSourceChangedError,
    load_bundle_rs_comparison,
    load_bundle_swing_comparison,
    resolve_bundle_path,
)
from daily_stock_report.swings import SwingConfigurationError


@login_not_required
@require_GET
def healthz(request):
    """Minimal liveness probe without credentials or market data."""
    return JsonResponse({"status": "ok"})


@require_GET
def home_redirect(request):
    """Open the daily momentum workspace from the signed-in homepage."""
    return redirect("momentum")


@require_GET
def screener_view(request):
    market = (request.GET.get("market") or "TW").upper()
    if market not in ("TW", "US"):
        raise Http404
    try:
        overview = load_screener_shell_for_web(market)
    except DataSourceError:
        return render(request, "webapp/chart_error.html", status=503)
    except ChartSelectionError:
        return render(request, "webapp/chart_error.html", status=400)

    initial_symbol = request.GET.get("symbol") or overview.get("initial_symbol") or ""
    initial_sector = request.GET.get("sector") or ""
    return render(
        request,
        "webapp/screener.html",
        {
            "market": market,
            "draft_scope": salted_hmac("screener-draft-v2", request.user.pk).hexdigest(),
            "overview": overview,
            "overview_url": reverse("screener-data") + "?" + urlencode({"market": market}),
            "version_url": reverse("screener-version") + "?" + urlencode({"market": market}),
            "chart_base_url": reverse("chart-data", args=[market]),
            "rs_compare_url": reverse("screener-rs-compare"),
            "presets_url": reverse("api-screener-presets"),
            "watchlists_url": reverse("api-watchlists"),
            "initial_symbol": initial_symbol,
            "initial_sector": initial_sector,
        },
    )


@require_GET
def screener_version(request):
    """Lightweight version probe for browser background refresh without full-market scan."""
    market = (request.GET.get("market") or "TW").upper()
    if market not in ("TW", "US"):
        raise Http404
    try:
        version = load_screener_version_for_web(market)
    except DataSourceError:
        return JsonResponse({"error": "data_unavailable", "message": "目前資料尚未就緒。"}, status=503)
    except ChartSelectionError:
        return JsonResponse({"error": "invalid_selection", "message": "請選擇目前市場。"}, status=400)
    return JsonResponse(version, json_dumps_params={"ensure_ascii": False})


@require_GET
def screener_data(request):
    market = (request.GET.get("market") or "TW").upper()
    if market not in ("TW", "US"):
        raise Http404
    try:
        overview = load_screener_overview_for_web(market)
    except DataSourceError:
        return JsonResponse({"error": "data_unavailable", "message": "目前資料尚未就緒。"}, status=503)
    except ChartSelectionError:
        return JsonResponse({"error": "invalid_selection", "message": "請選擇目前市場。"}, status=400)
    return JsonResponse(overview, json_dumps_params={"ensure_ascii": False})


@require_GET
def sector_statistics(request):
    """Rank sector strength at each hierarchy level using the shared daily result."""
    market = (request.GET.get("market") or "TW").upper()
    level = request.GET.get("level") or "small"
    if market not in ("TW", "US") or level not in ("major", "middle", "small"):
        raise Http404
    try:
        overview = load_screener_overview_for_web(market)
    except DataSourceError:
        return render(request, "webapp/chart_error.html", status=503)
    except ChartSelectionError:
        return render(request, "webapp/chart_error.html", status=400)
    rows = []
    for original in overview.get("sectors", []):
        if original.get("level", "small") != level:
            continue
        row = dict(original)
        active = row.get("active_count", 0)
        ratio = row.get("strong_ratio")
        if ratio is None and active:
            ratio = row.get("strong_count", 0) / active
        row["strong_percent"] = None if ratio is None else ratio * 100
        row["eligible"] = active >= 5
        rows.append(row)
    rows.sort(key=lambda row: (not row["eligible"], row.get("rank") or 999999, -(row.get("composite_score") or 0), row.get("sector_id", "")))
    leaders = [row for row in rows if row["eligible"]][:5]
    return render(request, "webapp/sector_statistics.html", {
        "market": market, "level": level, "overview": overview,
        "leaders": leaders, "sectors": rows,
    })


@require_GET
def screener_lows(request):
    """Explicit, bounded low-date comparison; never changes saved strategies."""
    fields = ("market", "benchmark", "first", "second", "left", "right", "radius", "source_id")
    if any(len(request.GET.getlist(key)) > 1 for key in fields):
        return JsonResponse({"error": "invalid_selection", "message": "每個參數只能提供一次。"}, status=400)
    market = (request.GET.get("market") or "TW").upper()
    if market not in ("TW", "US"):
        return JsonResponse({"error": "invalid_selection", "message": "請選擇台股或美股市場。"}, status=400)
    if not bundle_mode_enabled():
        return JsonResponse({"error": "data_unavailable", "message": "此比較需要已產生的每日行情快照。"}, status=503)
    try:
        first, second = request.GET.get("first", ""), request.GET.get("second", "")
        if not all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) for value in (first, second)):
            raise ValueError("dates")
        first_day, second_day = date.fromisoformat(first), date.fromisoformat(second)
        values = {}
        for name, minimum in (("left", 1), ("right", 1), ("radius", 0)):
            raw = request.GET.get(name, "")
            if not re.fullmatch(r"[0-9]{1,2}", raw):
                raise ValueError("window")
            values[name] = int(raw)
            if not minimum <= values[name] <= 20:
                raise ValueError("window")
        benchmark = request.GET.get("benchmark", "")
        source_id = request.GET.get("source_id")
        if not benchmark or len(benchmark) > 80 or (source_id is not None and len(source_id) > 200):
            raise ValueError("symbol")
        result = load_bundle_swing_comparison(
            resolve_bundle_path(settings.STOCK_REPORT_OUTPUT_DIR), market, benchmark,
            first_day, second_day, expected_source_id=source_id, **values,
        )
    except BundleSourceChangedError:
        return JsonResponse({"error": "source_changed", "message": "結果版本已更新，請重新整理資料。"}, status=409)
    except (ValueError, SwingConfigurationError):
        return JsonResponse({"error": "invalid_selection", "message": "請確認基準、先後日期及低點參數；左右根數 1–20，配對範圍 0–20。"}, status=400)
    except DataSourceError:
        return JsonResponse({"error": "data_unavailable", "message": "目前低點行情尚未就緒。"}, status=503)
    return JsonResponse(result, json_dumps_params={"ensure_ascii": False})


@require_GET
def screener_rs_compare(request):
    """Compare stock/benchmark relative strength ratio across two ordered market dates."""
    fields = ("market", "benchmark", "first", "second", "min_gain_pct", "non_decline", "source_id")
    if any(len(request.GET.getlist(key)) > 1 for key in fields):
        return JsonResponse({"error": "invalid_selection", "message": "每個參數只能提供一次。"}, status=400)
    market = (request.GET.get("market") or "TW").upper()
    if market not in ("TW", "US"):
        return JsonResponse({"error": "invalid_selection", "message": "請選擇台股或美股市場。"}, status=400)
    if not bundle_mode_enabled():
        return JsonResponse({"error": "data_unavailable", "message": "此比較需要已產生的每日行情快照。"}, status=503)
    try:
        first, second = request.GET.get("first", ""), request.GET.get("second", "")
        if not all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) for value in (first, second)):
            raise ValueError("dates")
        first_day, second_day = date.fromisoformat(first), date.fromisoformat(second)
        benchmark = request.GET.get("benchmark", "").strip()
        source_id = request.GET.get("source_id")
        if not benchmark or len(benchmark) > 80 or (source_id is not None and len(source_id) > 200):
            raise ValueError("symbol")

        raw_min = request.GET.get("min_gain_pct", "").strip()
        min_gain_pct = None
        if raw_min:
            if len(raw_min) > 26:
                raise ValueError("min_gain")
            # Number.toString() uses an exponent for small values carried by a deep link.
            number = re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE]([+-]?[0-9]{1,3}))?", raw_min)
            if number is None or (number[1] is not None and abs(int(number[1])) > 324):
                raise ValueError("min_gain")
            parsed = float(raw_min)
            if not math.isfinite(parsed) or not -100.0 <= parsed <= 100000.0:
                raise ValueError("min_gain")
            min_gain_pct = Fraction(raw_min)

        raw_nd = request.GET.get("non_decline", "").strip().lower()
        if raw_nd in ("", "0", "false"):
            require_non_decline = False
        elif raw_nd in ("1", "true"):
            require_non_decline = True
        else:
            raise ValueError("non_decline")

        result = load_bundle_rs_comparison(
            resolve_bundle_path(settings.STOCK_REPORT_OUTPUT_DIR),
            market,
            benchmark,
            first_day,
            second_day,
            min_gain_pct=min_gain_pct,
            require_stock_non_decline=require_non_decline,
            expected_source_id=source_id,
        )
    except BundleSourceChangedError:
        return JsonResponse({"error": "source_changed", "message": "結果版本已更新，請重新整理資料。"}, status=409)
    except (ValueError, SwingConfigurationError):
        return JsonResponse(
            {"error": "invalid_selection", "message": "請確認基準、先後交易日期與合法跑贏門檻。"},
            status=400,
        )
    except DataSourceError:
        return JsonResponse({"error": "data_unavailable", "message": "目前行情尚未就緒。"}, status=503)
    return JsonResponse(result, json_dumps_params={"ensure_ascii": False})


@require_GET
def watchlist_manager_view(request):
    """Dedicated mobile & desktop maintenance page for owner-private Watchlists."""
    market = (request.GET.get("market") or "TW").upper()
    if market not in ("TW", "US"):
        market = "TW"
    return render(
        request,
        "webapp/watchlists.html",
        {
            "market": market,
            "watchlists_url": reverse("api-watchlists"),
            "screener_url": reverse("screener"),
            "overview_url": reverse("screener-data") + "?" + urlencode({"market": market}),
        },
    )


@require_GET
def screener_contraction(request):
    """Require a bounded comparison and the snapshot already displayed by the caller."""
    params = request.GET
    width = params.get("metric") == "width"
    numbers = {"days", "offset", "max_pct"} if width else {"recent", "prior", "offset", "gap", "min_pct"}
    market, source_id = params.get("market"), params.get("source_id", "")
    try:
        if (set(params) != numbers | {"metric", "market", "source_id"}
                or any(len(params.getlist(k)) != 1 for k in params)
                or market not in ("TW", "US") or not source_id or len(source_id) > 200
                or any(not re.fullmatch(r"[0-9]{1,3}", params[k]) for k in numbers)):
            raise ValueError("Invalid selection")
        values = {k: int(params[k]) for k in numbers}
        rule = RangeLimit(**values) if width else Contraction(metric=params["metric"], **values)
    except ValueError:
        return JsonResponse({"error": "invalid_selection", "message": "請檢查波動算法、交易日區間與百分比。"}, status=400)
    try:
        result = load_contraction_for_web(market, rule, source_id)
    except BundleSourceChangedError:
        return JsonResponse({"error": "source_changed", "message": "快照已更新，請重新整理。"}, status=409)
    except DataSourceError:
        return JsonResponse({"error": "data_unavailable", "message": "無法取得波動資料，請確認每日快照已更新。"}, status=503)
    return JsonResponse({"market": market, "source_id": source_id, **result})
