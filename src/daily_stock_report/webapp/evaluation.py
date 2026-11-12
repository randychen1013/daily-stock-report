"""Apply saved settings to an explicit source without network or notifications."""

from dataclasses import replace
from fractions import Fraction

from django.conf import settings

from daily_stock_report import parse_snapshot
from daily_stock_report.demo import demo_snapshot
from daily_stock_report.market_data import DataSourceError, build_research_low_input, build_research_snapshot
from daily_stock_report.models import Filters, SnapshotValidationError
from daily_stock_report.preview import SwingRule, preview
from daily_stock_report.strategy_config import settings_digest, validate_settings
from daily_stock_report.swings import LowBar, SwingConfigurationError
from datetime import date


def evaluate_settings(config):
    config = validate_settings(config)
    digest = settings_digest(config)
    try:
        if settings.STOCK_REPORT_SOURCE == "demo":
            snapshot = parse_snapshot(demo_snapshot())
            # These lows are deliberately synthetic, not derived from real quotes.
            lows = {market.market: {series.symbol: tuple(LowBar(bar.date, bar.close * Fraction(99, 100), bar.available_at)
                                                        for bar in series.bars) for series in market.series}
                    for market in snapshot.markets}
            source_name = "合成示範資料（非真實行情）"
        elif (settings.STOCK_REPORT_SOURCE == "finmind-local" and settings.DEBUG
              and settings.STOCK_REPORT_SAMPLE_DIR):
            source = build_research_snapshot(settings.STOCK_REPORT_SAMPLE_DIR)
            snapshot = parse_snapshot(source.snapshot)
            lows = {}
            for market in snapshot.markets:
                low_source = build_research_low_input(settings.STOCK_REPORT_SAMPLE_DIR, market.market)
                if low_source.quality["manifest_sha256"] != source.quality["manifest_sha256"]:
                    raise DataSourceError("source_changed", "The source changed while preparing a preview.")
                lows[market.market] = low_source.lows
            source_name = "本機非商業研究樣本（調整口徑未核實）"
        else:
            return {"status": "data_unavailable", "reason_codes": ["source_not_configured"],
                    "message": "資料來源尚未就緒；目前只能確認並保存設定。", "settings_digest": digest}
        markets, rules = [], {}
        for market in snapshot.markets:
            selected = config["markets"][market.market]
            symbols = {item.symbol for item in market.universe}
            swing = selected["swing"]
            if selected["benchmark"] not in symbols or (swing and swing["benchmark"] not in symbols):
                return {"status": "data_unavailable", "reason_codes": ["benchmark_not_available"],
                        "source_name": source_name, "settings_digest": digest,
                        "message": "比較基準不在目前資料來源中；設定可保存，但還不能產生股票清單。"}
            markets.append(replace(market, benchmark=selected["benchmark"], filters=Filters(**selected["filters"])))
            if swing:
                calendar = {session.date for session in market.sessions}
                first, second = date.fromisoformat(swing["first"]), date.fromisoformat(swing["second"])
                if first not in calendar or second not in calendar:
                    return {"status": "data_unavailable", "reason_codes": ["selected_dates_not_available"],
                            "source_name": source_name, "settings_digest": digest,
                            "message": "低點日期尚未包含在目前交易日曆中；設定可保存，清單仍未定。"}
                rules[market.market] = SwingRule(swing["benchmark"], first, second,
                                                swing["left"], swing["right"], swing["radius"])
        source_id = snapshot.snapshot_id
        effective = replace(snapshot, snapshot_id=f"{source_id}-settings-{digest}", markets=tuple(markets))
        result = preview(effective, swing_rules=rules, lows=lows)
        result.update(source_name=source_name, source_snapshot_id=source_id, settings_digest=digest)
        return result
    except (DataSourceError, SnapshotValidationError, SwingConfigurationError):
        return {"status": "data_unavailable", "reason_codes": ["source_cannot_be_evaluated"],
                "message": "資料目前無法完成計算；設定可保存，不代表已找到或沒有符合股票。", "settings_digest": digest}
