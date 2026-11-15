"""Session-protected, read-only chart endpoints; no source paths in requests."""

from urllib.parse import urlencode

from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from daily_stock_report.market_data import DataSourceError
from .chart_source import (
    ChartSelectionError,
    SourceChangedError,
    bundle_mode_enabled,
    chart_market,
    chart_payload,
    load_bundle_chart_for_web,
    load_chart_source,
    load_screener_overview_for_web,
)


@require_GET
def chart_view(request, market):
    if market not in ("TW", "US"):
        raise Http404
    try:
        if bundle_mode_enabled():
            payload = load_bundle_chart_for_web(market, request.GET.get("symbol"), request.GET.get("benchmark"))
            overview = load_screener_overview_for_web(market)
            symbols = [item["symbol"] for item in overview["stocks"][:200]]
            bench_sym = payload["benchmark"]["symbol"]
            if bench_sym and bench_sym not in symbols:
                symbols.append(bench_sym)
        else:
            source = load_chart_source()
            payload = chart_payload(source, market, request.GET.get("symbol"), request.GET.get("benchmark"))
            declared = chart_market(source, market)
            symbols = [item.symbol for item in declared.universe]
    except DataSourceError:
        return render(request, "webapp/chart_error.html", status=503)
    except ChartSelectionError:
        return render(request, "webapp/chart_error.html", status=400)
    query = urlencode({"symbol": payload["stock"]["symbol"], "benchmark": payload["benchmark"]["symbol"],
                       "source_id": payload["source_id"]})
    return render(request, "webapp/chart.html", {"payload": payload, "market": market,
        "symbols": symbols,
        "api_url": reverse("chart-data", args=[market]) + "?" + query})


@require_GET
def chart_data(request, market):
    if market not in ("TW", "US"):
        raise Http404
    try:
        if bundle_mode_enabled():
            payload = load_bundle_chart_for_web(
                market,
                request.GET.get("symbol"),
                request.GET.get("benchmark"),
                expected_source_id=request.GET.get("source_id"),
            )
        else:
            source = load_chart_source()
            expected = request.GET.get("source_id")
            if expected is not None and expected != source.snapshot.snapshot_id:
                return JsonResponse({"error": "source_changed", "message": "資料已更新，請重新整理圖表。"}, status=409)
            payload = chart_payload(source, market, request.GET.get("symbol"), request.GET.get("benchmark"))
    except DataSourceError:
        return JsonResponse({"error": "data_unavailable", "message": "目前資料尚未就緒。"}, status=503)
    except SourceChangedError:
        return JsonResponse({"error": "source_changed", "message": "資料已更新，請重新整理圖表。"}, status=409)
    except ChartSelectionError:
        return JsonResponse({"error": "invalid_selection", "message": "請選擇目前市場可用的標的與基準。"}, status=400)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})
