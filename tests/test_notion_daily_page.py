"""Destination-free Notion daily pages preserve the saved report structure."""

from base64 import urlsafe_b64decode
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from datetime import date
from email import policy
from email.parser import BytesParser
import json

import pytest

from daily_stock_report.notifications import (
    Report, ReportError, build_report, gmail_preview, line_batches, notion_batches, notion_daily_page_plan,
)
from daily_stock_report.strategy_config import default_settings
from daily_stock_report.webapp.evaluation import evaluate_settings


def sample_report(*, result=None, name="每日完整清單"):
    return build_report(run_id="00000000-0000-0000-0000-000000000123", name=name,
                        revision=1, run_day=date(2026, 11, 13), build_ref="tests",
                        result=evaluate_settings(default_settings()) if result is None else result)


def plain_text(rich_text):
    return "".join(item["text"]["content"] for item in rich_text)


def walk(value):
    yield value
    if isinstance(value, dict):
        for item in value.values():
            yield from walk(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from walk(item)


def all_text(value):
    return "\n".join(node["text"]["content"] for node in walk(value)
                     if isinstance(node, dict) and node.get("type") == "text"
                     and isinstance(node.get("text"), dict) and "content" in node["text"])


def table_rows(table_plan):
    table = table_plan["create"]["children"][1]
    rows = list(table["table"]["children"])
    for batch in table_plan["append_batches"]:
        rows.extend(batch["children"])
    return rows


def cells(row):
    assert row["type"] == "table_row"
    return [plain_text(cell) for cell in row["table_row"]["cells"]]


def requests(plan):
    yield plan["page"]
    yield from plan["page_append_batches"]
    for table in plan["tables"]:
        yield table["create"]
        yield from table["append_batches"]


def assert_payload_limits(plan):
    for payload in requests(plan):
        for escaped in (False, True):
            assert len(json.dumps(payload, ensure_ascii=escaped).encode("utf-8")) < 500000
        for node in walk(payload):
            if isinstance(node, (list, tuple)):
                assert len(node) <= 100
            elif isinstance(node, dict) and node.get("type") == "text" and "content" in node.get("text", {}):
                content = node["text"]["content"]
                assert 0 < len(content.encode("utf-16-le")) // 2 <= 2000


def expanded_result(count, *, unicode_symbols=False):
    """Fixed projection rows are deliberate fixtures, not an RS computation."""
    result = evaluate_settings(default_settings())
    for market in result["markets"]:
        name = market["market"]
        base = next(item for item in result["base_report"]["markets"] if item["market"] == name)
        symbols = [(f"{name}{number:04d}" + ("漢😀" * 8 if unicode_symbols else "")) for number in range(count)]
        market.update(status="complete", matched_symbols=symbols, unresolved_symbols=[], securities=[
            {"symbol": symbol, "base_matches": True, "swing_matches": None, "matches": True}
            for symbol in symbols])
        base.update(status="complete", matched_symbols=symbols, securities=[
            {"symbol": symbol, "rs": number % 99 + 1, "periods": [63, 126, 189, 252][:number % 4 + 1],
             "short_history": number % 4 != 3, "matches": True}
            for number, symbol in enumerate(symbols)])
    return result


def test_given_saved_report_when_planning_daily_page_then_plan_has_version_and_two_markets():
    report = sample_report()
    plan = notion_daily_page_plan(report)
    assert plan["plan_version"] == "1"
    assert {table["market"] for table in plan["tables"]} == {"TW", "US"}
    title = plan["page"]["properties"]["title"]
    assert title["type"] == "title" and plain_text(title["title"]) == report.subject
    metadata = all_text(plan["page"]) + all_text(plan["page_append_batches"])
    assert report.introduction.strip() in metadata
    for expected in ("第1版", "2026-11-13", "來源", "資料截止", "split-adjusted-price-v1", "合成"):
        assert expected in metadata
    assert all(block["type"] == "paragraph" for block in plan["page"]["children"])
    for batch in plan["page_append_batches"]:
        assert all(block["type"] == "paragraph" for block in batch["children"])
    forbidden = {"parent", "token", "access_token", "authorization", "page_id", "block_id", "table_id"}
    assert not forbidden & {key.lower() for node in walk(plan) if isinstance(node, dict) for key in node}
    assert_payload_limits(plan)


def test_given_saved_rows_when_planning_tables_then_four_columns_preserve_every_rs_and_period():
    result = expanded_result(13)
    report = sample_report(result=result)
    plan = notion_daily_page_plan(report)
    assert isinstance(report.sections, tuple) and {section.market for section in report.sections} == {"TW", "US"}
    for table in plan["tables"]:
        market = next(item for item in result["markets"] if item["market"] == table["market"])
        original = next(item for item in result["base_report"]["markets"] if item["market"] == table["market"])
        section = next(item for item in report.sections if item.market == table["market"])
        assert str(section.as_of) == market["as_of"] and section.status == "complete"
        assert isinstance(section.rows, tuple) and len(section.rows) == 13
        assert table["created_table_result_index"] == 1
        heading, block = table["create"]["children"]
        assert heading["type"] == "heading_2"
        assert plain_text(heading["heading_2"]["rich_text"]) == table["heading"]
        assert market["as_of"] in table["heading"]
        assert ("台股" if market["market"] == "TW" else "美股") in table["heading"]
        assert block["type"] == "table" and block["table"]["table_width"] == 4
        assert block["table"]["has_column_header"] is True and block["table"]["has_row_header"] is False
        rows = table_rows(table)
        assert cells(rows[0]) == ["股票代號", "RS評分", "採用期間（交易日）", "篩選狀態"]
        actual = [cells(row) for row in rows[1:]]
        assert len(actual) == 13 and {row[0] for row in actual} == set(market["matched_symbols"])
        for row in original["securities"]:
            projected = next(item for item in actual if item[0] == row["symbol"])
            structured = next(item for item in section.rows if item.symbol == row["symbol"])
            assert projected[1] == str(row["rs"])
            assert "/".join(map(str, row["periods"])) in projected[2]
            assert "符合" in projected[3]
            assert structured.rs == row["rs"] and structured.periods == tuple(row["periods"])
            assert structured.short_history is row["short_history"] and structured.outcome == "matched"


@pytest.mark.parametrize("count,initial,continuations", [
    (99, 100, []), (100, 100, [1]), (199, 100, [100]), (200, 100, [100, 1]), (205, 100, [100, 6]),
])
def test_given_long_stock_list_when_batching_then_header_and_each_stock_appear_once(count, initial, continuations):
    result = expanded_result(count)
    plan = notion_daily_page_plan(sample_report(result=result))
    for table in plan["tables"]:
        assert len(table["create"]["children"][1]["table"]["children"]) == initial
        assert [len(batch["children"]) for batch in table["append_batches"]] == continuations
        actual = [cells(row)[0] for row in table_rows(table)[1:]]
        expected = next(market["matched_symbols"] for market in result["markets"] if market["market"] == table["market"])
        assert actual == expected and len(set(actual)) == count
    assert_payload_limits(plan)


def test_given_unicode_heavy_tables_when_serializing_requests_then_escaped_and_utf8_limits_both_hold():
    plan = notion_daily_page_plan(sample_report(result=expanded_result(205, unicode_symbols=True)))
    assert_payload_limits(plan)
    for table in plan["tables"]:
        symbols = [cells(row)[0] for row in table_rows(table)[1:]]
        assert len(symbols) == 205 and all("漢😀" in symbol for symbol in symbols)


def test_given_complete_zero_when_planning_then_explicit_zero_is_distinct_from_missing_data():
    result = evaluate_settings(default_settings())
    for market in result["markets"]:
        market.update(matched_symbols=[], unresolved_symbols=[])
        for row in market["securities"]:
            row["matches"] = False
    report = sample_report(result=result)
    plan = notion_daily_page_plan(report)
    assert all(section.status == "complete" and section.rows == () for section in report.sections)
    text = "".join(all_text(plan).split())
    assert "0檔" in text and "未定" not in text and "資料未就緒" not in text


def test_given_unresolved_stock_when_planning_then_it_is_included_with_distinct_status_and_no_fake_rs():
    result = evaluate_settings(default_settings())
    unknown = {}
    for market in result["markets"]:
        symbol = market["securities"][0]["symbol"]
        unknown[market["market"]] = symbol
        next(row for row in market["securities"] if row["symbol"] == symbol)["matches"] = None
        market["unresolved_symbols"] = [symbol]
        original = next(item for item in result["base_report"]["markets"] if item["market"] == market["market"])
        next(row for row in original["securities"] if row["symbol"] == symbol).update(rs=None, periods=[], short_history=True)
    report = sample_report(result=result)
    plan = notion_daily_page_plan(report)
    for table in plan["tables"]:
        stock_rows = [cells(row) for row in table_rows(table)[1:]]
        unresolved = next(row for row in stock_rows if row[0] == unknown[table["market"]])
        matched = next(row for row in stock_rows if row[0] != unknown[table["market"]])
        assert len(stock_rows) == 2
        assert unresolved[1] == "—" and unresolved[2] == "—"
        assert unresolved[3] and unresolved[3] != matched[3]
        assert "權重已歸一化" not in " ".join(unresolved)
        section = next(item for item in report.sections if item.market == table["market"])
        row = next(item for item in section.rows if item.symbol == unknown[table["market"]])
        assert row.outcome == "unresolved" and row.rs is None and row.periods == ()


def test_given_legitimate_unrated_match_when_planning_then_dashes_do_not_claim_normalized_weights():
    result = evaluate_settings(default_settings())
    for market in result["markets"]:
        symbol = market["matched_symbols"][0]
        original = next(item for item in result["base_report"]["markets"] if item["market"] == market["market"])
        next(row for row in original["securities"] if row["symbol"] == symbol).update(rs=None, periods=[], short_history=True)
    plan = notion_daily_page_plan(sample_report(result=result))
    for table in plan["tables"]:
        row = cells(table_rows(table)[1])
        assert row[1:3] == ["—", "—"] and "符合" in row[3]
        assert "權重已歸一化" not in " ".join(row)


def test_given_incomplete_markets_when_planning_then_only_unsettled_status_is_shown_not_final_stock_rows():
    result = evaluate_settings(default_settings())
    result["status"] = "incomplete"
    hidden_symbols = []
    for market in result["markets"]:
        hidden_symbols.extend(market["matched_symbols"])
        market.update(status="incomplete", matched_symbols=None)
    report = sample_report(result=result)
    plan = notion_daily_page_plan(report)
    assert all(section.status == "incomplete" and section.rows == () for section in report.sections)
    text = all_text(plan)
    assert "未定" in text and "已確認符合 0" not in text
    assert all(symbol not in text for symbol in hidden_symbols)


def test_given_unavailable_source_when_planning_then_metadata_remains_without_fabricated_market_tables():
    result = {"status": "data_unavailable", "source_name": "等待完整來源", "message": "必要資料尚未到齊"}
    report = sample_report(result=result)
    plan = notion_daily_page_plan(report)
    assert report.sections == () and plan["tables"] == []
    text = all_text(plan)
    assert "等待完整來源" in text and "必要資料尚未到齊" in text and "資料未就緒" in text
    assert "0 檔" not in text


def test_given_research_source_when_planning_then_all_source_limitations_remain_visible():
    result = evaluate_settings(default_settings())
    result["mode"] = result["base_report"]["mode"] = "local_research"
    result["price_basis"] = result["base_report"]["price_basis"] = "provider-close-unverified-v1"
    plan = notion_daily_page_plan(sample_report(result=result))
    text = all_text(plan)
    assert "非全市場排名" in text and "日曆未獨立核實" in text
    assert "provider-close-unverified-v1" in text and "合成" in text


def test_given_structured_report_when_mutation_is_attempted_then_every_level_is_frozen():
    report = sample_report()
    section = report.sections[0]
    row = section.rows[0]
    assert isinstance(report.introduction, str) and isinstance(report.sections, tuple)
    assert isinstance(section.rows, tuple) and isinstance(row.periods, tuple)
    with pytest.raises(FrozenInstanceError):
        report.introduction = "changed"
    with pytest.raises(FrozenInstanceError):
        report.sections = ()
    with pytest.raises(FrozenInstanceError):
        section.market = "US"
    with pytest.raises(FrozenInstanceError):
        row.symbol = "CHANGED"
    with pytest.raises(FrozenInstanceError):
        row.periods = ()


def test_given_saved_report_when_planning_then_no_recalculation_or_network_and_mutable_payload_is_detached(monkeypatch):
    report = sample_report()
    before = deepcopy(report)

    def forbidden(*args, **kwargs):
        pytest.fail("A daily page plan must only project the saved report")

    monkeypatch.setattr("daily_stock_report.webapp.evaluation.evaluate_settings", forbidden)
    monkeypatch.setattr("urllib.request.urlopen", forbidden)
    plan = notion_daily_page_plan(report)
    original_title = plain_text(plan["page"]["properties"]["title"]["title"])
    plan["page"]["properties"]["title"]["title"][0]["text"]["content"] = "changed payload"
    plan["tables"][0]["create"]["children"][1]["table"]["children"][1]["table_row"]["cells"][0][0]["text"]["content"] = "OTHER"
    assert report == before
    fresh = notion_daily_page_plan(report)
    assert plain_text(fresh["page"]["properties"]["title"]["title"]) == original_title
    assert cells(table_rows(fresh["tables"][0])[1])[0] != "OTHER"


@pytest.mark.parametrize("change", ["text", "introduction", "rows"])
def test_given_conflicting_report_structure_when_planning_then_ambiguity_is_rejected(change):
    report = sample_report()
    with pytest.raises(ReportError):
        if change == "text":
            report = replace(report, text=report.text + "inconsistent extra text\n")
        elif change == "introduction":
            report = replace(report, introduction=report.introduction + "inconsistent metadata\n")
        else:
            section = report.sections[0]
            row = replace(section.rows[0], symbol="OTHER_STOCK")
            changed = replace(section, rows=(row, *section.rows[1:]))
            report = replace(report, sections=(changed, *report.sections[1:]))
        notion_daily_page_plan(report)


@pytest.mark.parametrize("report", [Report("Manual report", "TW_S3 RS 99\n"), None, "not a Report"])
def test_given_unstructured_report_when_planning_then_it_cannot_be_parsed_as_stock_data(report):
    with pytest.raises(ReportError):
        notion_daily_page_plan(report)


@pytest.mark.parametrize("manual", [False, True])
def test_given_old_or_structured_report_when_using_text_formats_then_all_three_still_preserve_exact_text(manual):
    report = Report("舊文字格式", "exact unchanged text 漢😀\nwithout final newline") if manual else sample_report()
    before = deepcopy(report)
    message = BytesParser(policy=policy.default).parsebytes(urlsafe_b64decode(gmail_preview(report)["raw"]))
    assert str(message["Subject"]) == report.subject
    assert message.get_content().replace("\r\n", "\n") == report.text
    assert "".join(item["text"] for batch in line_batches(report) for item in batch) == report.text
    assert "".join(plain_text(block["paragraph"]["rich_text"]) for batch in notion_batches(report) for block in batch) == report.text
    assert report == before
