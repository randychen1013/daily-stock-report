"""Corporate-action watch evidence is dated, conservative and replayable."""
import json

import pytest

from daily_stock_report.market_data.tw_event_audit import check_capital_events, parse_events, pending_events


def test_rights_report_only_quarantines_non_cash_actions():
    data = {"stat": "OK", "strDate": "20261114", "endDate": "20261216",
            "fields": ["資料日期", "股票代號", "權/息"],
            "data": [["115年11月18日", "5434", "權"], ["115年11月18日", "2344", "息"]]}
    start, end = "2026-11-14", "2026-12-16"
    assert parse_events("twse_rights", data, start, end) == [("2026-11-18", "5434")]
    with pytest.raises(ValueError, match="date mismatch"):
        parse_events("twse_rights", data | {"endDate": "20261215"}, start, end)
    assert "5434" in pending_events({"capital_actions_evidence_as_of": "2026-11-13"}, end)
    assert "5434" not in pending_events({"capital_actions_evidence_as_of": "2026-11-18"}, end)
    assert "3117" in pending_events({}, end)
    assert "3117" not in pending_events({}, "2026-12-10")


def test_event_check_is_best_effort_and_keeps_previous_positive_evidence(monkeypatch):
    def get(url, **kwargs):
        if "TWT49U" in url:
            assert "startDate=20261114" in url
            return json.dumps({"stat": "OK", "strDate": "20261114", "endDate": "20261218",
                               "fields": ["資料日期", "股票代號", "權/息"],
                               "data": [["115年12月18日", "6543", "權"]]}).encode()
        raise ValueError("temporarily unavailable")

    monkeypatch.setattr("daily_stock_report.market_data.tw_event_audit._official_get", get)
    initial = {"coverage": {"twse_rights": "2026-12-16"}, "events": {"twse_reduction": [["2026-12-12", "4567"]]}}
    result = check_capital_events("2026-11-14", "2026-12-18", initial)
    assert result["coverage"]["twse_rights"] == "2026-12-18"
    assert result["coverage"]["tpex_rights"] == "2026-12-17"
    assert "tpex_rights" in result["unavailable"]
    assert pending_events({"capital_event_watch": result}, "2026-12-18")["4567"] == "2026-12-12"
    assert pending_events({"capital_event_watch": result}, "2026-12-18")["6543"] == "2026-12-18"


def test_roster_audit_preserves_source_date_and_does_not_treat_missing_as_delisted():
    from daily_stock_report.market_data.tw_event_audit import reconcile_listed_companies
    tw = [
        {"出表日期": "1151215", "公司代號": "1111", "上市日期": "1100101"},
        {"出表日期": "1151215", "公司代號": "3333", "上市日期": "1151217"},
        {"出表日期": "1151215", "公司代號": "2222", "上市日期": "20261212"},
    ]
    result = reconcile_listed_companies(tw, [], {"1111": "TWSE", "9999": "TWSE"}, "2026-12-16")
    assert result == {"TWSE": {"as_of": "2026-12-15", "listed_companies": 2, "not_in_snapshot": ["2222"], "venue_review": []}}
    assert reconcile_listed_companies(tw, [], {"1111": "TWSE"}, "2026-12-14") == {}
    assert reconcile_listed_companies(tw, [], {"1111": "ESB"}, "2026-12-16")["TWSE"]["venue_review"] == ["1111"]
