"""One immutable text is preserved in all three destination-free formats."""

from copy import deepcopy
from dataclasses import FrozenInstanceError
from datetime import date
from email import policy
from email.parser import BytesParser
import base64
import json

import pytest
from daily_stock_report.notifications import Report, ReportError, build_report, gmail_preview, line_batches, notion_batches
from daily_stock_report.strategy_config import default_settings
from daily_stock_report.webapp.evaluation import evaluate_settings


def sample(**changes):
    values = dict(run_id="00000000-0000-0000-0000-000000000123", name="每日清單", revision=1,
                  run_day=date(2026, 11, 12), build_ref="tests", result=evaluate_settings(default_settings()))
    values.update(changes)
    return values


def test_report_preserves_source_dates_version_all_matches_and_rs_coverage():
    values = sample(); before = deepcopy(values)
    report = build_report(**values)
    assert values == before
    assert "每日清單" in report.subject and "第1版" in report.text
    assert "2026-11-12" in report.text and "執行日不是行情日期" in report.text
    assert "合成" in report.text and "split-adjusted-price-v1" in report.text
    for market in values["result"]["markets"]:
        assert market["as_of"] in report.text
        for symbol in market["matched_symbols"]:
            assert symbol in report.text
    assert "RS 99" in report.text and "63/126/189/252" in report.text
    with pytest.raises(FrozenInstanceError):
        report.text = "changed"


@pytest.mark.parametrize("text", [None, "exact text without trailing newline 😀"])
def test_gmail_mime_round_trips_full_text_and_has_no_recipient(text):
    report = build_report(**sample()) if text is None else Report("測試", text)
    message = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(gmail_preview(report)["raw"]))
    assert str(message["Subject"]) == report.subject
    assert message["From"] is None and message["To"] is None
    assert message.get_content().replace("\r\n", "\n") == report.text


@pytest.mark.parametrize("text", ["A" * 5000, "😀" * 2501, "漢😀\n" * 100001])
def test_line_splits_unicode_without_truncation_and_limits_each_batch(text):
    report = Report("測試", text)
    batches = line_batches(report)
    assert "".join(message["text"] for batch in batches for message in batch) == text
    assert all(1 <= len(batch) <= 5 for batch in batches)
    assert all(0 < len(message["text"].encode("utf-16-le")) // 2 <= 5000
               for batch in batches for message in batch)
    assert all(set(message) == {"type", "text"} and message["type"] == "text" for batch in batches for message in batch)


@pytest.mark.parametrize("text", ['漢😀"\\\n' * 60000, '漢' * 200000])
def test_notion_preserves_every_character_and_caps_blocks_and_request_bytes(text):
    batches = notion_batches(Report("測試", text))
    blocks = [block for batch in batches for block in batch]
    assert "".join(block["paragraph"]["rich_text"][0]["text"]["content"] for block in blocks) == text
    assert all(1 <= len(batch) <= 100 for batch in batches)
    assert all(len(json.dumps({"children": batch}, ensure_ascii=False).encode()) < 500000 for batch in batches)
    assert all(len(json.dumps({"children": batch}, ensure_ascii=True).encode()) < 500000 for batch in batches)
    assert all(len(block["paragraph"]["rich_text"][0]["text"]["content"].encode("utf-16-le")) // 2 <= 2000 for block in blocks)


def test_formats_agree_and_mutable_payload_does_not_mutate_report():
    report = build_report(**sample())
    lines = line_batches(report); blocks = notion_batches(report)
    assert "".join(m["text"] for batch in lines for m in batch) == report.text
    assert "".join(b["paragraph"]["rich_text"][0]["text"]["content"] for batch in blocks for b in batch) == report.text
    lines[0][0]["text"] = "tampered"
    assert line_batches(report)[0][0]["text"] != "tampered"


def test_incomplete_market_is_not_presented_as_normal_zero():
    values = sample(); market = values["result"]["markets"][0]
    market.update(status="incomplete", matched_symbols=None)
    values["result"]["status"] = "incomplete"
    text = build_report(**values).text
    assert "清單未定" in text and "不代表0檔" in text


def test_complete_empty_and_unresolved_are_distinguished():
    values = sample()
    for market in values["result"]["markets"]:
        symbol = market['securities'][0]['symbol']
        market.update(matched_symbols=[], unresolved_symbols=[symbol])
        for row in market['securities']:
            row['matches'] = None if row['symbol'] == symbol else False
    text = build_report(**values).text
    assert "已確認符合 0 檔" in text and "仍未能判斷：" in text


def test_unavailable_retains_explicit_status_without_claiming_zero():
    report = build_report(**sample(result={"status":"data_unavailable", "message":"資料尚未到齊"}))
    assert "資料未就緒" in report.text and "資料尚未到齊" in report.text and "0 檔" not in report.text


@pytest.mark.parametrize("change", [
    {"name": "x\r\nBcc: x@example.com"}, {"revision": True}, {"run_day": "2026-11-12"},
    {"run_id": "no"}, {"build_ref": "bad\nheader"}, {"result": {"status":"other"}},
])
def test_invalid_metadata_is_rejected(change):
    with pytest.raises(ReportError):
        build_report(**sample(**change))


@pytest.mark.parametrize("text", ["", "bad\x00text", "unpaired\ud800", "😀" * 300000])
def test_unsafe_or_oversize_text_is_rejected(text):
    with pytest.raises(ReportError):
        Report("title", text)


@pytest.mark.parametrize('change', ['base_report', 'matched_row', 'rs', 'periods', 'duplicate_rows', 'source_flags', 'date'])
def test_missing_or_conflicting_saved_details_are_rejected(change):
    values = sample(); result = values['result']
    if change == 'base_report': result.pop('base_report')
    elif change == 'source_flags':
        result.update(is_demo=False, mode='offline_validation')
        result['base_report'].update(is_demo=True, mode='local_research')
    elif change == 'date': result['markets'][0]['as_of'] = 'not-a-date'
    else:
        market = result['markets'][0]
        base = next(m for m in result['base_report']['markets'] if m['market'] == market['market'])
        symbol = market['matched_symbols'][0]
        row = next(r for r in base['securities'] if r['symbol'] == symbol)
        if change == 'matched_row': base['securities'].remove(row)
        elif change == 'duplicate_rows': base['securities'].append(deepcopy(row))
        else: row.pop(change)
    with pytest.raises(ReportError):
        build_report(**values)


def test_legitimate_unrated_match_keeps_no_rs_without_claiming_weight_normalization():
    values = sample(); result = values['result']
    market = result['markets'][0]
    symbol = market['matched_symbols'][0]
    base = next(m for m in result['base_report']['markets'] if m['market'] == market['market'])
    row = next(r for r in base['securities'] if r['symbol'] == symbol)
    row.update(rs=None, periods=[], short_history=True)
    report = build_report(**values)
    line = next(line for line in report.text.splitlines() if line.startswith('- '+symbol+' '))
    assert 'RS —' in line and '權重已歸一化' not in line
