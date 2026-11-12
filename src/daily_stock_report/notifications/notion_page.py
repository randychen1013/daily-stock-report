"""Destination-free daily page content and ordered table append plans."""

import json

from .formats import notion_batches
from .report import Report, ReportError


COLUMNS = ('股票代號', 'RS評分', '採用期間（交易日）', '篩選狀態')


def _rich(text):
    return [{'type': 'text', 'text': {'content': text}}]


def _row(cells):
    return {'object': 'block', 'type': 'table_row', 'table_row': {'cells': [_rich(cell) for cell in cells]}}


def _check_size(payload):
    if len(json.dumps(payload, ensure_ascii=True).encode()) >= 490000:
        raise ReportError('Daily page request exceeds size limit')
    return payload


def notion_daily_page_plan(report):
    if not isinstance(report, Report) or not report.introduction:
        raise ReportError('Provide a structured saved report')
    metadata = notion_batches(Report(report.subject, report.introduction))
    page = _check_size({'properties': {'title': {'type': 'title', 'title': _rich(report.subject)}},
                        'children': list(metadata[0])})
    tables = []
    for section in report.sections:
        heading = {'TW': '台股', 'US': '美股'}[section.market] + ' · 行情日 ' + section.as_of
        rows = []
        for row in section.rows:
            periods = '/'.join(map(str, row.periods)) or '—'
            if row.periods and row.short_history:
                periods += '（部分期間）'
            rows.append(_row((row.symbol, str(row.rs) if row.rs is not None else '—', periods,
                              '符合' if row.outcome == 'matched' else '未定')))
        if not rows:
            label = '清單未定，不代表0檔' if section.status == 'incomplete' else '已確認符合0檔'
            rows.append(_row(('—', '—', '—', label)))
        table = {'object': 'block', 'type': 'table', 'table': {
            'table_width': len(COLUMNS), 'has_column_header': True, 'has_row_header': False,
            'children': [_row(COLUMNS), *rows[:99]]}}
        create = _check_size({'children': [
            {'object': 'block', 'type': 'heading_2', 'heading_2': {'rich_text': _rich(heading)}}, table]})
        batches = [_check_size({'children': rows[start:start + 100]}) for start in range(99, len(rows), 100)]
        tables.append({'market': section.market, 'heading': heading, 'create': create,
                       'created_table_result_index': 1, 'append_batches': batches})
    return {'plan_version': '1', 'page': page,
            'page_append_batches': [_check_size({'children': list(batch)}) for batch in metadata[1:]], 'tables': tables}
