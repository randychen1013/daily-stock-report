"""Bounded chart views over the same declared screening source and calendar."""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from django.conf import settings

from daily_stock_report import parse_snapshot
from daily_stock_report.candles import demo_candles
from daily_stock_report.demo import demo_snapshot
from daily_stock_report.market_data import DataSourceError
from daily_stock_report.models import Snapshot
from daily_stock_report.momentum import Contraction, RangeLimit, daily_price_windows, daily_volatility
from daily_stock_report.sector_hierarchy import enrich_hierarchy
from daily_stock_report.technical_indicators import compute_daily_indicators
from daily_stock_report.verification import build_verification_export, sample_rankings
from daily_stock_report.web_bundle import (
    BundleSourceChangedError,
    load_bundle_chart_payload,
    load_bundle_contraction,
    load_screener_overview,
    load_screener_shell_summary,
    load_screener_version,
    resolve_bundle_path,
)


@dataclass(frozen=True)
class ChartSource:
    snapshot: Snapshot
    candles: dict
    label: str
    warnings: list


class ChartSelectionError(ValueError):
    pass


class SourceChangedError(ValueError):
    pass


def bundle_mode_enabled() -> bool:
    """Enable SQLite daily-bundle reading in debug/local mode or private owner cloud."""
    return (
        settings.STOCK_REPORT_SOURCE == "verification-daily"
        and (bool(settings.DEBUG) or bool(getattr(settings, "PRIVATE_OWNER_USE", False)))
        and bool(getattr(settings, "STOCK_REPORT_OUTPUT_DIR", None))
    )


def load_bundle_chart_for_web(
    market: str,
    symbol: str | None = None,
    benchmark: str | None = None,
    expected_source_id: str | None = None,
) -> dict[str, object]:
    if not bundle_mode_enabled():
        raise DataSourceError("source_not_configured", "Verification bundle mode is disabled.")
    bundle_path = resolve_bundle_path(settings.STOCK_REPORT_OUTPUT_DIR)
    try:
        return load_bundle_chart_payload(
            bundle_path,
            market,
            symbol=symbol,
            benchmark=benchmark,
            expected_source_id=expected_source_id,
        )
    except BundleSourceChangedError as exc:
        raise SourceChangedError(str(exc)) from exc
    except ValueError as exc:
        raise ChartSelectionError(str(exc)) from exc


def load_screener_version_for_web(market: str) -> dict[str, object]:
    """Return lightweight snapshot version metadata for background polling."""
    if market not in ("TW", "US"):
        raise ChartSelectionError("Select a market available in the current source.")
    if bundle_mode_enabled():
        bundle_path = resolve_bundle_path(settings.STOCK_REPORT_OUTPUT_DIR)
        version = load_screener_version(bundle_path, market)
        version["source_mode"] = "verification-daily"
        return version
    if settings.STOCK_REPORT_SOURCE == "verification-daily":
        raise DataSourceError("source_not_configured", "The screener source is not available.")
    source = load_chart_source()
    m_obj = chart_market(source, market)
    return {
        "market": market,
        "source_id": source.snapshot.snapshot_id,
        "source_mode": settings.STOCK_REPORT_SOURCE,
        "as_of": m_obj.as_of.isoformat(),
        "cutoff": source.snapshot.cutoff.isoformat(),
        "is_demo": source.snapshot.is_demo,
        "is_full_market_complete": False,
    }


def load_screener_shell_for_web(market: str) -> dict[str, object]:
    """Return lightweight header summary for /screener/ HTML render without full-market scan."""
    if market not in ("TW", "US"):
        raise ChartSelectionError("Select a market available in the current source.")
    if bundle_mode_enabled():
        bundle_path = resolve_bundle_path(settings.STOCK_REPORT_OUTPUT_DIR)
        summary = load_screener_shell_summary(bundle_path, market)
        summary["source_name"] = "每日驗證快照（股本事件還原價）"
        summary["source_mode"] = "verification-daily"
        return summary
    overview = load_screener_overview_for_web(market)
    stocks = overview.get("stocks") or []
    return {
        **overview,
        "initial_symbol": stocks[0]["symbol"] if stocks else "",
    }


def load_screener_overview_for_web(market: str) -> dict[str, object]:
    """Load quick-screener overview from SQLite bundle or fallback demo/local snapshot."""
    if market not in ("TW", "US"):
        raise ChartSelectionError("Select a market available in the current source.")
    if bundle_mode_enabled():
        bundle_path = resolve_bundle_path(settings.STOCK_REPORT_OUTPUT_DIR)
        overview = load_screener_overview(bundle_path, market)
        overview["source_name"] = "每日驗證快照（股本事件還原價）"
        overview["source_mode"] = "verification-daily"
        return overview
    if settings.STOCK_REPORT_SOURCE == "verification-daily":
        raise DataSourceError("source_not_configured", "The screener source is not available.")

    source = load_chart_source()
    m_obj = chart_market(source, market)
    export = build_verification_export(source.snapshot)
    spr = sample_rankings(export).get(market, {})
    equity_spr = sample_rankings(export, kinds=("common_stock", "adr", "reit", "stock")).get(market, {})
    v_mkt = next((item for item in export.markets if item.market == market), None)
    if v_mkt is None:
        raise ChartSelectionError("Select a market available in the current source.")

    sample_sector_id = f"{market.lower()}_sample_universe"
    sample_sector_name = "示範觀察族群" if source.snapshot.is_demo else "研究樣本觀察族群"
    session_dates = [s.date for s in m_obj.sessions[-1000:]]
    benchmark_prices = m_obj.prices(v_mkt.benchmark) if v_mkt.benchmark else None
    stocks = []
    pr_values = []
    strong_in_sector = 0
    for row in v_mkt.rows:
        ma = row.moving_averages
        indicators = compute_daily_indicators(
            session_dates,
            m_obj.prices(row.symbol) or {},
            {},
            benchmark_prices=benchmark_prices,
            listed_on=m_obj.instrument(row.symbol).listed_on,
        )
        for period in (50, 150, 200):
            average = getattr(ma, f"sma{period}")
            indicators[f"price_above_sma{period}"] = None if row.close is None or average is None else row.close > average
            indicators[f"distance_sma{period}"] = round(float((row.close / average - 1) * 100), 10) if row.close is not None and average else None
        for left, right in ((50, 150), (50, 200), (150, 200)):
            indicators[f"sma{left}_above_sma{right}"] = getattr(ma, f"above_{left}_{right}")
        alignment = [indicators["price_above_sma50"], indicators["sma50_above_sma150"], indicators["sma150_above_sma200"]]
        aligned = False if False in alignment else True if all(v is True for v in alignment) else None
        indicators["aligned"] = aligned
        indicators["rs_historical_high"] = row.rs_line.ever_new_high
        eff_pr = row.pr if row.pr is not None else spr.get(row.symbol)
        is_eq = row.kind in ("common_stock", "adr", "reit", "stock")
        eq_pr = row.equity_pr if is_eq else None
        eq_sample_pr = equity_spr.get(row.symbol) if is_eq else None
        eq_eff_pr = (eq_pr if eq_pr is not None else eq_sample_pr) if is_eq else None
        if eff_pr is not None:
            pr_values.append(eff_pr)
        rs_high = row.rs_line.ever_new_high
        strength = [aligned, rs_high, None if eff_pr is None else eff_pr > 80]
        strong_match = False if False in strength else True if all(v is True for v in strength) else None
        if aligned is True and eff_pr is not None and eff_pr > 80:
            strong_in_sector += 1
        stocks.append(
            {
                "kind": m_obj.instrument(row.symbol).kind,
                "symbol": row.symbol,
                "name": row.symbol,
                "exchange": m_obj.market,
                "close": round(float(row.close), 4) if row.close is not None else None,
                "sma50": round(float(ma.sma50), 4) if ma.sma50 is not None else None,
                "sma150": round(float(ma.sma150), 4) if ma.sma150 is not None else None,
                "sma200": round(float(ma.sma200), 4) if ma.sma200 is not None else None,
                "close_above_sma50": indicators["price_above_sma50"],
                "close_above_sma150": indicators["price_above_sma150"],
                "close_above_sma200": indicators["price_above_sma200"],
                "aligned": aligned,
                "pr": row.pr,
                "sample_pr": spr.get(row.symbol),
                "eff_pr": eff_pr,
                "equity_pr": eq_pr,
                "equity_sample_pr": eq_sample_pr,
                "equity_eff_pr": eq_eff_pr,
                "rs_new_high": rs_high,
                "rs_high_date": (
                    row.rs_line.latest_confirmed_date.isoformat()
                    if row.rs_line.latest_confirmed_date
                    else None
                ),
                "strong_match": strong_match,
                "indicators": indicators,
                "sector_ids": [sample_sector_id],
                "sector_names": [sample_sector_name],
            }
        )
    stocks.sort(key=lambda item: (item["strong_match"] is not True, -(item["eff_pr"] or -1), item["symbol"]))
    active_count = len(pr_values)
    avg_pr = round(sum(pr_values) / active_count, 1) if active_count else 0.0
    comp = round(0.5 * ((strong_in_sector / active_count) * 100 if active_count else 0.0) + 0.5 * avg_pr, 1)
    sectors = [
        {
            "sector_id": sample_sector_id,
            "name": sample_sector_name,
            "rank": 1,
            "member_count": len(stocks),
            "active_count": active_count,
            "strong_count": sum(1 for item in stocks if item["strong_match"] is True),
            "avg_pr": avg_pr,
            "composite_score": comp,
        }
    ] if stocks else []
    sector_nodes = enrich_hierarchy(market, stocks, sectors)
    return {
        "market": market,
        "source_id": source.snapshot.snapshot_id,
        "source_name": source.label,
        "source_mode": settings.STOCK_REPORT_SOURCE,
        "as_of": v_mkt.as_of.isoformat(),
        "cutoff": source.snapshot.cutoff.isoformat(),
        "price_basis": source.snapshot.price_basis,
        "is_demo": source.snapshot.is_demo,
        "is_full_market_complete": False,
        "benchmark": v_mkt.benchmark or "",
        "ranking_status": v_mkt.ranking_status,
        "stock_count": len(stocks),
        "strong_count": sum(1 for item in stocks if item["strong_match"] is True),
        "rs_high_count": sum(1 for item in stocks if item["rs_new_high"] is True),
        "aligned_count": sum(1 for item in stocks if item["aligned"] is True),
        "classified_count": len(stocks),
        "coverage_notes": list(source.warnings),
        "sectors": sector_nodes,
        "leaf_sectors": sectors,
        "instruments": [{"symbol": item.symbol, "name": item.symbol, "kind": item.kind} for item in m_obj.universe],
        "stocks": stocks,
    }


def load_chart_source():
    if settings.STOCK_REPORT_SOURCE == "demo":
        snapshot = parse_snapshot(demo_snapshot())
        return ChartSource(snapshot, demo_candles(snapshot), "合成示範資料（非真實行情）", ["synthetic_data"])
    raise DataSourceError("source_not_configured", "The chart source is not available.")


def chart_market(source, name):
    for market in source.snapshot.markets:
        if market.market == name:
            return market
    raise ChartSelectionError("Select a market available in the current source.")


def _price(value):
    # Source prices have bounded finite decimal denominators; no binary floats.
    with localcontext() as context:
        context.prec = 256
        return format(Decimal(value.numerator) / Decimal(value.denominator), "f")


def chart_payload(source, name, symbol=None, benchmark=None):
    market = chart_market(source, name)
    symbol = (next((item.symbol for item in market.universe if item.kind == "common_stock"), None)
              if symbol is None else symbol)
    benchmark = market.benchmark if benchmark is None else benchmark
    allowed = {item.symbol for item in market.universe}
    if symbol not in allowed or benchmark not in allowed:
        raise ChartSelectionError("Choose symbols available in this market source.")
    days = tuple(session.date for session in market.sessions[-1000:])
    calendar = set(days)

    def series(selected):
        instrument = market.instrument(selected)
        rows = [bar for bar in source.candles[name][selected] if bar.date in calendar]
        present = {bar.date for bar in rows}
        before_listing = [day for day in days if instrument.listed_on is not None and day < instrument.listed_on]
        missing = [day for day in days if day not in present and day not in before_listing]
        return ({"symbol": selected, "kind": instrument.kind,
                 "listed_on": instrument.listed_on.isoformat() if instrument.listed_on is not None else None,
                 "candles": [{"date": bar.date.isoformat(), **{field: _price(getattr(bar, field))
                               for field in ("open", "high", "low", "close")}} for bar in rows]},
                [day.isoformat() for day in missing], [day.isoformat() for day in before_listing])

    stock, stock_missing, not_listed = series(symbol)
    reference, benchmark_missing, benchmark_not_listed = series(benchmark)
    return {"chart_version": "1", "market": name, "as_of": market.as_of.isoformat(),
            "cutoff": source.snapshot.cutoff.isoformat(), "source_id": source.snapshot.snapshot_id,
            "source_name": source.label, "is_demo": source.snapshot.is_demo,
            "price_basis": source.snapshot.price_basis, "scope": "declared_snapshot_universe",
            "research_warnings": list(source.warnings),
            "status": "partial" if stock_missing or benchmark_missing else "complete",
            "sessions": [day.isoformat() for day in days], "stock": stock, "benchmark": reference,
            "coverage": {"stock_missing_sessions": stock_missing, "benchmark_missing_sessions": benchmark_missing,
                         "stock_not_listed_sessions": not_listed,
                         "benchmark_not_listed_sessions": benchmark_not_listed}}


def load_contraction_for_web(market: str, rule: Contraction | RangeLimit, source_id: str) -> dict:
    if bundle_mode_enabled():
        return load_bundle_contraction(resolve_bundle_path(settings.STOCK_REPORT_OUTPUT_DIR), market, rule, source_id)
    source = load_chart_source()
    if source.snapshot.snapshot_id != source_id:
        raise BundleSourceChangedError("Snapshot changed since overview loaded.")
    data = chart_market(source, market)
    sessions = [s.date for s in data.sessions]

    def demo_rows():
        for inst in data.universe:
            if inst.kind == "index":
                continue
            raw = {bar.date.isoformat(): (float(bar.open), float(bar.high), float(bar.low), float(bar.close), None)
                   for bar in source.candles[market][inst.symbol]}
            prices = data.prices(inst.symbol) or {}
            if isinstance(rule, RangeLimit) or rule.metric == "true_range":
                tr, bounds = daily_price_windows(sessions, prices, raw, inst.listed_on)
                yield inst.symbol, bounds if isinstance(rule, RangeLimit) else tr
            else:
                ranges, returns = daily_volatility(sessions, prices, raw, inst.listed_on)
                yield inst.symbol, ranges if rule.metric == "range" else returns

    return rule.screen([d.isoformat() for d in sessions], demo_rows())
