"""Standalone openpyxl multi-sheet .xlsx exporter for verified TW/US screening results."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from fractions import Fraction
import hashlib
import math
import os
from pathlib import Path
import tempfile

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .sectors import MarketSectorSummary, SectorTaxonomy
from .verification import PURE_EQUITY_KINDS, VerificationExport, VerificationMarket, VerificationSecurity
from .verification_mvp import sample_rankings

SUMMARY_SHEET_NAME = "每日總覽＆前5強族群"
STOCK_HEADERS: tuple[str, ...] = (
    "股票代碼",
    "名稱",
    "上市櫃／交易所",
    "細粒度族群",
    "收盤價",
    "SMA50",
    "SMA150",
    "SMA200",
    "50 > 150",
    "50 > 200",
    "150 > 200",
    "PR（1–99）",
    "樣本PR（僅供參考）",
    "PR期間（交易日）",
    "近3月RS線曾創年高",
    "最近可確認創高日",
    "可判斷日數",
    "63日窗口完整",
    "PR狀態",
    "資料說明",
    "類型",
    "純個股 PR（對照）",
)

_MARKET_PRIORITY = {"TW": 0, "US": 1}
_MARKET_LABELS = {"TW": "台股", "US": "美股"}
_VENUE_LABELS = {
    "TWSE": "上市",
    "TSE": "上市",
    "TPEx": "上櫃",
    "OTC": "上櫃",
    "TIB": "上市（創新板）",
    "ESB": "興櫃",
    "emerging": "興櫃",
    "XNAS": "Nasdaq",
    "XNYS": "NYSE",
    "XASE": "NYSE American",
    "ARCX": "NYSE Arca",
    "BATS": "Cboe BZX",
}
_KIND_LABELS = {
    "common_stock": "個股",
    "stock": "個股",
    "adr": "ADR",
    "reit": "REIT",
    "etf": "ETF",
    "etv": "ETV",
    "ets": "ETS",
    "etn": "ETN",
    "fund": "基金",
    "pfd": "特別股",
    "sp": "結構債",
    "emerging": "興櫃",
    "index": "指數",
}
_PR_STATUS_LABELS = {
    "ranked": "已排名",
    "blocked_incomplete": "來源不完整",
    "insufficient_history": "歷史不足",
    "insufficient_population": "排名樣本不足",
}
_REASON_LABELS = {
    "insufficient_sma50_history": "50日歷史不足",
    "insufficient_sma150_history": "150日歷史不足",
    "insufficient_sma200_history": "200日歷史不足",
    "missing_sma50_price": "50日價格缺漏",
    "missing_sma150_price": "150日價格缺漏",
    "missing_sma200_price": "200日價格缺漏",
    "missing_benchmark": "未設定大盤",
    "insufficient_rs_line_history": "RS線歷史不足",
    "missing_rs_line_price": "RS線窗口價格缺漏",
    "missing_series": "缺少價格序列",
    "missing_required_bar": "PR期間價格缺漏",
    "insufficient_history": "不足64個交易日，暫無PR",
    "unverified_listing_history": "上市歷史尚未確認，不能當新股計算PR",
    "insufficient_observed_history": "已知為舊股，觀測期間不足一年",
}

_HEADER_FONT = Font(bold=True, color="0F172A")
_TITLE_FONT = Font(bold=True, size=13, color="0F172A")
_SECTION_FONT = Font(bold=True, size=11, color="1E293B")
_HEADER_FILL = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")


def _literal(value: object) -> str:
    if not isinstance(value, str) or len(value) > 4000:
        raise ValueError("Invalid workbook text cell")
    cleaned = "".join(ch if (ch >= " " or ch == "\t") and ch != "\x7f" else " " for ch in value)
    if cleaned.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + cleaned
    return cleaned


def _numeric(value: Fraction | None) -> float | str:
    if value is None:
        return "資料不足"
    num = float(value)
    if not math.isfinite(num):
        raise ValueError("Non-finite numeric value in verification export")
    return num


def _flag(value: bool | None) -> str:
    if value is None:
        return "資料不足"
    if type(value) is not bool:
        raise ValueError("Invalid boolean flag in verification export")
    return "是" if value else "否"


def _row_notes(
    row: VerificationSecurity,
    market: VerificationMarket,
    info: Mapping,
) -> str:
    notes: list[str] = []
    for code in (*row.moving_averages.reason_codes, *row.rs_line.reason_codes, *row.score.reason_codes):
        notes.append(_REASON_LABELS.get(code, code))
    if market.ranking_status == "blocked_incomplete" and row.score.score_status == "computed":
        notes.append("本市場有其他股票資料缺漏，正式全市場PR暫停排名")
    if row.score.missing_dates:
        preview = "、".join(d.isoformat() for d in row.score.missing_dates[:3])
        suffix = f" 等{len(row.score.missing_dates)}日" if len(row.score.missing_dates) > 3 else ""
        notes.append(f"PR缺價日期：{preview}{suffix}")
    for note in info.get("notes", ()) or ():
        if isinstance(note, str) and note.strip():
            notes.append(note)
    deduped = list(dict.fromkeys(notes))
    return _literal("；".join(deduped) if deduped else "—")


def _style_header_row(ws, row_idx: int, col_count: int) -> None:
    for col_idx in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col_idx)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _populate_summary_sheet(
    ws,
    export: VerificationExport,
    ordered_markets: Sequence[VerificationMarket],
    summaries_by_market: Mapping[str, MarketSectorSummary],
    sample_prs: Mapping[str, Mapping[str, int]],
) -> None:
    basis_label = (
        "股本事件還原價（排除現金股利還原）"
        if export.price_basis == "split-adjusted-price-v1"
        else export.price_basis
    )
    mode_label = "合成測試（非真實市場）" if export.is_demo else "實盤驗證快照（詳見各欄資料品質）"

    ws.append([_literal("台美股每日篩選驗證總覽＆前 5 強細粒度族群")])
    ws.cell(1, 1).font = _TITLE_FONT
    ws.append(["快照代碼", _literal(export.snapshot_id), "價格口徑", _literal(basis_label)])
    ws.append(["產出模式", _literal(mode_label), "資料截止", _literal(export.cutoff.isoformat())])
    ws.append([])

    ws.append(["市場概況"])
    ws.cell(ws.max_row, 1).font = _SECTION_FONT
    overview_headers = [
        "市場",
        "基準指數",
        "行情基準日",
        "納入檔數",
        "可算RS指標數",
        "正式PR狀態",
        "正式已排名數",
        "樣本PR數（僅供參考）",
        "資料邊界說明",
    ]
    ws.append(overview_headers)
    _style_header_row(ws, ws.max_row, len(overview_headers))

    for market in ordered_markets:
        computed_n = sum(1 for r in market.rows if r.score.score_status == "computed")
        sample_n = len(sample_prs.get(market.market, {}))
        market_note = (
            "正式全市場混排PR已完成（全納排標的一併計入分母，工作表末欄附純個股 PR 對照）"
            if market.ranking_status == "ranked"
            else "部分標的缺價／停牌／上市日待核對，正式全市場PR暫鎖；樣本PR於可計算混排池內排序（工作表末欄附純個股 PR 對照）"
        )
        ws.append(
            [
                _MARKET_LABELS.get(market.market, market.market),
                _literal(market.benchmark or "未設定"),
                market.as_of,
                market.stock_count,
                computed_n,
                _PR_STATUS_LABELS.get(market.ranking_status, market.ranking_status),
                market.ranked_count,
                sample_n,
                _literal(market_note),
            ]
        )
        ws.cell(ws.max_row, 3).number_format = "yyyy-mm-dd"

    sector_headers = [
        "名次",
        "細粒度族群",
        "有效成分股",
        "總成分股",
        "強勢股數（PR>80且close>50>150>200）",
        "強勢股比例（%）",
        "平均PR",
        "綜合強勢分數",
    ]
    for market in ordered_markets:
        ws.append([])
        label = _MARKET_LABELS.get(market.market, market.market)
        summary = summaries_by_market.get(market.market)
        ws.append([f"{label}前 5 強族群比較（綜合分數＝50%強勢股比例＋50%平均PR，門檻 ≥ 5 檔）"])
        ws.cell(ws.max_row, 1).font = _SECTION_FONT
        if summary is None:
            ws.append([_literal(f"{label}：未提供族群分類／暫無彙總資料")])
            continue
        coverage_tag = "僅含已覆蓋樣本（非全市場最終結論）" if summary.is_partial_coverage else "全市場覆蓋"
        ws.append(
            [
                "覆蓋統計",
                _literal(
                    f"分類 {summary.classified_securities}/{summary.total_securities} 檔 · "
                    f"有效 {summary.eligible_securities}/{summary.total_securities} 檔 · "
                    f"達標族群 {summary.qualified_groups}/{summary.evaluated_groups} 組 · {coverage_tag}"
                ),
            ]
        )
        for note in summary.coverage_notes:
            ws.append(["覆蓋提醒", _literal(note)])
        if not summary.top_sectors:
            ws.append(["結果", _literal(f"尚無有效成分股達 {summary.min_members} 檔的族群")])
            continue
        ws.append(sector_headers)
        _style_header_row(ws, ws.max_row, len(sector_headers))
        for item in summary.top_sectors:
            ws.append(
                [
                    item.rank,
                    _literal(item.sector_name),
                    item.eligible_members,
                    item.total_members,
                    item.strong_members,
                    round(float(item.strong_ratio * 100), 1),
                    round(float(item.average_pr), 1),
                    round(float(item.composite_score), 1),
                ]
            )
            ws.cell(ws.max_row, 6).number_format = "0.0"
            ws.cell(ws.max_row, 7).number_format = "0.0"
            ws.cell(ws.max_row, 8).number_format = "0.0"

    summary_widths = (16, 36, 14, 14, 24, 18, 14, 18, 52)
    for col_idx, width in enumerate(summary_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.freeze_panes = "A2"


def _populate_market_sheet(
    ws,
    market: VerificationMarket,
    *,
    market_meta: Mapping[str, Mapping],
    taxonomy: SectorTaxonomy | None,
    sample_pr_map: Mapping[str, int],
    equity_sample_pr_map: Mapping[str, int] | None = None,
) -> None:
    equity_pr_lookup = equity_sample_pr_map or {}
    ws.append(list(STOCK_HEADERS))
    _style_header_row(ws, 1, len(STOCK_HEADERS))

    for row in market.rows:
        info = market_meta.get(row.symbol, {})
        venue_raw = info.get("venue")
        venue_label = _VENUE_LABELS.get(venue_raw, venue_raw or "未提供")
        if taxonomy is None:
            sector_label = "未提供"
        else:
            sec_ids = taxonomy.resolve_sectors(row.symbol)
            sector_label = "、".join(taxonomy.sector_names[sid] for sid in sec_ids) if sec_ids else "未歸類"

        sample_pr = sample_pr_map.get(row.symbol)
        if row.rs_line.ever_new_high is True:
            high_date_cell: object = row.rs_line.latest_confirmed_date
        elif row.rs_line.ever_new_high is False:
            high_date_cell = "無創高"
        else:
            high_date_cell = "資料不足"

        pr_status_label = (
            "短歷史排名"
            if row.ranking_status == "ranked" and row.score.periods and len(row.score.periods) < 4
            else _PR_STATUS_LABELS.get(row.ranking_status, row.ranking_status)
        )
        equity_pr_cell: object
        if row.kind not in PURE_EQUITY_KINDS:
            equity_pr_cell = "非純個股"
        else:
            eq_pr = row.equity_pr if row.equity_pr is not None else equity_pr_lookup.get(row.symbol)
            equity_pr_cell = eq_pr if eq_pr is not None else "資料不足"
        kind_label = _KIND_LABELS.get(row.kind, row.kind)

        ws.append(
            [
                _literal(row.symbol),
                _literal(info.get("name") or "未提供"),
                _literal(venue_label),
                _literal(sector_label),
                _numeric(row.close),
                _numeric(row.moving_averages.sma50),
                _numeric(row.moving_averages.sma150),
                _numeric(row.moving_averages.sma200),
                _flag(row.moving_averages.above_50_150),
                _flag(row.moving_averages.above_50_200),
                _flag(row.moving_averages.above_150_200),
                row.pr if row.pr is not None else "資料不足",
                sample_pr if sample_pr is not None else "資料不足",
                ", ".join(str(p) for p in row.score.periods) or "—",
                _flag(row.rs_line.ever_new_high),
                high_date_cell,
                row.rs_line.checked_sessions,
                _flag(row.rs_line.window_complete),
                _literal(pr_status_label),
                _row_notes(row, market, info),
                _literal(kind_label),
                equity_pr_cell,
            ]
        )
        r_idx = ws.max_row
        for price_col in (5, 6, 7, 8):
            cell = ws.cell(r_idx, price_col)
            if isinstance(cell.value, float):
                cell.number_format = "0.00"
        if row.rs_line.ever_new_high is True and row.rs_line.latest_confirmed_date is not None:
            ws.cell(r_idx, 16).number_format = "yyyy-mm-dd"

    ws.freeze_panes = "A2"
    end_col = get_column_letter(len(STOCK_HEADERS))
    ws.auto_filter.ref = f"A1:{end_col}{1 + len(market.rows)}"

    col_widths = (12, 18, 16, 28, 12, 12, 12, 12, 11, 11, 11, 13, 18, 18, 18, 16, 12, 14, 16, 54, 14, 18)
    for col_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def export_verification_xlsx(
    export: VerificationExport,
    output_path: str | Path,
    *,
    metadata: Mapping[str, Mapping[str, Mapping]] | None = None,
    taxonomies: Mapping[str, SectorTaxonomy] | None = None,
    sector_summaries: Sequence[MarketSectorSummary] = (),
    sample_prs: Mapping[str, Mapping[str, int]] | None = None,
    equity_sample_prs: Mapping[str, Mapping[str, int]] | None = None,
) -> dict[str, object]:
    """Export a three-sheet filterable .xlsx workbook atomically (Summary, 台股, 美股)."""
    if not isinstance(export, VerificationExport) or not export.markets:
        raise ValueError("VerificationExport must include at least one market")

    ordered_markets = sorted(
        export.markets,
        key=lambda m: (_MARKET_PRIORITY.get(m.market, 99), m.market),
    )
    meta_map = metadata or {}
    tax_map = taxonomies or {}
    sample_map = sample_prs or {}
    equity_sample_map = equity_sample_prs if equity_sample_prs is not None else sample_rankings(export, kinds=PURE_EQUITY_KINDS)
    summaries_by_market = {s.market: s for s in sector_summaries}

    wb = openpyxl.Workbook()
    summary_ws = wb.active
    summary_ws.title = SUMMARY_SHEET_NAME
    _populate_summary_sheet(summary_ws, export, ordered_markets, summaries_by_market, sample_map)

    for market in ordered_markets:
        sheet_title = _MARKET_LABELS.get(market.market, market.market)
        ws = wb.create_sheet(title=sheet_title)
        _populate_market_sheet(
            ws,
            market,
            market_meta=meta_map.get(market.market, {}),
            taxonomy=tax_map.get(market.market),
            sample_pr_map=sample_map.get(market.market, {}),
            equity_sample_pr_map=equity_sample_map.get(market.market, {}),
        )

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=out.parent, prefix=".xlsx-", suffix=".xlsx", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        wb.save(tmp_path)
        data = tmp_path.read_bytes()
        sha256 = hashlib.sha256(data).hexdigest()
        os.replace(tmp_path, out)
        return {
            "path": str(out),
            "sha256": sha256,
            "size_bytes": len(data),
            "sheets": list(wb.sheetnames),
        }
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink()
