"""Authenticated, read-only previews of saved report content."""

from hashlib import sha256
import json

from django.shortcuts import render
from django.views.decorators.http import require_GET

from daily_stock_report.notifications import ReportError, build_report, gmail_preview, line_batches, notion_batches
from daily_stock_report.strategy_config import settings_digest
from .run_services import get_run


def report_for_run(run):
    try:
        digest = sha256(json.dumps(run.result, ensure_ascii=False, sort_keys=True,
                                   separators=(',', ':'), allow_nan=False).encode()).hexdigest()
        if (digest != run.result_digest or settings_digest(run.revision.config) != run.config_digest
                or run.result.get('settings_digest') != run.config_digest
                or run.status != run.result.get('status')
                or run.source_snapshot_id != run.result.get('source_snapshot_id', '')):
            raise ReportError("Saved report verification failed")
        return build_report(run_id=run.pk, name=run.revision.name, revision=run.revision.revision,
                            run_day=run.run_day, build_ref=run.build_ref, result=run.result)
    except (TypeError, ValueError, AttributeError, OverflowError, RecursionError):
        raise ReportError("Saved report verification failed") from None


@require_GET
def run_notifications(request, run_id):
    run = get_run(request.user, run_id)
    try:
        report = report_for_run(run)
        line = line_batches(report)
        notion = notion_batches(report)
        gmail = gmail_preview(report)
    except ReportError:
        return render(request, 'webapp/report_unavailable.html', {'run': run}, status=409)
    return render(request, 'webapp/report_preview.html', {
        'run': run, 'report': report, 'line_batches': line, 'notion_batches': notion,
        'gmail_size': len(gmail['raw']), 'notion_count': sum(map(len, notion)),
        'line_count': sum(map(len, line)),
    })
