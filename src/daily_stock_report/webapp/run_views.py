from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from .run_services import get_run, list_runs, run_strategy
from .services import ServiceConflict, get_strategy
from .views import present_result


class RunForm(forms.Form):
    expected_revision = forms.IntegerField(min_value=1)


@require_POST
def strategy_run(request, strategy_id):
    form = RunForm(request.POST)
    if not form.is_valid():
        return render(request, "webapp/run_conflict.html", status=400)
    try:
        receipt = run_strategy(request.user, strategy_id, expected_revision=form.cleaned_data["expected_revision"])
    except ServiceConflict:
        return render(request, "webapp/run_conflict.html", status=409)
    if receipt.run.status == "complete":
        messages.success(request, "清單計算完成。" if receipt.created else "今日相同結果已存在，沿用原有紀錄。")
    else:
        messages.warning(request, "已記錄本次檢查，但資料或確認仍未就緒，清單不能當作正常零結果。")
    return redirect("run-detail", run_id=receipt.run.pk)


@require_GET
def strategy_runs(request, strategy_id):
    strategy = get_strategy(request.user, strategy_id)
    page = Paginator(list_runs(request.user, strategy_id), 25).get_page(request.GET.get("page"))
    return render(request, "webapp/runs.html", {"strategy": strategy, "page": page})


@require_GET
def run_detail(request, run_id):
    run = get_run(request.user, run_id)
    return render(request, "webapp/run_detail.html", {"run": run, "strategy": run.revision.strategy,
        "result": present_result(run.result)})
