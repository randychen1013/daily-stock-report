"""Authenticated views call the same ownership-enforcing persistence service."""

import json
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST
from daily_stock_report.strategy_config import SettingsValidationError
from .evaluation import evaluate_settings
from .forms import StrategyForm
from .services import ServiceConflict, confirm_preview, create_preview, get_preview, get_strategy, get_strategy_state, list_strategies


def present_result(result):
    base = {market["market"]: {row["symbol"]: row for row in market["securities"]}
            for market in result.get("base_report", {}).get("markets", [])}
    displayed = {**result, "markets": []}
    for market in result.get("markets", []):
        rows = []
        for row in market["securities"]:
            details = base.get(market["market"], {}).get(row["symbol"], {})
            rows.append({**row, "rs": details.get("rs"), "periods": details.get("periods", []),
                         "short_history": details.get("short_history", False)})
        displayed["markets"].append({**market, "securities": rows})
    return displayed


def conflict(request, error):
    return render(request, "webapp/conflict.html", {"message": str(error)}, status=409)


@login_not_required
@require_GET
def healthz(request):
    """Minimal liveness probe without credentials or market data."""
    return JsonResponse({"status": "ok"})


@require_GET
def strategy_list(request):
    return render(request, "webapp/list.html", {"strategies": list_strategies(request.user)})


@require_GET
def strategy_detail(request, strategy_id):
    state = get_strategy_state(request.user, strategy_id)
    strategy = state.strategy
    return render(request, "webapp/detail.html", {"strategy": strategy,
        "config_json": json.dumps(strategy.config, ensure_ascii=False, indent=2),
        "last_run": state.run, "result": present_result(state.result) if state.result else None})


def strategy_edit(request, strategy_id=None):
    strategy = get_strategy(request.user, strategy_id) if strategy_id else None
    if strategy and strategy.owner_id != request.user.pk:
        raise PermissionDenied
    if request.method not in ("GET", "POST"):
        from django.http import HttpResponseNotAllowed
        return HttpResponseNotAllowed(["GET", "POST"])
    form = StrategyForm(request.POST if request.method == "POST" else None,
                        config=strategy.config if strategy else None,
                        name=strategy.name if strategy else "我的選股設定", revision=strategy.revision if strategy else 0)
    if request.method == "POST" and form.is_valid():
        try:
            draft = create_preview(request.user, strategy_id=strategy.pk if strategy else None,
                                   name=form.cleaned_data["name"], config=form.cleaned_data["config"],
                                   expected_revision=form.cleaned_data.get("expected_revision"), evaluator=evaluate_settings)
        except ServiceConflict as error:
            return conflict(request, error)
        except SettingsValidationError:
            form.add_error(None, "設定未通過驗證，請檢查後再預覽。")
        else:
            return redirect("preview-detail", preview_id=draft.pk)
    return render(request, "webapp/edit.html", {"form": form, "strategy": strategy})


@require_GET
def preview_detail(request, preview_id):
    draft = get_preview(request.user, preview_id)
    return render(request, "webapp/preview.html", {"draft": draft, "result": present_result(draft.result),
        "config_json": json.dumps(draft.config, ensure_ascii=False, indent=2)})


@require_POST
def preview_confirm(request, preview_id):
    try:
        strategy = confirm_preview(request.user, preview_id)
    except ServiceConflict as error:
        return conflict(request, error)
    messages.success(request, "設定已確認並保存。")
    return redirect("strategy-detail", strategy_id=strategy.pk)
