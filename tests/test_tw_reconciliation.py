"""Daily price adjustments must be evidence-bound and replay-safe."""
from dataclasses import replace
from datetime import date
from fractions import Fraction

import pytest

from daily_stock_report.market_data.tw_event_audit import pending_events
from tests.test_web_bundle import _sessions, _sample_market


def test_verified_twenty_cover_published_tickers_and_preserve_raw_prices():
    from daily_stock_report.market_data.tw_reconciliation import REVIEWED, apply_verified
    dates = _sessions(date(2026, 11, 2), 34)
    market = _sample_market("TW", "IX0001", list(REVIEWED), dates)
    updated = []
    for item in market.series:
        if item.symbol == "IX0001":
            updated.append(item)
            continue
        _, day, prior, halt, *_ = REVIEWED[item.symbol]
        updated.append(replace(item, bars=tuple(
            replace(b, close=Fraction(prior)) if b.date.isoformat() < day else b
            for b in item.bars if not halt or not halt <= b.date.isoformat() < day)))
    market = replace(market, series=tuple(updated), universe=tuple(
        replace(i, kind="etf" if i.symbol in ("0053", "00662") else "emerging" if i.symbol == "3117" else i.kind)
        for i in market.universe))
    q = {"capital_actions_evidence_as_of": "2026-11-13"}
    output = apply_verified(market, q)
    assert len(q["applied_capital_events"]) == 21  # Includes out-of-universe 00662 in this synthetic fixture.
    assert not pending_events(q, market.as_of.isoformat())
    assert output.prices("0053")[date(2026, 12, 1)] == Fraction("214.75") / 8
    assert output.prices("3117")[date(2026, 12, 2)] == Fraction("15.9") * 1000 / Fraction("802.63157895")
    assert output.prices("1808")[date(2026, 11, 11)] == Fraction("36.25")
    assert output.prices("2236")[date(2026, 12, 10)] == Fraction("89.9") / Fraction("1.0242")
    for sym, (_, day, *_rest) in REVIEWED.items():
        before, after = market.prices(sym), output.prices(sym)
        assert before.keys() == after.keys()
        assert after[date.fromisoformat(day)] == before[date.fromisoformat(day)]
    assert apply_verified(market, q).prices("0053") == output.prices("0053")
    assert market.prices("0053")[date(2026, 12, 1)] == Fraction("214.75")


def test_mismatch_and_other_events_cannot_clear_the_hold():
    from daily_stock_report.market_data.tw_reconciliation import apply_verified
    market = _sample_market("TW", "IX0001", ["5434"], _sessions(date(2026, 11, 1), 35))
    q = {"capital_actions_evidence_as_of": "2026-11-13"}
    assert apply_verified(market, q).prices("5434") == market.prices("5434")
    assert not q["applied_capital_events"]
    q["applied_capital_events"] = [["twse_rights", "2026-11-18", "5434"]]
    q["capital_event_watch"] = {"events": {"twse_rights": [["2026-12-01", "5434"]]}}
    assert pending_events(q, "2026-12-17")["5434"] == "2026-12-01"


def test_auto_rights_detail_retries_bad_identity_and_never_doubles_or_forgets(monkeypatch):
    import json
    from daily_stock_report.market_data.tw_event_audit import check_capital_events
    code = "0000"
    def get(url, **kwargs):
        if "TWT49UDetail" in url:
            assert "STK_NO=1234" in url and "T1=20261218" in url
            return json.dumps({"stat": "ok", "fields": ["股票代號", "股票名稱", "現金股利", "", "無償配股",
                              "員工紅利", "現金增資", "每股認購金額", "", "", "原股東認購", "每千股認購"],
                              "data": [[code, "甲", "0", "", "0", "0", "1000", "10", "0", "0", "1000", "100"]]}).encode()
        if "TWT49U" not in url:
            raise ValueError("offline")
        from urllib.parse import urlsplit, parse_qs
        left = parse_qs(urlsplit(url).query)["startDate"][0]
        return json.dumps({"stat": "OK", "strDate": left, "endDate": "20261218",
                           "fields": ["資料日期","股票代號","股票名稱","除權息前收盤價","除權息參考價","權值+息值","權/息",
                                      "", "", "", "", "詳細資料"],
                           "data": [["115年12月18日","1234","甲","21","20","1","權","","","","","1234,20261218"]]}).encode()
    monkeypatch.setattr("daily_stock_report.market_data.tw_event_audit._official_get", get)
    def run(prior=None):
        return check_capital_events("2026-11-14", "2026-12-18", prior)
    first = run()
    assert first["events"]["twse_rights"] == [("2026-12-18", "1234")]
    assert not first["terms"]
    code = "1234"
    second = run(first)
    assert len(second["terms"]) == 1
    assert run(second)["terms"] == second["terms"]
    code = "0000"
    assert run(second)["terms"] == second["terms"]


def test_split_and_emerging_notice_require_exact_evidence():
    from daily_stock_report.market_data.tw_event_terms import emerging_halts, split_notices
    assert emerging_halts("""<tr><td>115/12/02</td><td>2</td><td>其他</td>
    <td>115.12.03~115.12.11 興櫃公司年程(3117)減資換發新股暫停股票櫃檯買賣</td></tr>""") == [("2026-12-03", "3117")]
    with pytest.raises(ValueError):
        emerging_halts("unavailable")
    assert split_notices({"stat": "OK", "fields": ["停止買賣日期","ETF代號","名稱","分割(反分割)","恢復買賣日期","分割(反分割)比率"],
                          "data": [["115/12/02","0053","元大","分割","115/12/08","8.00000000"]]}) == {
                              ("2026-12-08", "0053"): ("2026-12-02", "8")}


def test_dated_subscription_survives_source_replay_but_conflicting_terms_are_held():
    from daily_stock_report.market_data.tw_reconciliation import apply_verified
    market = _sample_market("TW", "IX0001", ["1234"], _sessions(date(2026, 12, 17), 3))
    key = ["twse_rights", "2026-12-18", "1234"]
    term = ["twse_rights", "2026-12-18", "100", "", "0", "1000", "45", "1000", "100"]
    watch = {"events": {"twse_rights": [key[1:]]}, "terms": [["1234", term], ["1234", term]]}
    q = {"capital_event_watch": watch, "capital_actions_evidence_as_of": "2026-12-17"}
    assert apply_verified(market, q).prices("1234")[date(2026, 12, 17)] == 95
    assert q["applied_capital_events"] == [key]
    assert not pending_events(q, "2026-12-18")
    watch["conflicts"] = [key]
    assert apply_verified(market, q).prices("1234")[date(2026, 12, 17)] == 100
    assert pending_events(q, "2026-12-18") == {"1234": "2026-12-18"}
    q["capital_actions_evidence_as_of"] = "2026-12-18"
    watch["conflicts"] = []
    assert apply_verified(market, q).prices("1234")[date(2026, 12, 17)] == 100


def test_split_requires_ratio_and_confirming_reference():
    from daily_stock_report.market_data.tw_event_terms import extract_terms
    row = ["115/12/08", "0053", "元大", "分割", "214.75", "26.84"]
    args = "twse_etf_split", row, [], "2026-12-08", "0053", None
    with pytest.raises(KeyError):
        extract_terms(*args, {})
    assert extract_terms(*args, {("2026-12-08","0053"):("2026-12-02","8")})[-1] == "8"
    with pytest.raises(ValueError, match="Reference price"):
        extract_terms(*args, {("2026-12-08","0053"):("2026-12-02","7")})


def test_tpex_reduction_refuses_concurrent_subscription():
    from daily_stock_report.market_data.tw_event_terms import extract_terms
    html = "".join(f"<th>{label}:</th><td>{value}</td>" for label, value in [
        ("股票代號/股票名稱", "4321&nbsp/&nbsp測試"), ("停止買賣日期", "115/12/01"),
        ("恢復買賣日期", "115/12/08"), ("現金增資配股率", "NA"), ("每壹仟股換發新股票", "800 股"),
        ("每股退還股款", "2 元/股")])
    row = ["1151208", "4321", "測試", "42", "50", html]
    args = "tpex_reduction", row, [], "2026-12-08", "4321", None, {}
    assert extract_terms(*args)[-2:] == ("800", "2")
    row[-1] = html.replace("NA", "1")
    with pytest.raises(ValueError, match="Combined subscription"):
        extract_terms(*args)
