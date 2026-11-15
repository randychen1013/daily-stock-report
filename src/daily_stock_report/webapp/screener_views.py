"""Session-protected, read-only quick screener views for TW + US markets and fine sectors."""

from urllib.parse import urlencode

from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from daily_stock_report.market_data import DataSourceError

from .chart_source import ChartSelectionError, load_screener_overview_for_web


@require_GET
def screener_view(request):
    market = (request.GET.get("market") or "TW").upper()
    if market not in ("TW", "US"):
        raise Http404
    try:
        overview = load_screener_overview_for_web(market)
    except DataSourceError:
        return render(request, "webapp/chart_error.html", status=503)
    except ChartSelectionError:
        return render(request, "webapp/chart_error.html", status=400)

    stocks = overview["stocks"]
    initial_symbol = request.GET.get("symbol") or (stocks[0]["symbol"] if stocks else "")
    initial_sector = request.GET.get("sector") or ""
    return render(
        request,
        "webapp/screener.html",
        {
            "market": market,
            "overview": overview,
            "overview_url": reverse("screener-data") + "?" + urlencode({"market": market}),
            "chart_base_url": reverse("chart-data", args=[market]),
            "initial_symbol": initial_symbol,
            "initial_sector": initial_sector,
        },
    )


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
