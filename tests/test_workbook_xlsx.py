"""Tests for standalone openpyxl .xlsx multi-sheet workbook export."""

from datetime import date, datetime, timezone
from fractions import Fraction
import json

import openpyxl
import pytest

from daily_stock_report.sectors import SectorTaxonomy, rank_market_sectors
from daily_stock_report.verification import (
    MovingAverageColumns,
    RsLineHistory,
    VerificationExport,
    VerificationMarket,
    VerificationSecurity,
)
from daily_stock_report.models import ScoreResult
from daily_stock_report.workbook_xlsx import STOCK_HEADERS, export_verification_xlsx


def _sec(
    symbol: str,
    *,
    close: str | None = "120.5",
    sma50: str | None = "110",
    sma150: str | None = "100",
    sma200: str | None = "90",
    pr: int | None = 92,
    high_3m: bool | None = True,
    high_date: date | None = date(2026, 11, 10),
    checked: int = 63,
    score_status: str = "computed",
) -> VerificationSecurity:
    ma = MovingAverageColumns(
        sma50=None if sma50 is None else Fraction(sma50),
        sma150=None if sma150 is None else Fraction(sma150),
        sma200=None if sma200 is None else Fraction(sma200),
        above_50_150=(Fraction(sma50) > Fraction(sma150)) if sma50 and sma150 else None,
        above_50_200=(Fraction(sma50) > Fraction(sma200)) if sma50 and sma200 else None,
        above_150_200=(Fraction(sma150) > Fraction(sma200)) if sma150 and sma200 else None,
        reason_codes=() if sma200 else ("insufficient_sma200_history",),
    )
    score = ScoreResult(
        symbol=symbol,
        history_sessions=300 if pr is not None or score_status == "computed" else 40,
        periods=(63, 126, 189, 252) if score_status == "computed" else (),
        weights=(Fraction(2, 5), Fraction(1, 5), Fraction(1, 5), Fraction(1, 5)) if score_status == "computed" else (),
        raw=Fraction(1, 5) if score_status == "computed" else None,
        sorting_score="0.200000000000" if score_status == "computed" else None,
        score_status=score_status,
    )
    rs_line = RsLineHistory(
        ever_new_high=high_3m,
        latest_confirmed_date=high_date,
        checked_sessions=checked,
        requested_sessions=63,
        window_complete=checked == 63,
        reason_codes=() if checked == 63 else ("insufficient_rs_line_history",),
    )
    return VerificationSecurity(
        symbol=symbol,
        close=None if close is None else Fraction(close),
        moving_averages=ma,
        score=score,
        pr=pr,
        ranking_status="ranked" if pr is not None else "blocked_incomplete",
        rs_line=rs_line,
        listed_on=date(2020, 1, 2),
    )


def test_export_verification_xlsx_writes_three_sheets_tw_first_filters_and_top5_sectors(tmp_path):
    # Input intentionally puts US before TW to verify exporter orders TW upfront.
    tw_rows = tuple(_sec(f"TW{i}", pr=None) for i in range(1, 6)) + (_sec("=DANGER", pr=None, sma200=None, high_3m=False, high_date=None),)
    tw_market = VerificationMarket(
        market="TW",
        as_of=date(2026, 11, 13),
        benchmark="IX0001",
        universe_id="tw-u",
        universe_version="1",
        ranking_status="blocked_incomplete",
        stock_count=len(tw_rows),
        ranked_count=0,
        rows=tw_rows,
    )
    us_market = VerificationMarket(
        market="US",
        as_of=date(2026, 11, 12),
        benchmark="QQQ",
        universe_id="us-u",
        universe_version="1",
        ranking_status="insufficient_population",
        stock_count=1,
        ranked_count=0,
        rows=(_sec("NVDA", pr=None),),
    )
    export = VerificationExport(
        snapshot_id="test-snap-1",
        is_demo=False,
        schema_version="4",
        price_basis="split-adjusted-price-v1",
        cutoff=datetime(2026, 11, 13, 15, 0, tzinfo=timezone.utc),
        scope="declared_snapshot_universe",
        markets=(us_market, tw_market),
    )
    tw_tax = SectorTaxonomy(
        market="TW",
        version="tw-v1",
        source="ic.tpex",
        symbol_sectors={f"TW{i}": ("thermal", "memory") for i in range(1, 6)},
        sector_names={"thermal": "散熱", "memory": "記憶體"},
        unmapped_symbols=("=DANGER",),
    )
    tw_sample_prs = {f"TW{i}": 90 + i for i in range(1, 6)}
    tw_summary = rank_market_sectors(tw_market, tw_tax, sample_prs=tw_sample_prs)

    metadata = {
        "TW": {
            "TW1": {"name": "奇鋐", "venue": "TSE", "notes": ["上市正常"]},
            "=DANGER": {"name": "=HYPERLINK(\"x\")", "venue": "+OTC", "notes": ["note-a"]},
        },
        "US": {"NVDA": {"name": "NVIDIA", "venue": "XNAS", "notes": ["@formula"]}},
    }

    out = tmp_path / "daily-report.xlsx"
    receipt = export_verification_xlsx(
        export,
        out,
        metadata=metadata,
        taxonomies={"TW": tw_tax},
        sector_summaries=(tw_summary,),
        sample_prs={"TW": tw_sample_prs},
    )

    assert out.exists()
    assert len(receipt["sha256"]) == 64
    assert receipt["sheets"] == ["每日總覽＆前5強族群", "台股", "美股"]

    wb = openpyxl.load_workbook(out, data_only=False)
    assert wb.sheetnames == ["每日總覽＆前5強族群", "台股", "美股"]

    # Sheet 1 contains Top 5 sector names and benchmark summary.
    s1_text = "\n".join(
        " ".join(str(cell.value) for cell in row if cell.value is not None)
        for row in wb["每日總覽＆前5強族群"].iter_rows()
    )
    assert "台股" in s1_text and "美股" in s1_text
    assert "散熱" in s1_text and "記憶體" in s1_text
    assert "IX0001" in s1_text and "QQQ" in s1_text

    # Sheet 2: 台股 headers, frozen panes, auto filter, exact formula escaping, and sample PR column.
    tw_ws = wb["台股"]
    assert [cell.value for cell in tw_ws[1]] == list(STOCK_HEADERS)
    assert tw_ws.freeze_panes == "A2"
    assert tw_ws.auto_filter.ref == f"A1:V{1 + len(tw_rows)}"

    rows_by_sym = {tw_ws.cell(r, 1).value: [tw_ws.cell(r, c).value for c in range(1, 23)] for r in range(2, 2 + len(tw_rows))}
    r1 = rows_by_sym["TW1"]
    assert r1[20] == "個股"
    assert isinstance(r1[21], int)
    assert r1[1] == "奇鋐"
    assert r1[2] == "上市"
    assert r1[3] == "記憶體、散熱"
    assert r1[4] == 120.5
    assert r1[8] == "是"
    assert r1[11] == "資料不足"  # Official full-market PR stayed blocked
    assert r1[12] == 91  # Sample PR shown separately without fabricating full PR
    assert r1[14] == "是"
    assert isinstance(r1[15], datetime)

    rdanger = rows_by_sym["'=DANGER"]
    assert rdanger[1] == "'=HYPERLINK(\"x\")"
    assert rdanger[2] == "'+OTC"
    assert rdanger[3] == "未歸類"
    assert "note-a" in rdanger[19]

    us_ws = wb["美股"]
    assert us_ws.cell(2, 1).value == "NVDA"
    assert us_ws.cell(2, 20).value == "'@formula"


def test_export_verification_xlsx_rejects_empty_or_invalid_inputs(tmp_path):
    empty_export = VerificationExport(
        snapshot_id="empty",
        is_demo=True,
        schema_version="4",
        price_basis="split-adjusted-price-v1",
        cutoff=datetime(2026, 11, 13, 15, 0, tzinfo=timezone.utc),
        scope="declared_snapshot_universe",
        markets=(),
    )
    with pytest.raises(ValueError):
        export_verification_xlsx(empty_export, tmp_path / "bad.xlsx")
