"""Verify the saved run fetched by an authorized reader before projection."""

from hashlib import sha256
import json
from daily_stock_report.notifications import ReportError, build_report
from daily_stock_report.strategy_config import settings_digest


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
