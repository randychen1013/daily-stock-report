"""Bounded chart views over the same declared screening source and calendar."""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from django.conf import settings

from daily_stock_report import parse_snapshot
from daily_stock_report.candles import demo_candles
from daily_stock_report.demo import demo_snapshot
from daily_stock_report.market_data import DataSourceError, build_research_candle_input, build_research_snapshot
from daily_stock_report.models import Snapshot


@dataclass(frozen=True)
class ChartSource:
    snapshot: Snapshot
    candles: dict
    label: str
    warnings: list


class ChartSelectionError(ValueError):
    pass


def load_chart_source():
    if settings.STOCK_REPORT_SOURCE == "demo":
        snapshot = parse_snapshot(demo_snapshot())
        return ChartSource(snapshot, demo_candles(snapshot), "合成示範資料（非真實行情）", ["synthetic_data"])
    if settings.STOCK_REPORT_SOURCE == "finmind-local" and settings.DEBUG and settings.STOCK_REPORT_SAMPLE_DIR:
        imported = build_research_snapshot(settings.STOCK_REPORT_SAMPLE_DIR)
        snapshot = parse_snapshot(imported.snapshot)
        candles = {}
        for market in snapshot.markets:
            selected = build_research_candle_input(settings.STOCK_REPORT_SAMPLE_DIR, market.market)
            if selected.quality["manifest_sha256"] != imported.quality["manifest_sha256"]:
                raise DataSourceError("source_changed", "The chart source changed during preparation.")
            candles[market.market] = selected.candles
        return ChartSource(snapshot, candles, "本機非商業研究樣本（調整口徑未核實）", imported.quality["limitations"])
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
