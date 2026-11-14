"""Tests for fine-grained sector strength ranking and notification summary projection."""

from datetime import date
from fractions import Fraction
import json

import pytest

from daily_stock_report.models import ScoreResult
from daily_stock_report.notifications import (
    ReportError,
    build_report,
    gmail_preview,
    line_batches,
    notion_batches,
    notion_daily_page_plan,
)
from daily_stock_report.sectors import (
    MarketSectorSummary,
    SectorTaxonomy,
    format_sector_summary_lines,
    rank_market_sectors,
    sector_summary_from_dict,
    sector_summary_to_dict,
)
from daily_stock_report.strategy_config import default_settings
from daily_stock_report.verification import (
    MovingAverageColumns,
    RsLineHistory,
    VerificationMarket,
    VerificationSecurity,
)
from daily_stock_report.webapp.evaluation import evaluate_settings


def _row(
    symbol: str,
    *,
    close: int | Fraction | None,
    sma50: int | Fraction | None,
    sma150: int | Fraction | None,
    sma200: int | Fraction | None,
    pr: int | None,
    history: int = 320,
    periods: tuple[int, ...] = (63, 126, 189, 252),
) -> VerificationSecurity:
    ma = MovingAverageColumns(
        sma50=None if sma50 is None else Fraction(sma50),
        sma150=None if sma150 is None else Fraction(sma150),
        sma200=None if sma200 is None else Fraction(sma200),
        above_50_150=(sma50 > sma150) if (sma50 is not None and sma150 is not None) else None,
        above_50_200=(sma50 > sma200) if (sma50 is not None and sma200 is not None) else None,
        above_150_200=(sma150 > sma200) if (sma150 is not None and sma200 is not None) else None,
        reason_codes=(),
    )
    score = ScoreResult(
        symbol=symbol,
        history_sessions=history,
        periods=periods if pr is not None else (),
        weights=tuple(Fraction(1, len(periods)) for _ in periods) if pr is not None and periods else (),
        raw=Fraction(1, 10) if pr is not None else None,
        sorting_score="0.100000000000" if pr is not None else None,
        score_status="scored" if pr is not None else "insufficient_history",
    )
    rs_line = RsLineHistory(
        ever_new_high=True,
        latest_confirmed_date=date(2026, 11, 13),
        checked_sessions=63,
        requested_sessions=63,
        window_complete=True,
        reason_codes=(),
    )
    return VerificationSecurity(
        symbol=symbol,
        close=None if close is None else Fraction(close),
        moving_averages=ma,
        score=score,
        pr=pr,
        ranking_status="complete" if pr is not None else "insufficient_history",
        rs_line=rs_line,
    )


def test_rank_market_sectors_applies_strong_threshold_min_members_and_exact_composite():
    rows = []
    symbol_sectors: dict[str, tuple[str, ...]] = {}

    # 1. 記憶體: 5 stocks, all PR > 80? Wait: 4 strong (PR 85..95 & aligned), 1 weak (PR=80 strict boundary -> not strong!)
    # strong_ratio = 4/5 = 0.80 -> *100 = 80; avg_pr = (95+90+85+82+80)/5 = 432/5 = 86.4
    # composite = (80 + 86.4) / 2 = 83.2
    for idx, pr in enumerate((95, 90, 85, 82, 80), start=1):
        sym = f"MEM{idx}"
        rows.append(_row(sym, close=120, sma50=110, sma150=100, sma200=90, pr=pr))
        symbol_sectors[sym] = ("memory",) if idx != 1 else ("memory", "wafer")

    # 2. 散熱: 5 stocks, 5 strong (100%, avg PR 92 -> composite = (100+92)/2 = 96.0)
    for idx, pr in enumerate((99, 96, 92, 88, 85), start=1):
        sym = f"THM{idx}"
        rows.append(_row(sym, close=130, sma50=120, sma150=110, sma200=100, pr=pr))
        symbol_sectors[sym] = ("thermal",)

    # 3. 功率元件: 5 stocks, 3 aligned+PR>80, 1 unaligned (close==sma50 -> not strong!), 1 PR>80 missing sma200 -> not strong!
    # Also 1 halted stock (pr=None) should count in total_members=6, NOT eligible_members=5!
    pwr_specs = [
        ("PWR1", 100, 90, 80, 70, 94),   # strong
        ("PWR2", 100, 90, 80, 70, 90),   # strong
        ("PWR3", 100, 90, 80, 70, 84),   # strong
        ("PWR4", 100, 100, 80, 70, 88),  # close == sma50 -> NOT strong
        ("PWR5", 100, 90, 80, None, 86), # missing sma200 -> NOT strong (still eligible PR!)
        ("PWR6", None, None, None, None, None),  # halted / insufficient -> excluded from eligible
    ]
    for sym, c, s50, s150, s200, pr in pwr_specs:
        rows.append(_row(sym, close=c, sma50=s50, sma150=s150, sma200=s200, pr=pr))
        symbol_sectors[sym] = ("power",)

    # 4. 小族群 (<5 eligible): only 4 eligible stocks (all 99!), plus 1 with pr=None -> must be EXCLUDED from top_sectors!
    for idx in range(1, 5):
        sym = f"TINY{idx}"
        rows.append(_row(sym, close=150, sma50=140, sma150=130, sma200=120, pr=99))
        symbol_sectors[sym] = ("tiny",)
    rows.append(_row("TINY5", close=None, sma50=None, sma150=None, sma200=None, pr=None))
    symbol_sectors["TINY5"] = ("tiny",)

    # 5-7: Three more valid 5-member sectors so total qualified = 6 and top 5 truncates the 6th!
    for sec_id, base_pr in (("s4", 60), ("s5", 50), ("s6", 40), ("wafer_fill", 10)):
        if sec_id == "wafer_fill":
            for idx in range(1, 5):  # wafer already has MEM1 (95) -> 5 total
                sym = f"WF{idx}"
                rows.append(_row(sym, close=100, sma50=110, sma150=120, sma200=130, pr=30))
                symbol_sectors[sym] = ("wafer",)
            continue
        for idx in range(1, 6):
            sym = f"{sec_id.upper()}_{idx}"
            rows.append(_row(sym, close=100, sma50=110, sma150=120, sma200=130, pr=base_pr))
            symbol_sectors[sym] = (sec_id,)

    market = VerificationMarket(
        market="TW",
        as_of=date(2026, 11, 13),
        benchmark="TAIEX",
        universe_id="tw-test",
        universe_version="1",
        ranking_status="complete",
        stock_count=len(rows),
        ranked_count=sum(1 for r in rows if r.pr is not None),
        rows=tuple(rows),
    )
    taxonomy = SectorTaxonomy(
        market="TW",
        version="test-v1",
        source="fixture",
        symbol_sectors=symbol_sectors,
        sector_names={
            "memory": "記憶體",
            "thermal": "散熱",
            "power": "功率元件",
            "tiny": "小型題材(<5)",
            "wafer": "晶圓製造",
            "s4": "族群四",
            "s5": "族群五",
            "s6": "族群六",
        },
    )

    summary = rank_market_sectors(market, taxonomy)
    assert isinstance(summary, MarketSectorSummary)
    assert summary.evaluated_groups == 8
    assert summary.qualified_groups == 7
    assert [row.sector_id for row in summary.top_sectors] == ["thermal", "memory", "power", "wafer", "s4"]
    assert [row.rank for row in summary.top_sectors] == [1, 2, 3, 4, 5]

    thermal = summary.top_sectors[0]
    assert thermal.composite_score == Fraction(96, 1)
    assert thermal.strong_members == 5 and thermal.eligible_members == 5

    memory = summary.top_sectors[1]
    assert memory.strong_members == 4 and memory.eligible_members == 5
    assert memory.strong_ratio == Fraction(4, 5)
    assert memory.average_pr == Fraction(432, 5)
    assert memory.composite_score == Fraction(416, 5)  # 83.2

    power = summary.top_sectors[2]
    assert power.total_members == 6 and power.eligible_members == 5
    assert power.strong_members == 3  # strict close>sma50 and non-None sma200 enforced
    assert power.average_pr == Fraction(94 + 90 + 84 + 88 + 86, 5)

    # Partial coverage disclosed because 2 rows had pr=None (eligible < total)
    assert summary.is_partial_coverage is True
    assert summary.eligible_securities == summary.total_securities - 2


def test_rank_market_sectors_discloses_unclassified_and_empty_qualified_state():
    rows = tuple(_row(f"US{i}", close=50, sma50=40, sma150=30, sma200=20, pr=90) for i in range(1, 5))
    market = VerificationMarket(
        market="US",
        as_of=date(2026, 11, 12),
        benchmark="QQQ",
        universe_id="us-test",
        universe_version="1",
        ranking_status="blocked_incomplete",
        stock_count=4,
        ranked_count=0,
        rows=rows,
    )
    taxonomy = SectorTaxonomy(
        market="US",
        version="us-v1",
        source="fixture",
        symbol_sectors={"US1": ("semi",), "US2": ("semi",)},
        sector_names={"semi": "Semiconductors"},
        unmapped_symbols=("US3", "US4"),
    )

    summary = rank_market_sectors(market, taxonomy)
    assert summary.top_sectors == ()
    assert summary.qualified_groups == 0
    assert summary.classified_securities == 2
    assert summary.is_partial_coverage is True
    lines = format_sector_summary_lines((summary,))
    joined = "\n".join(lines)
    assert "僅含已覆蓋" in joined or "非全市場" in joined
    assert "尚無有效成分股達 5 檔" in joined


def test_sector_summary_round_trip_and_notification_report_projection():
    rows = tuple(_row(f"TW{i}", close=120, sma50=110, sma150=100, sma200=90, pr=91) for i in range(1, 6))
    market = VerificationMarket(
        market="TW",
        as_of=date(2026, 11, 13),
        benchmark="TAIEX",
        universe_id="tw-test",
        universe_version="1",
        ranking_status="complete",
        stock_count=5,
        ranked_count=5,
        rows=rows,
    )
    taxonomy = SectorTaxonomy(
        market="TW",
        version="tw-v1",
        source="ic.tpex",
        symbol_sectors={f"TW{i}": ("mem",) for i in range(1, 6)},
        sector_names={"mem": "記憶體"},
    )
    summary = rank_market_sectors(market, taxonomy)
    encoded = sector_summary_to_dict(summary)
    round_tripped = sector_summary_from_dict(encoded)
    assert round_tripped == summary

    base_result = evaluate_settings(default_settings())
    report_without = build_report(
        run_id="00000000-0000-0000-0000-000000000123",
        name="每日清單",
        revision=1,
        run_day=date(2026, 11, 13),
        build_ref="tests",
        result=base_result,
    )
    report_with = build_report(
        run_id="00000000-0000-0000-0000-000000000123",
        name="每日清單",
        revision=1,
        run_day=date(2026, 11, 13),
        build_ref="tests",
        result=base_result,
        sector_summary=(summary,),
    )

    assert "記憶體" in report_with.text and "各族群強勢比較" in report_with.text
    assert "記憶體" in report_with.introduction
    assert "記憶體" not in report_without.text
    assert "記憶體" in "".join(m["text"] for b in line_batches(report_with) for m in b)
    assert "記憶體" in "".join(
        blk["paragraph"]["rich_text"][0]["text"]["content"] for b in notion_batches(report_with) for blk in b
    )
    plan = notion_daily_page_plan(report_with)
    assert "記憶體" in json.dumps(plan["page"], ensure_ascii=False)
    assert gmail_preview(report_with)["raw"]

    with pytest.raises(ReportError):
        build_report(
            run_id="00000000-0000-0000-0000-000000000123",
            name="每日清單",
            revision=1,
            run_day=date(2026, 11, 13),
            build_ref="tests",
            result=base_result,
            sector_summary="bad",
        )


def test_rank_market_sectors_validates_inputs():
    market = VerificationMarket(
        market="TW",
        as_of=date(2026, 11, 13),
        benchmark="TAIEX",
        universe_id="tw-test",
        universe_version="1",
        ranking_status="complete",
        stock_count=0,
        ranked_count=0,
        rows=(),
    )
    tax = SectorTaxonomy("TW", "1", "src", {}, {})
    with pytest.raises(ValueError):
        rank_market_sectors(market, tax, min_members=0)
    with pytest.raises(ValueError):
        rank_market_sectors(market, tax, top_n=0)
    with pytest.raises(ValueError):
        rank_market_sectors(market, SectorTaxonomy("US", "1", "src", {}, {}))


def test_rank_market_sectors_treats_ranked_market_as_full_pr_without_false_partial_note():
    rows = tuple(_row(f"TW{i}", close=120, sma50=110, sma150=100, sma200=90, pr=92) for i in range(1, 6))
    market = VerificationMarket(
        market="TW",
        as_of=date(2026, 11, 13),
        benchmark="IX0001",
        universe_id="tw-test",
        universe_version="1",
        ranking_status="ranked",
        stock_count=5,
        ranked_count=5,
        rows=rows,
    )
    taxonomy = SectorTaxonomy(
        market="TW",
        version="tw-v1",
        source="ic.tpex",
        symbol_sectors={f"TW{i}": ("mem",) for i in range(1, 6)},
        sector_names={"mem": "記憶體"},
    )
    summary = rank_market_sectors(market, taxonomy)
    assert summary.is_partial_coverage is False
    assert summary.coverage_notes == ()
    assert len(summary.top_sectors) == 1
    assert summary.top_sectors[0].sector_name == "記憶體"


def test_rank_market_sectors_uses_sample_prs_when_blocked_and_discloses_partial():
    rows = (
        *(_row(f"THM{i}", close=130, sma50=120, sma150=110, sma200=100, pr=None) for i in range(1, 6)),
        *(_row(f"MEM{i}", close=120, sma50=110, sma150=100, sma200=90, pr=None) for i in range(1, 6)),
        _row("MEM6", close=100, sma50=110, sma150=100, sma200=90, pr=None),  # stopped / missing PR
    )
    market = VerificationMarket(
        market="TW",
        as_of=date(2026, 11, 13),
        benchmark="IX0001",
        universe_id="tw-test",
        universe_version="1",
        ranking_status="blocked_incomplete",
        stock_count=11,
        ranked_count=0,
        rows=rows,
    )
    symbol_sectors = {f"THM{i}": ("thermal",) for i in range(1, 6)}
    symbol_sectors.update({f"MEM{i}": ("memory",) for i in range(1, 7)})
    taxonomy = SectorTaxonomy(
        market="TW",
        version="tw-v1",
        source="ic.tpex",
        symbol_sectors=symbol_sectors,
        sector_names={"thermal": "散熱", "memory": "記憶體"},
    )
    sample_prs = {
        "THM1": 99, "THM2": 96, "THM3": 92, "THM4": 88, "THM5": 85,  # 5/5 strong, avg 92 -> 96.0
        "MEM1": 95, "MEM2": 90, "MEM3": 85, "MEM4": 82, "MEM5": 80,  # 4/5 strong, avg 86.4 -> 83.2
    }

    summary = rank_market_sectors(market, taxonomy, sample_prs=sample_prs)
    assert summary.qualified_groups == 2
    assert summary.eligible_securities == 10
    assert summary.is_partial_coverage is True
    assert any("blocked_incomplete" in note for note in summary.coverage_notes)
    assert [row.sector_id for row in summary.top_sectors] == ["thermal", "memory"]
    assert summary.top_sectors[0].composite_score == Fraction(96, 1)
    assert summary.top_sectors[1].composite_score == Fraction(416, 5)

    for bad_pr in (0, 100, True, "90"):
        with pytest.raises(ValueError):
            rank_market_sectors(market, taxonomy, sample_prs={"THM1": bad_pr})
