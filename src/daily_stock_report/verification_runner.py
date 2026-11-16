"""End-to-end daily TW + US screening verification runner, sector summary, and .xlsx/Gmail export."""

from argparse import ArgumentParser
from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from datetime import date, datetime
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import tempfile

from .market_data.acquisition_io import load_private, save_private_json, strict_json
from .market_data.extras import (
    _load_esb_company_index,
    load_tw_extras,
    load_us_etf_extras,
    resolve_tw_extras_dir,
    resolve_us_etf_metadata_dirs,
)
from .market_data.sector_taxonomy import build_tw_sector_taxonomy, build_us_sector_taxonomy
from .market_data.tw_verification_snapshot import load_tw_verification_snapshot
from .market_data.us_verification_snapshot import load_us_verification_snapshot
from .models import Market, Snapshot
from .market_cap import tw_market_cap_metadata
from .notifications.gmail_delivery import load_delivery_credentials, send_gmail_report
from .notifications.gmail_oauth import GMAIL_OAUTH_AUTH_MODE, GmailOAuthCredentials, validate_email_addr
from .rs import MIXED_EXCLUDED_KINDS
from .sector_hierarchy import HIERARCHY_VERSION
from .sectors import (
    MarketSectorSummary,
    SectorTaxonomy,
    format_sector_summary_lines,
    rank_market_sectors,
    sector_summary_to_dict,
)
from .technical_indicators import INDICATOR_VERSION
from .verification import (
    PURE_EQUITY_KINDS,
    VerificationExport,
    VerificationMarket,
    VerificationSecurity,
    build_verification_export,
)
from .verification_mvp import sample_rankings
from .web_bundle import (
    WEB_BUNDLE_FILENAME,
    export_web_bundle,
    extract_tw_raw_ohlcv,
    extract_us_raw_ohlcv,
    merge_extras_into_snapshot,
    merge_extras_into_taxonomy,
)
from .workbook_xlsx import export_verification_xlsx


def _single_market(snapshot: Snapshot, expected_code: str) -> Market:
    matches = [m for m in snapshot.markets if m.market == expected_code]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one {expected_code} market in snapshot")
    return matches[0]


def _combine_snapshots(tw_snapshot: Snapshot, us_snapshot: Snapshot) -> Snapshot:
    if (
        tw_snapshot.schema_version != us_snapshot.schema_version
        or tw_snapshot.price_basis != us_snapshot.price_basis
        or tw_snapshot.rule_version != us_snapshot.rule_version
    ):
        raise ValueError("TW and US snapshots must share schema, price basis, and rule version")
    tw_market = _single_market(tw_snapshot, "TW")
    us_market = _single_market(us_snapshot, "US")
    raw = json.dumps([asdict(tw_market), asdict(us_market)], sort_keys=True,
                     default=lambda value: str(value) if isinstance(value, Fraction) else value.isoformat()
                     if isinstance(value, (date, datetime)) else None, separators=(',', ':')).encode()
    combined_id = (f"daily-tw-{tw_market.as_of.isoformat()}-us-{us_market.as_of.isoformat()}-"
                   + hashlib.sha256(raw).hexdigest()[:20])
    return Snapshot(
        schema_version=tw_snapshot.schema_version,
        snapshot_id=combined_id,
        is_demo=tw_snapshot.is_demo or us_snapshot.is_demo,
        price_basis=tw_snapshot.price_basis,
        rule_version=tw_snapshot.rule_version,
        cutoff=max(tw_snapshot.cutoff, us_snapshot.cutoff),
        markets=(tw_market, us_market),
    )


def _load_optional_company_rows(path: Path) -> list[dict]:
    if not (path.exists() or path.is_symlink()):
        return []
    parsed = strict_json(load_private(path))
    if not isinstance(parsed, list):
        raise ValueError(f"Expected JSON list in {path.name}")
    return parsed


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _daily_source_quality(tw_source: Path, us_source: Path) -> dict[str, dict]:
    records = {}
    for market, path in (('TW', tw_source.parent/'daily-sync-quality.json'),
                         ('US', us_source/'daily-sync-quality.json')):
        if path.exists() or path.is_symlink():
            value = strict_json(load_private(path))
            if not isinstance(value, dict) or value.get('schema') != 'daily-source-quality-v1':
                raise ValueError('Invalid daily source quality')
            records[market] = value
    return records


def _with_source_notes(summary, quality):
    if not quality:
        return summary
    notes = []
    if quality.get('universe_as_of'):
        notes.append('股票母體來源日期：' + quality['universe_as_of'])
    if quality.get('metadata_as_of'):
        notes.append('身分／市值來源日期：' + quality['metadata_as_of'])
    if quality.get('capital_actions_evidence_as_of'):
        notes.append('股本事件已核對來源截至：' + quality['capital_actions_evidence_as_of'] + '；後續仍待對帳')
    return replace(summary, is_partial_coverage=summary.is_partial_coverage or quality.get('full_market_verified') is not True,
                   coverage_notes=(*summary.coverage_notes, *notes))


def _strong_screened_rows(
    market: VerificationMarket,
    sample_pr_map: Mapping[str, int],
    *,
    limit: int = 30,
) -> tuple[list[tuple[VerificationSecurity, int, bool]], int]:
    """Return strong trend + RS new high candidates [(row, effective_pr, is_sample)] and total count."""
    matches: list[tuple[VerificationSecurity, int, bool]] = []
    for row in market.rows:
        ma = row.moving_averages
        if (
            row.close is None
            or ma.sma50 is None
            or ma.above_50_150 is not True
            or ma.above_150_200 is not True
            or row.close <= ma.sma50
            or row.rs_line.ever_new_high is not True
        ):
            continue
        is_sample = row.pr is None
        eff_pr = row.pr if row.pr is not None else sample_pr_map.get(row.symbol)
        if eff_pr is None or eff_pr <= 80:
            continue
        matches.append((row, eff_pr, is_sample))
    matches.sort(key=lambda item: (-item[1], item[0].symbol))
    return matches[:limit], len(matches)


def _format_daily_body(
    export: VerificationExport,
    *,
    metadata: Mapping[str, Mapping[str, Mapping]],
    taxonomies: Mapping[str, SectorTaxonomy],
    summaries: Sequence[MarketSectorSummary],
    sample_prs: Mapping[str, Mapping[str, int]],
    equity_sample_prs: Mapping[str, Mapping[str, int]] | None = None,
    xlsx_filename: str,
    xlsx_sha256: str,
    xlsx_bytes: int,
    is_full_market_complete: bool,
) -> str:
    by_market = {m.market: m for m in export.markets}
    tw_m = by_market["TW"]
    us_m = by_market["US"]
    lines = [
        f"台美股每日篩選驗證日報（台股 {tw_m.as_of.isoformat()} ／ 美股 {us_m.as_of.isoformat()}）",
        f"快照代碼：{export.snapshot_id}",
        f"資料截止：{export.cutoff.isoformat()}",
        f"價格口徑：股本事件還原價（{export.price_basis}；不含現金股利還原）",
        (
            "全市場狀態：完整驗證通過"
            if is_full_market_complete
            else "全市場狀態：局部／驗證中樣本（部分缺價或上市史待核對，正式全市場PR暫鎖；各表與族群比較皆明示樣本邊界）"
        ),
        "",
        "【雙 RS 指標說明】",
        "1. 個股／大盤 RS Line（台股基準 IX0001／加權指數、美股基準 QQQ）：回顧近 3 個月（63 交易日）是否曾出現 252 日嚴格新高，並附最近一次確認創高日。",
        "2. 自訂 IBD 加權 PR（1–99）：採近 63 / 126 / 189 / 252 交易日漲幅加權 40% / 20% / 20% / 20%（64–252 日短歷史上市股依有效期間比例正規化）。",
        "",
        "【各市場涵蓋率與指標統計】",
    ]
    labels = {"TW": "台股", "US": "美股"}
    for m_code in ("TW", "US"):
        m = by_market[m_code]
        ma200_ok = sum(1 for r in m.rows if r.moving_averages.sma200 is not None)
        rs_high_n = sum(1 for r in m.rows if r.rs_line.ever_new_high is True)
        computed_n = sum(1 for r in m.rows if r.score.score_status == "computed")
        sample_n = len(sample_prs.get(m_code, {}))
        eq_n = len((equity_sample_prs or {}).get(m_code, {}))
        eq_suffix = f"（混排；純個股對照 {eq_n} 檔）" if equity_sample_prs is not None else ""
        tax = taxonomies[m_code]
        mapped_n = m.stock_count - len(tax.unmapped_symbols)
        pr_desc = (
            f"正式PR完成（{m.ranked_count} 檔{eq_suffix}）"
            if m.ranking_status == "ranked"
            else f"正式PR暫鎖（{m.ranking_status}）；可計算樣本PR池 {sample_n} 檔{eq_suffix}（僅供研究參考）"
        )
        lines.append(
            f"- {labels[m_code]}（基準 {m.benchmark}，基準日 {m.as_of.isoformat()}）："
            f"納入 {m.stock_count} 檔｜SMA200可算 {ma200_ok} 檔｜RS Line近3月創高 {rs_high_n} 檔｜"
            f"RS評分可算 {computed_n} 檔｜族群已歸類 {mapped_n}/{m.stock_count} 檔｜{pr_desc}"
        )

    lines.extend(format_sector_summary_lines(summaries))

    lines.extend(["", "【多頭排列＋近 3 月 RS Line 創高＋高 PR（>80）聚焦清單（完整明細請見 .xlsx）】"])
    for m_code in ("TW", "US"):
        m = by_market[m_code]
        top_hits, total_hits = _strong_screened_rows(m, sample_prs.get(m_code, {}), limit=30)
        lines.append(f"{labels[m_code]}（符合 {total_hits} 檔，列出前 {len(top_hits)} 檔）：")
        if not top_hits:
            lines.append("  （目前無符合全部條件之標的）")
            continue
        tax = taxonomies[m_code]
        m_meta = metadata.get(m_code, {})
        for row, eff_pr, is_sample in top_hits:
            name = (m_meta.get(row.symbol) or {}).get("name") or ""
            sec_ids = tax.resolve_sectors(row.symbol)
            sec_label = "、".join(tax.sector_names[sid] for sid in sec_ids) if sec_ids else "未歸類"
            pr_tag = f"樣本PR {eff_pr}" if is_sample else f"PR {eff_pr}"
            high_dt = row.rs_line.latest_confirmed_date.isoformat() if row.rs_line.latest_confirmed_date else "—"
            close_txt = f"{float(row.close):.2f}" if row.close is not None else "—"
            lines.append(
                f"  · {row.symbol} {name}｜收盤 {close_txt}｜{pr_tag}｜RS Line創高日 {high_dt}｜族群：{sec_label}"
            )

    lines.extend(
        [
            "",
            f"附件試算表：{xlsx_filename}（{xlsx_bytes:,} bytes，SHA-256：{xlsx_sha256}）",
            "工作表說明：1. 每日總覽＆前5強族群  2. 台股全候選可篩選總表  3. 美股全候選可篩選總表",
        ]
    )
    return "\n".join(lines) + "\n"


def run_daily_verification(
    *,
    tw_source_dir: str | Path,
    tw_prices_dir: str | Path,
    tw_supplement_dir: str | Path | None = None,
    tw_events_dir: str | Path | None = None,
    tw_extras_dir: str | Path | None = None,
    tw_daily_dir: str | Path | None = None,
    us_dir: str | Path,
    us_etf_dir: str | Path | None = None,
    output_dir: str | Path,
    gmail_credentials: str | Path | None = None,
    recipient_email: str | None = None,
    send_gmail: bool = False,
) -> dict[str, object]:
    """Build combined TW + US verification export, sector rankings, .xlsx workbook, and optional Gmail send."""
    tw_src = Path(tw_source_dir)
    tw_prices = Path(tw_prices_dir)
    tw_supp = Path(tw_supplement_dir) if tw_supplement_dir is not None else None
    tw_events = Path(tw_events_dir) if tw_events_dir is not None else None
    tw_extras = resolve_tw_extras_dir(tw_src, tw_extras_dir)
    tw_daily = Path(tw_daily_dir) if tw_daily_dir is not None else (
        (tw_src.parent / "daily") if (tw_src.parent / "daily").is_dir() else None
    )
    us_path = Path(us_dir)
    us_etf_dirs = resolve_us_etf_metadata_dirs(us_path, us_etf_dir)
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True, mode=0o700)

    tw_bundle = load_tw_verification_snapshot(
        tw_src,
        tw_prices,
        supplement_dir=tw_supp,
        events_dir=tw_events,
        daily_dir=tw_daily,
    )
    us_bundle = load_us_verification_snapshot(us_path)

    combined_snapshot = _combine_snapshots(tw_bundle["snapshot"], us_bundle["snapshot"])
    metadata: dict[str, dict[str, dict]] = {
        "TW": dict(tw_bundle.get("metadata", {}).get("TW", {})),
        "US": dict(us_bundle.get("metadata", {}).get("US", {})),
    }

    twse_companies = _load_optional_company_rows(tw_src / "twse-companies.json")
    tpex_companies = _load_optional_company_rows(tw_src / "tpex-companies.json")
    esb_companies = list(_load_esb_company_index(tw_events).values())
    all_tpex_and_esb = (*tpex_companies, *esb_companies)
    raw_ohlcv = {
        "TW": extract_tw_raw_ohlcv(tw_prices, tw_supp, tw_src, tw_extras, tw_daily),
        "US": extract_us_raw_ohlcv(us_path),
    }

    snap_by_market = {m.market: m for m in combined_snapshot.markets}
    tw_sessions = [s.date for s in snap_by_market["TW"].sessions[-1000:]]
    us_sessions = [s.date for s in snap_by_market["US"].sessions[-1000:]]
    extra_instruments = {
        "TW": load_tw_extras(
            tw_src,
            tw_extras,
            tw_sessions,
            raw_ohlcv["TW"],
            existing_symbols={inst.symbol for inst in snap_by_market["TW"].universe},
            events_dir=tw_events,
        ),
        "US": load_us_etf_extras(
            us_path,
            us_sessions,
            raw_ohlcv["US"],
            existing_symbols={
                inst.symbol
                for inst in snap_by_market["US"].universe
                if inst.kind != "index" and inst.symbol != snap_by_market["US"].benchmark
            },
            extra_metadata_dirs=us_etf_dirs,
        ),
    }

    combined_snapshot, metadata, _ = merge_extras_into_snapshot(
        combined_snapshot,
        metadata,
        extra_instruments,
    )
    export = build_verification_export(combined_snapshot, excluded_kinds=MIXED_EXCLUDED_KINDS)
    sample_prs = sample_rankings(export)
    equity_sample_prs = sample_rankings(export, kinds=PURE_EQUITY_KINDS)

    by_market = {m.market: m for m in export.markets}
    tw_market = by_market["TW"]
    us_market = by_market["US"]

    for symbol, values in tw_market_cap_metadata(twse_companies, all_tpex_and_esb, raw_ohlcv['TW'], as_of=tw_market.as_of).items():
        if symbol in metadata['TW']:
            metadata['TW'][symbol].update(values)

    tw_tax = build_tw_sector_taxonomy(
        universe_symbols=(r.symbol for r in tw_market.rows),
        ic_pages_dir=(tw_events / "ic_pages") if tw_events is not None else (out_path / "__missing_ic_pages__"),
        twse_companies=twse_companies,
        tpex_companies=all_tpex_and_esb,
    )
    tw_tax = merge_extras_into_taxonomy("TW", tw_tax, extra_instruments["TW"])
    us_tax_path = us_path
    us_tax_date = us_market.as_of
    if (us_path / 'metadata-source.json').exists():
        prior_metadata = strict_json(load_private(us_path / 'metadata-source.json'))
        us_tax_path = Path(prior_metadata['directory'])
        us_tax_date = date.fromisoformat(prior_metadata['as_of'])
    us_tax = build_us_sector_taxonomy(
        universe_symbols=(r.symbol for r in us_market.rows),
        metadata_dir=us_tax_path,
        as_of=us_tax_date,
    )
    us_tax = merge_extras_into_taxonomy("US", us_tax, extra_instruments["US"])
    taxonomies = {"TW": tw_tax, "US": us_tax}
    source_quality = _daily_source_quality(tw_src, us_path)

    ohlcv_digest = hashlib.sha256(
        json.dumps(raw_ohlcv, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()
    ).hexdigest()
    identity_data = {'source': combined_snapshot.snapshot_id, 'metadata': metadata,
                     'taxonomies': {code: asdict(taxonomy) for code, taxonomy in taxonomies.items()},
                     'daily_source_quality': source_quality, 'raw_ohlcv_sha256': ohlcv_digest,
                     'indicator_version': INDICATOR_VERSION, 'hierarchy_version': HIERARCHY_VERSION,
                     'daily_generation_version': '3'}
    result_digest = hashlib.sha256(json.dumps(identity_data, sort_keys=True, ensure_ascii=True,
                                              separators=(',', ':')).encode()).hexdigest()[:20]
    content_id = combined_snapshot.snapshot_id.rsplit('-', 1)[0] + '-' + result_digest
    combined_snapshot = replace(combined_snapshot, snapshot_id=content_id)
    export = replace(export, snapshot_id=content_id)

    tw_summary = _with_source_notes(rank_market_sectors(tw_market, tw_tax, sample_prs=sample_prs["TW"]), source_quality.get('TW'))
    us_summary = _with_source_notes(rank_market_sectors(us_market, us_tax, sample_prs=sample_prs["US"]), source_quality.get('US'))
    summaries = (tw_summary, us_summary)

    xlsx_filename = f"daily-screening-tw-{tw_market.as_of.isoformat()}-us-{us_market.as_of.isoformat()}.xlsx"
    xlsx_path = out_path / xlsx_filename
    xlsx_receipt = export_verification_xlsx(
        export,
        xlsx_path,
        metadata=metadata,
        taxonomies=taxonomies,
        sector_summaries=summaries,
        sample_prs=sample_prs,
        equity_sample_prs=equity_sample_prs,
    )

    is_full_complete = (tw_market.ranking_status == "ranked" and us_market.ranking_status == "ranked"
                        and tw_bundle.get('quality', {}).get('full_market_verified') is True
                        and us_bundle.get('quality', {}).get('full_market_verified') is True
                        and all(quality.get('full_market_verified') is True for quality in source_quality.values()))
    body_text = _format_daily_body(
        export,
        metadata=metadata,
        taxonomies=taxonomies,
        summaries=summaries,
        sample_prs=sample_prs,
        equity_sample_prs=equity_sample_prs,
        xlsx_filename=xlsx_filename,
        xlsx_sha256=str(xlsx_receipt["sha256"]),
        xlsx_bytes=int(xlsx_receipt["size_bytes"]),
        is_full_market_complete=is_full_complete,
    )
    body_path = out_path / "daily-report-body.txt"
    _atomic_write_text(body_path, body_text)

    summary_payload: dict[str, object] = {
        "snapshot_id": export.snapshot_id,
        "cutoff": export.cutoff.isoformat(),
        "is_full_market_complete": is_full_complete,
        "xlsx_path": str(xlsx_path),
        "xlsx_sha256": xlsx_receipt["sha256"],
        "xlsx_bytes": xlsx_receipt["size_bytes"],
        "body_path": str(body_path),
        "markets": {
            m.market: {
                "as_of": m.as_of.isoformat(),
                "benchmark": m.benchmark,
                "stock_count": m.stock_count,
                "ranking_status": m.ranking_status,
                "ranked_count": m.ranked_count,
                "sample_pr_count": len(sample_prs.get(m.market, {})),
                "equity_sample_pr_count": len(equity_sample_prs.get(m.market, {})),
                "sma200_available": sum(1 for r in m.rows if r.moving_averages.sma200 is not None),
                "rs_line_new_high_3m": sum(1 for r in m.rows if r.rs_line.ever_new_high is True),
                "strong_screened_matches": _strong_screened_rows(m, sample_prs.get(m.market, {}), limit=1)[1],
            }
            for m in (tw_market, us_market)
        },
        "sector_summaries": [sector_summary_to_dict(s) for s in summaries],
        "source_quality": source_quality,
    }
    summary_path = out_path / "daily-summary.json"
    save_private_json(summary_path, summary_payload, replace=True)

    web_bundle_path = export_web_bundle(
        out_path / WEB_BUNDLE_FILENAME,
        snapshot=combined_snapshot,
        export=export,
        metadata=metadata,
        taxonomies=taxonomies,
        summaries=summaries,
        sample_prs=sample_prs,
        equity_sample_prs=equity_sample_prs,
        raw_ohlcv_by_market=raw_ohlcv,
        extra_instruments_by_market=None,
        is_full_market_complete=is_full_complete,
    )

    result: dict[str, object] = {
        "snapshot_id": export.snapshot_id,
        "is_full_market_complete": is_full_complete,
        "xlsx_path": str(xlsx_path),
        "xlsx_sha256": xlsx_receipt["sha256"],
        "xlsx_bytes": xlsx_receipt["size_bytes"],
        "body_path": str(body_path),
        "summary_path": str(summary_path),
        "web_bundle_path": str(web_bundle_path),
        "markets": summary_payload["markets"],
    }

    if send_gmail:
        if gmail_credentials is None:
            raise ValueError("--gmail-credentials is required when --send-gmail is set")
        receipt_path = out_path / "delivery-receipt.json"
        status_label = "完整驗證" if is_full_complete else "局部樣本驗證"
        subject = f"台美股每日篩選驗證日報 ({tw_market.as_of.isoformat()} / {us_market.as_of.isoformat()}) · {status_label}"
        policy_status = "complete" if is_full_complete else "research_partial_sample"
        gmail_receipt = send_gmail_report(
            credentials_path=gmail_credentials,
            subject=subject,
            body_text=body_text,
            attachment_path=xlsx_path,
            receipt_path=receipt_path,
            recipient_email=recipient_email,
            is_full_market_complete=is_full_complete,
            policy_status=policy_status,
        )
        result["delivery_receipt_path"] = str(receipt_path)
        result["delivery_status"] = gmail_receipt["status"]
        result["delivery_attachment_sha256"] = gmail_receipt["attachment_sha256"]

    return result


def _require_source_dir(path: Path, label: str) -> Path:
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f"Required directory unavailable for {label}")
    return path


def preflight_daily_verification(
    *,
    tw_source_dir: str | Path,
    tw_prices_dir: str | Path,
    tw_supplement_dir: str | Path | None = None,
    tw_events_dir: str | Path | None = None,
    us_dir: str | Path,
    output_dir: str | Path,
    gmail_credentials: str | Path | None = None,
    recipient_email: str | None = None,
    send_gmail: bool = False,
) -> dict[str, object]:
    """Validate input directories and delivery credentials without fetching or sending."""
    _require_source_dir(Path(tw_source_dir), "tw_source_dir")
    _require_source_dir(Path(tw_prices_dir), "tw_prices_dir")
    _require_source_dir(Path(us_dir), "us_dir")
    if tw_supplement_dir is not None:
        _require_source_dir(Path(tw_supplement_dir), "tw_supplement_dir")
    if tw_events_dir is not None:
        _require_source_dir(Path(tw_events_dir), "tw_events_dir")

    out_path = Path(output_dir)
    if out_path.is_symlink():
        raise ValueError("Output directory must not be a symlink")

    auth_mode: str | None = None
    if send_gmail:
        if gmail_credentials is None:
            raise ValueError("--gmail-credentials is required when --send-gmail is set")
        creds = load_delivery_credentials(gmail_credentials)
        validate_email_addr(recipient_email or creds.recipient_email, "recipient_email")
        auth_mode = GMAIL_OAUTH_AUTH_MODE if isinstance(creds, GmailOAuthCredentials) else "smtp_app_password"

    return {
        "status": "ready",
        "send_gmail": send_gmail,
        "auth_mode": auth_mode,
        "output_dir": str(out_path),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = ArgumentParser(description="Build daily TW + US screening workbook, sector summary, and optional Gmail delivery.")
    parser.add_argument("--tw-source-dir", required=True, type=Path)
    parser.add_argument("--tw-prices-dir", required=True, type=Path)
    parser.add_argument("--tw-supplement-dir", type=Path)
    parser.add_argument("--tw-events-dir", type=Path)
    parser.add_argument("--tw-extras-dir", type=Path)
    parser.add_argument("--us-dir", required=True, type=Path)
    parser.add_argument("--us-etf-dir", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--gmail-credentials", type=Path)
    parser.add_argument("--recipient")
    parser.add_argument("--send-gmail", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.preflight:
        result = preflight_daily_verification(
            tw_source_dir=args.tw_source_dir,
            tw_prices_dir=args.tw_prices_dir,
            tw_supplement_dir=args.tw_supplement_dir,
            tw_events_dir=args.tw_events_dir,
            us_dir=args.us_dir,
            output_dir=args.output_dir,
            gmail_credentials=args.gmail_credentials,
            recipient_email=args.recipient,
            send_gmail=args.send_gmail,
        )
    else:
        result = run_daily_verification(
            tw_source_dir=args.tw_source_dir,
            tw_prices_dir=args.tw_prices_dir,
            tw_supplement_dir=args.tw_supplement_dir,
            tw_events_dir=args.tw_events_dir,
            tw_extras_dir=args.tw_extras_dir,
            us_dir=args.us_dir,
            us_etf_dir=args.us_etf_dir,
            output_dir=args.output_dir,
            gmail_credentials=args.gmail_credentials,
            recipient_email=args.recipient,
            send_gmail=args.send_gmail,
        )
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
