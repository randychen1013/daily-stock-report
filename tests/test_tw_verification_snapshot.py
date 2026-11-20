"""Tests for Taiwan schema-4 snapshot materialization and official corporate-action adjustment."""

from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone
from fractions import Fraction
import base64
import hashlib
import json

import pytest

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.market_data.capital_adjustment import Action
from daily_stock_report.market_data.tw_history_supplement import build_supplement_plan
from daily_stock_report.market_data.tw_verification_fetch import requests_for
from daily_stock_report.market_data.tw_verification_snapshot import (
    build_tw_verification_payload,
    load_tw_verification_snapshot,
    parse_tw_official_events,
    tw_session_close,
)
from daily_stock_report.market_data.us_verification_adapter import CachedSource
from daily_stock_report.verification import build_verification_export


def _checksummed_plan(universe, calendar, as_of):
    body = {
        "as_of": as_of,
        "benchmark": "IX0001",
        "calendar": list(calendar),
        "full_market_verified": False,
        "schema": "tw-source-candidate-plan-v1",
        "universe": universe,
    }
    body["plan_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()
    return body


def _make_sessions(count=12, end_day=date(2026, 11, 13)):
    days = []
    cur = end_day
    while len(days) < count:
        if cur.weekday() < 5:
            days.append(cur)
        cur -= timedelta(days=1)
    days.reverse()
    return [d.isoformat() for d in days]


def _make_cached(payload, url, retrieved_at):
    return CachedSource(
        payload,
        {
            "request_url": url,
            "sha256": hashlib.sha256(json.dumps(payload).encode()).hexdigest(),
            "retrieved_at": retrieved_at,
        },
    )


def _to_roc(iso_day: str) -> str:
    d = date.fromisoformat(iso_day)
    return f"{d.year - 1911}/{d.month:02d}/{d.day:02d}"


def _empty_official_events():
    return {
        "twse_twt49u": {"stat": "OK", "data": []},
        "twse_twt49u_details": {},
        "twse_twtauu": {"stat": "OK", "data": []},
        "twse_twtauu_details": {},
        "twse_twtb8u": {"stat": "OK", "data": []},
        "tpex_exright_history": {"tables": [{"data": []}]},
        "tpex_revivt": {"tables": [{"data": []}]},
        "tpex_pvChgRslt": {"tables": [{"data": []}]},
        "twse_stock_day_halt_evidence": {},
    }


def test_build_tw_payload_applies_official_actions_excludes_halts_and_passes_export():
    sessions = _make_sessions(10)
    split_ex = sessions[5]
    dividend_ex = sessions[4]
    reduction_res = sessions[6]
    reduction_halt = sessions[4]
    par_res = sessions[7]
    rights_ex = sessions[8]
    holiday_mid = date.fromisoformat(sessions[3]) + timedelta(days=1)
    if holiday_mid.isoformat() in sessions:
        holiday_mid = date.fromisoformat(sessions[3])

    universe = [
        {"symbol": "1101", "name": "台泥", "venue": "TSE", "listed_on": "1962-02-09", "source_master": "TWSE", "in_fugle_default_universe": True},
        {"symbol": "2330", "name": "台積電", "venue": "TSE", "listed_on": "1994-09-05", "source_master": "TWSE", "in_fugle_default_universe": True},
        {"symbol": "6919", "name": "康霈*", "venue": "TSE", "listed_on": "2022-01-01", "source_master": "TWSE", "in_fugle_default_universe": True},
        {"symbol": "3001", "name": "減資測", "venue": "TSE", "listed_on": "2020-01-01", "source_master": "TWSE", "in_fugle_default_universe": True},
        {"symbol": "3002", "name": "現增測", "venue": "OTC", "listed_on": "2020-01-01", "source_master": "TPEx", "in_fugle_default_universe": True},
    ]
    plan = _checksummed_plan(universe, sessions, sessions[-1])
    retrieved = (tw_session_close(date.fromisoformat(sessions[-1])) + timedelta(hours=3)).isoformat()

    reqs = {r["file"]: r for r in requests_for(plan, "prices")}
    price_records = {}
    for sym, series_closes in {
        "1101": [100] * 10,  # Cash div only -> remains unadjusted 100
        "2330": [110] * 5 + [100] * 5,  # 10% stock div on sessions[5] -> pre-ex becomes 100
        "6919": [1000] * 5 + [1000, 1000] + [100] * 3,  # Par swap 10x resuming sessions[7]; sessions[5..6] phantom halt bars excluded
        "3001": [29.6] * 4 + [999, 999] + [50] * 4,  # 1000->670 reduction w/ cash return 3.3, prior=29.6; halt window excluded
        "3002": [250] * 8 + [210, 210],  # Paid rights: prior=250, rights=0.25, sub=50 -> multiplier=(1 + 0.25*50/250)/1.25 = 0.84 -> 250*0.84 = 210
    }.items():
        r = next(req for req in reqs.values() if req["symbol"] == sym)
        payload = {
            "symbol": sym,
            "data": [{"date": d, "close": c} for d, c in zip(sessions, series_closes)],
        }
        price_records[r["file"]] = _make_cached(payload, r["url"], retrieved)

    events = _empty_official_events()
    events["twse_twt49u"]["data"] = [
        [_to_roc(dividend_ex), "1101", "台泥", "100.00", "98.00", "2.00", "息", "", "", "", "", ""],
        [_to_roc(split_ex), "2330", "台積電", "110.00", "100.00", "10.00", "權", "", "", "", "", "1,2"],
    ]
    events["twse_twt49u_details"] = {
        "1,2": {"data": [["2330", "台積電", "0 元", "", "100.0 股", "0 股", "0 股", "0 元", "0 股", "0 股", "0 股", "0 股"]]},
    }
    events["twse_twtb8u"]["data"] = [
        [_to_roc(par_res), "6919", "康霈*", "1,000.00", "100.00", "", "", "", "6919,1,2"],
    ]
    # Add halt window for 6919 too via pvChgRslt style or twtauu for 3001; here put explicit 6919 halt in twtb8u? Wait TWTB8U key has stop_date in YYYYMMDD!
    events["twse_twtb8u"]["data"][0][-1] = f"6919,{sessions[5].replace('-', '')},{par_res.replace('-', '')}"
    events["twse_twtauu"]["data"] = [
        [_to_roc(reduction_res), "3001", "減資測", "29.60", "39.25", "", "", "", "k1"],
    ]
    events["twse_twtauu_details"] = {
        "k1": {"data": [["3001", "減資測", _to_roc(reduction_halt), "670", "3.3"]]},
    }
    events["tpex_exright_history"]["tables"][0]["data"] = [
        [_to_roc(rights_ex), "3002", "現增測", "250.00", "210.00", "40", "0", "40", "權", "", "", "", "", "0", "0", "1000", "50", "200", "0", "800", "200"],
    ]

    taiex_1 = {"symbol": "IX0001", "data": [{"date": d, "close": 23000.0 + i} for i, d in enumerate(sessions[:6])]}
    taiex_2 = {"symbol": "IX0001", "data": [{"date": d, "close": 23000.0 + 6 + i} for i, d in enumerate(sessions[6:])]}
    taiex_sources = [
        ("taiex-first", taiex_1, retrieved),
        ("taiex-second", taiex_2, retrieved),
    ]

    stock_info = [{"stock_id": u["symbol"], "type": "tpex" if u["venue"] == "OTC" else "twse", "date": "2026-11-13"} for u in universe]

    result = build_tw_verification_payload(
        plan,
        price_records,
        taiex_sources=taiex_sources,
        stock_info_rows=stock_info,
        raw_official_events=events,
    )
    snap = result["snapshot"]
    market = snap.markets[0]
    assert snap.schema_version == "4"
    assert market.benchmark == "IX0001"
    assert market.prices("1101")[date.fromisoformat(sessions[0])] == Fraction(100)
    assert market.prices("2330")[date.fromisoformat(sessions[0])] == Fraction(100)
    # 6919: sessions[5..6] phantom bars omitted, sessions[0..4] divided by 10 -> 100
    assert date.fromisoformat(sessions[5]) not in market.prices("6919")
    assert market.prices("6919")[date.fromisoformat(sessions[0])] == Fraction(100)
    # 3001: halt window sessions[4..5] omitted, pre-reduction 29.6 adjusted via (29.6 - 3.3)/0.67 = 39.2537...
    assert date.fromisoformat(sessions[4]) not in market.prices("3001")
    adjusted_3001 = market.prices("3001")[date.fromisoformat(sessions[0])]
    assert abs(adjusted_3001 - Fraction(296 - 33, 10) * Fraction(1000, 670)) < Fraction(1, 10**12)
    # 3002: paid rights ratio 0.25 @ 50 on 250 -> pre-ex 250 * 0.84 = 210
    assert market.prices("3002")[date.fromisoformat(sessions[0])] == Fraction(210)
    assert "3002" in result["metadata"]["TW"]

    export = build_verification_export(snap)
    assert export.markets[0].market == "TW"


def test_board_transfer_stitches_supplement_while_emerging_ipo_omits_pre_listing_bars():
    sessions = _make_sessions(255)
    listed_mid = sessions[200]
    universe = [
        {"symbol": "5236", "name": "轉板測", "venue": "TSE", "listed_on": listed_mid, "source_master": "TWSE", "in_fugle_default_universe": True},
        {"symbol": "7799", "name": "興櫃新上市", "venue": "OTC", "listed_on": listed_mid, "source_master": "TPEx", "in_fugle_default_universe": True},
    ]
    plan = _checksummed_plan(universe, sessions, sessions[-1])
    supp_plan = build_supplement_plan(plan)
    retrieved = (tw_session_close(date.fromisoformat(sessions[-1])) + timedelta(hours=3)).isoformat()

    v1_records = {}
    for req in requests_for(plan, "prices"):
        payload = {"symbol": req["symbol"], "data": [{"date": d, "close": 50} for d in sessions if req["from"] <= d <= req["to"]]}
        v1_records[req["file"]] = _make_cached(payload, req["url"], retrieved)

    v2_records = {}
    for req in requests_for(supp_plan, "prices"):
        payload = {"symbol": req["symbol"], "data": [{"date": d, "close": 50} for d in sessions if req["from"] <= d <= req["to"]]}
        v2_records[req["file"]] = _make_cached(payload, req["url"], retrieved)

    stock_info = [
        {"stock_id": "5236", "type": "tpex", "date": "2026-07-18"},
        {"stock_id": "5236", "type": "twse", "date": "2026-11-13"},
        {"stock_id": "7799", "type": "emerging", "date": "2025-08-01"},
        {"stock_id": "7799", "type": "tpex", "date": "2026-11-13"},
    ]
    taiex = [("taiex-first", {"symbol": "IX0001", "data": [{"date": d, "close": 22000} for d in sessions]}, retrieved)]

    result = build_tw_verification_payload(
        plan,
        v1_records,
        taiex_sources=taiex,
        supplement_plan=supp_plan,
        supplement_records=v2_records,
        stock_info_rows=stock_info,
        raw_official_events=_empty_official_events(),
    )
    market = result["snapshot"].markets[0]
    q5236 = result["quality"]["rows"]["5236"]
    q7799 = result["quality"]["rows"]["7799"]

    assert market.instrument("5236").listed_on is None
    assert market.instrument("5236").history_start == date.fromisoformat(sessions[0])
    assert len(market.prices("5236")) == 255
    assert "board_transfer_prior_listing_unverified" in q5236["reason_codes"]

    assert market.instrument("7799").listed_on == date.fromisoformat(listed_mid)
    assert market.instrument("7799").history_start is None
    assert len(market.prices("7799")) == 255 - 200
    assert q7799["pre_listing_bars_omitted"] == 200


def test_absent_chunks_zero_quotes_and_non_session_listing_date_preserve_universe():
    sessions = _make_sessions(6)
    non_session = "2026-10-23"  # Must not appear in sessions below if sessions end e.g. 2026-10-30 with holiday gap
    sessions = ["2026-10-21", "2026-10-22", "2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30"]
    universe = [
        {"symbol": "4804", "name": "大略-KY", "venue": "OTC", "listed_on": "2015-12-09", "source_master": "TPEx", "in_fugle_default_universe": False},
        {"symbol": "6898", "name": "程曦資訊", "venue": "OTC", "listed_on": non_session, "source_master": "TPEx", "in_fugle_default_universe": True},
        {"symbol": "9999", "name": "零報價", "venue": "TSE", "listed_on": "2010-01-01", "source_master": "TWSE", "in_fugle_default_universe": True},
    ]
    plan = _checksummed_plan(universe, sessions, sessions[-1])
    retrieved = (tw_session_close(date.fromisoformat(sessions[-1])) + timedelta(hours=2)).isoformat()
    reqs = {r["symbol"]: r for r in requests_for(plan, "prices")}

    absent_proofs = {
        reqs["4804"]["file"]: {"request_url": reqs["4804"]["url"], "http_status": 404, "observed_at": retrieved, "price_verified": False},
    }
    price_records = {
        reqs["6898"]["file"]: _make_cached({"symbol": "6898", "data": [{"date": d, "close": 80} for d in sessions[2:]]}, reqs["6898"]["url"], retrieved),
        reqs["9999"]["file"]: _make_cached(
            {"symbol": "9999", "data": [{"date": sessions[0], "close": 0}, *[{"date": d, "close": 12} for d in sessions[1:]]]},
            reqs["9999"]["url"],
            retrieved,
        ),
    }
    taiex = [("taiex-first", {"symbol": "IX0001", "data": [{"date": d, "close": 23000} for d in sessions]}, retrieved)]
    stock_info = [{"stock_id": u["symbol"], "type": "twse", "date": "2026-10-30"} for u in universe]

    result = build_tw_verification_payload(
        plan,
        price_records,
        taiex_sources=taiex,
        absent_price_proofs=absent_proofs,
        stock_info_rows=stock_info,
        raw_official_events=_empty_official_events(),
    )
    market = result["snapshot"].markets[0]
    assert market.instrument("4804").listed_on == date(2015, 12, 9)
    assert len(market.prices("4804")) == 0
    assert market.instrument("6898").listed_on is None
    assert len(market.prices("6898")) == 0
    assert "6898" in result["quality"]["identity_conflict_symbols"]
    assert "listing_date_not_market_session" in result["quality"]["rows"]["6898"]["reason_codes"]
    assert result["quality"]["rows"]["9999"]["nonpositive_bar_sessions"] == [sessions[0]]
    assert "nonpositive_market_session_prices" in result["quality"]["rows"]["9999"]["reason_codes"]


def test_stock_day_evidence_filters_phantom_halt_bars():
    sessions = ["2026-04-28", "2026-05-04", "2026-05-05", "2026-05-11", "2026-06-18"]
    universe = [
        {"symbol": "1435", "name": "中福", "venue": "TSE", "listed_on": "1987-12-28", "source_master": "TWSE", "in_fugle_default_universe": True},
        {"symbol": "1589", "name": "永冠-KY", "venue": "TSE", "listed_on": "2012-04-27", "source_master": "TWSE", "in_fugle_default_universe": False},
    ]
    plan = _checksummed_plan(universe, sessions, sessions[-1])
    retrieved = (tw_session_close(date.fromisoformat(sessions[-1])) + timedelta(hours=2)).isoformat()
    price_records = {}
    for req in requests_for(plan, "prices"):
        price_records[req["file"]] = _make_cached(
            {"symbol": req["symbol"], "data": [{"date": d, "close": 15.0} for d in sessions]},
            req["url"],
            retrieved,
        )
    events = _empty_official_events()
    events["twse_stock_day_halt_evidence"] = {
        "1435_20260401": {"stat": "OK", "traded_roc_dates": ["115/04/28"]},
        "1435_20260501": {"stat": "很抱歉，沒有符合條件的資料!", "traded_roc_dates": []},
        "1435_20260601": {"stat": "OK", "traded_roc_dates": ["115/06/18"]},
        "1589_20260501": {"stat": "OK", "traded_roc_dates": ["115/05/04"]},  # 05/05 & 05/11 NOT traded!
    }
    taiex = [("taiex-first", {"symbol": "IX0001", "data": [{"date": d, "close": 24000} for d in sessions]}, retrieved)]
    stock_info = [{"stock_id": u["symbol"], "type": "twse", "date": "2026-06-18"} for u in universe]

    result = build_tw_verification_payload(
        plan,
        price_records,
        taiex_sources=taiex,
        stock_info_rows=stock_info,
        raw_official_events=events,
    )
    market = result["snapshot"].markets[0]
    assert set(market.prices("1435")) == {date(2026, 4, 28), date(2026, 6, 18)}
    assert date(2026, 5, 5) not in market.prices("1589")
    assert date(2026, 5, 11) not in market.prices("1589")
    assert date(2026, 5, 4) in market.prices("1589")
    assert result["quality"]["rows"]["1435"]["untrusted_bars_omitted"] == 3


def test_parse_tw_official_events_supports_7col_preferred_holiday_roll_and_exact_fractional_tpex():
    sessions = ["2026-07-09", "2026-07-13", "2026-07-14"]
    calendar = [date.fromisoformat(s) for s in sessions]
    events = _empty_official_events()
    events["twse_twt49u"]["data"] = [
        ["115/07/10", "1312A", "國喬特", "20.00", "18.50", "1.50", "權", "", "", "", "", "1312A,20260710"],
    ]
    events["twse_twt49u_details"] = {
        "1312A,20260710": {"data": [["1312A", "國喬特", "0 元", "", "0 股", "284.04 股", "14 元／股"]]},
    }
    events["tpex_exright_history"]["tables"][0]["data"] = [
        ["115/07/14", "2948", "寶陞", "30.00", "25.00", "5.00", "0", "5.00", "權", "", "", "", "", "0", "199.99998942", "0", "0", "0", "0", "0", "0"],
    ]
    events["tpex_revivt"]["tables"][0]["data"] = [
        ["115/07/14", "8444", "減資", "10.00", "20.00", "", "", "", "", "", "<table><tr><th>停止買賣日期:</th><td>115/07/01</td><th>每壹仟股換發新股票:</th><td>500</td><th>每股退還股款:</th><td>0</td><th>現金增資配股率:</th><td>NA</td></tr></table>"],
    ]

    parsed = parse_tw_official_events(events, calendar=calendar, as_of=calendar[-1])
    pref = parsed.actions["1312A"][0]
    assert pref.effective_date == date(2026, 7, 13)  # Holiday 07-10 rolled to 07-13
    assert pref.rights_shares_per_old_share == Fraction("0.28404")
    tpex_bonus = parsed.actions["2948"][0]
    assert isinstance(tpex_bonus, Action)
    assert tpex_bonus.new_shares == Fraction(1) + Fraction("199.99998942") / 1000
    assert (date(2026, 7, 1), date(2026, 7, 14)) in parsed.halt_windows["8444"]


def test_taiex_coverage_and_pre_close_guard_and_v1_v2_conflict_rejected():
    sessions = _make_sessions(4)
    universe = [
        {"symbol": "5236", "name": "凌陽創新", "venue": "TSE", "listed_on": sessions[-1], "source_master": "TWSE", "in_fugle_default_universe": True},
    ]
    plan = _checksummed_plan(universe, sessions, sessions[-1])
    supp_plan = build_supplement_plan(plan)
    retrieved = (tw_session_close(date.fromisoformat(sessions[-1])) + timedelta(hours=2)).isoformat()
    v1 = {r["file"]: _make_cached({"symbol": "5236", "data": [{"date": sessions[-1], "close": 100}]}, r["url"], retrieved)
          for r in requests_for(plan, "prices")}
    v2 = {r["file"]: _make_cached({"symbol": "5236", "data": [{"date": sessions[-1], "close": 99}]}, r["url"], retrieved)
          for r in requests_for(supp_plan, "prices")}
    stock_info = [{"stock_id": "5236", "type": "tpex", "date": "2026-07-01"}, {"stock_id": "5236", "type": "twse", "date": sessions[-1]}]

    with pytest.raises(ValueError, match="TAIEX"):
        build_tw_verification_payload(
            plan,
            v1,
            taiex_sources=[("taiex-first", {"symbol": "IX0001", "data": [{"date": sessions[0], "close": 23000}]}, retrieved)],
            stock_info_rows=stock_info,
            raw_official_events=_empty_official_events(),
        )

    with pytest.raises(ValueError, match="Conflicting"):
        build_tw_verification_payload(
            plan,
            v1,
            taiex_sources=[("taiex-first", {"symbol": "IX0001", "data": [{"date": d, "close": 23000} for d in sessions]}, retrieved)],
            supplement_plan=supp_plan,
            supplement_records=v2,
            stock_info_rows=stock_info,
            raw_official_events=_empty_official_events(),
        )


def test_load_tw_verification_snapshot_reads_private_cache(tmp_path):
    sessions = _make_sessions(4)
    src = tmp_path / "src"
    pdir = tmp_path / "prices"
    sdir = tmp_path / "supp"
    edir = tmp_path / "events"
    for d in (src, pdir, sdir, edir):
        d.mkdir(mode=0o700)

    universe = [
        {"symbol": "2330", "name": "台積電", "venue": "TSE", "listed_on": "1994-09-05", "source_master": "TWSE", "in_fugle_default_universe": True},
    ]
    plan = _checksummed_plan(universe, sessions, sessions[-1])
    save_private_json(src / "plan.json", plan)
    save_private_json(src / "stock-info.json", {"data": [{"stock_id": "2330", "type": "twse", "date": "2026-11-13"}]})

    taiex_payload = {"symbol": "IX0001", "data": [{"date": d, "close": 23500} for d in sessions]}
    save_private_json(src / "taiex-first.json", taiex_payload)
    save_private_json(src / "taiex-second.json", {"symbol": "IX0001", "data": []})
    t1_sha = hashlib.sha256((src / "taiex-first.json").read_bytes()).hexdigest()
    t2_sha = hashlib.sha256((src / "taiex-second.json").read_bytes()).hexdigest()
    save_private_json(src / "manifest.json", {
        "full_market_verified": False,
        "records": [
            {"request": "taiex-first", "sha256": t1_sha},
            {"request": "taiex-second", "sha256": t2_sha},
        ],
    })

    retrieved = (tw_session_close(date.fromisoformat(sessions[-1])) + timedelta(hours=3)).isoformat()
    for req in requests_for(plan, "prices"):
        raw = json.dumps({"symbol": "2330", "data": [{"date": d, "close": 900} for d in sessions]}).encode()
        save_private_json(pdir / req["file"], {
            "request_url": req["url"],
            "sha256": hashlib.sha256(raw).hexdigest(),
            "retrieved_at": retrieved,
            "raw_base64": base64.b64encode(raw).decode("ascii"),
        })

    for name, content in _empty_official_events().items():
        (edir / f"{name}.json").write_text(json.dumps(content), encoding="utf-8")

    result = load_tw_verification_snapshot(src, pdir, events_dir=edir)
    assert result["snapshot"].markets[0].prices("2330")[date.fromisoformat(sessions[-1])] == Fraction(900)


def test_tpex_spendi_history_records_official_halts_and_exposes_halt_missing_notes():
    sessions = _make_sessions(6)
    calendar = [date.fromisoformat(s) for s in sessions]
    universe = [
        {"symbol": "1788", "name": "杏昌", "venue": "OTC", "listed_on": "2001-01-01", "source_master": "TPEx", "in_fugle_default_universe": True},
        {"symbol": "4174", "name": "浩鼎", "venue": "OTC", "listed_on": "2015-03-23", "source_master": "TPEx", "in_fugle_default_universe": False},
    ]
    plan = _checksummed_plan(universe, sessions, sessions[-1])
    retrieved = (tw_session_close(date.fromisoformat(sessions[-1])) + timedelta(hours=3)).isoformat()
    reqs = {r["symbol"]: r for r in requests_for(plan, "prices")}
    price_records = {
        reqs["1788"]["file"]: _make_cached(
            {"symbol": "1788", "data": [{"date": d, "close": 120.0} for d in sessions]},
            reqs["1788"]["url"],
            retrieved,
        ),
        reqs["4174"]["file"]: _make_cached(
            {"symbol": "4174", "data": [{"date": d, "close": 50.0} for d in sessions[:-1]]},
            reqs["4174"]["url"],
            retrieved,
        ),
    }

    def _roc_compact(iso_day: str) -> str:
        d = date.fromisoformat(iso_day)
        return f"{d.year - 1911}{d.month:02d}{d.day:02d}"

    events = _empty_official_events()
    events["tpex_spendi_history"] = [
        {"SecuritiesCompanyCode": "1788", "DateOfSuspendedTrading": _roc_compact(sessions[1]), "TimeOfSuspendedTrading": "080000", "DateOfResumedTrading": "", "TimeOfResumedTrading": ""},
        {"SecuritiesCompanyCode": "1788", "DateOfSuspendedTrading": "", "TimeOfSuspendedTrading": "", "DateOfResumedTrading": _roc_compact(sessions[3]), "TimeOfResumedTrading": "080000"},
        {"SecuritiesCompanyCode": "4174", "DateOfSuspendedTrading": _roc_compact(sessions[-1]), "TimeOfSuspendedTrading": "080000", "DateOfResumedTrading": "", "TimeOfResumedTrading": ""},
    ]

    parsed = parse_tw_official_events(events, calendar=calendar, as_of=calendar[-1])
    assert (calendar[1], calendar[3]) in parsed.halt_windows["1788"]
    assert (calendar[-1], calendar[-1] + timedelta(days=1)) in parsed.halt_windows["4174"]

    result = build_tw_verification_payload(
        plan,
        price_records,
        taiex_sources=[("taiex-first", {"symbol": "IX0001", "data": [{"date": d, "close": 23000} for d in sessions]}, retrieved)],
        stock_info_rows=[{"stock_id": u["symbol"], "type": "tpex", "date": sessions[-1]} for u in universe],
        raw_official_events=events,
    )
    market = result["snapshot"].markets[0]
    assert date.fromisoformat(sessions[1]) not in market.prices("1788")
    assert date.fromisoformat(sessions[2]) not in market.prices("1788")
    assert date.fromisoformat(sessions[3]) in market.prices("1788")
    assert result["quality"]["rows"]["1788"]["halt_phantom_bars_excluded"] == [sessions[1], sessions[2]]

    q4174 = result["quality"]["rows"]["4174"]
    assert q4174["missing_bar_sessions"] == [sessions[-1]]
    assert q4174["official_halt_missing_sessions"] == [sessions[-1]]
    assert "official_trading_halt_missing_sessions" in q4174["reason_codes"]
    assert "missing_market_session_prices" not in q4174["reason_codes"]
    notes4174 = "；".join(result["metadata"]["TW"]["4174"]["notes"])
    assert "官方暫停交易缺日" in notes4174
    assert "缺少報價" not in notes4174


def test_taiex_loader_prefers_manifest_retrieved_at_over_filesystem_mtime(tmp_path):
    import os
    from daily_stock_report.market_data.tw_verification_snapshot import _load_taiex_from_source

    src = tmp_path / "tw-source"
    src.mkdir(mode=0o700)
    taiex_path = src / "taiex-first.json"
    save_private_json(taiex_path, {"symbol": "IX0001", "data": [{"date": "2026-11-19", "close": 23000}]})
    sha = hashlib.sha256(taiex_path.read_bytes()).hexdigest()
    pinned_ts = "2026-11-19T06:05:00+00:00"
    manifest = {"records": [{"request": "taiex-first", "sha256": sha, "retrieved_at": pinned_ts}]}

    os.utime(taiex_path, (1700000000, 1700000000))
    first = _load_taiex_from_source(src, manifest)
    os.utime(taiex_path, (1800000000, 1800000000))
    second = _load_taiex_from_source(src, manifest)
    assert first[0][2]["retrieved_at"] == pinned_ts
    assert second[0][2]["retrieved_at"] == pinned_ts
