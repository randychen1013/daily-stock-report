"""Authenticated, read-only previews of saved report content."""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from daily_stock_report.notifications import ReportError, line_batches, notion_daily_page_plan
from .report_services import report_for_run
from .run_services import get_run


@require_GET
def run_notifications(request, run_id):
    run = get_run(request.user, run_id)
    try:
        report = report_for_run(run)
        line = line_batches(report)
        notion = notion_daily_page_plan(report)
    except ReportError:
        return render(request, 'webapp/report_unavailable.html', {'run': run}, status=409)
    return render(request, 'webapp/report_preview.html', {
        'run': run, 'report': report, 'line_batches': line, 'notion_plan': notion,
        'line_count': sum(map(len, line)),
    })
