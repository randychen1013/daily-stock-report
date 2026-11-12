"""Independent, synthetic inputs for public API behavior tests."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pytest


@pytest.fixture
def payload_factory():
    def make(histories=(64, 127, 190, 253), markets=("TW", "US"), filters=None):
        count = max((253, *histories))
        dates = []
        cursor = date(2026, 11, 11)
        while len(dates) < count:
            if cursor.weekday() < 5:
                dates.append(cursor)
            cursor -= timedelta(days=1)
        dates.reverse()
        payload = {
            "schema_version": "1", "snapshot_id": "test-synthetic-v1", "is_demo": True,
            "price_basis": "split-adjusted-price-v1", "rule_version": "partial-rs-v1",
            "cutoff": "2026-11-11T23:00:00+00:00", "markets": [],
        }
        for market in markets:
            hour = 6 if market == "TW" else 21
            closes = [datetime.combine(d, time(hour), timezone.utc) for d in dates]
            item = {
                "market": market, "as_of": dates[-1].isoformat(),
                "calendar_id": "SYNTHETIC-WEEKDAYS", "calendar_version": "1",
                "universe_id": "SYNTHETIC-TEST", "universe_version": "1",
                "sessions": [{"date": d.isoformat(), "closed_at": c.isoformat()}
                             for d, c in zip(dates, closes)],
                "universe": [], "series": [], "benchmark": f"{market}_INDEX",
                "filters": filters or {"rs_threshold": None, "rs_operator": ">=",
                                       "sma_enabled": False, "rs_line_mode": None},
            }
            for number, history in enumerate((*histories, count)):
                benchmark = number == len(histories)
                symbol = f"{market}_INDEX" if benchmark else f"{market}_S{number}"
                item["universe"].append({"symbol": symbol, "kind": "index" if benchmark else "common_stock",
                                         "listed_on": dates[-history].isoformat()})
                bars = []
                for index in range(count - history, count):
                    lag = count - index - 1
                    close = Decimal(100) if benchmark else max(Decimal(20), Decimal(663) - Decimal("1.2") * lag)
                    if not benchmark:
                        close = {63: Decimal(510), 126: Decimal(442), 189: Decimal(390),
                                 252: Decimal("331.5")}.get(lag, close)
                    bars.append({"date": dates[index].isoformat(), "close": str(close),
                                 "available_at": (closes[index] + timedelta(minutes=1)).isoformat()})
                item["series"].append({"symbol": symbol, "price_basis": payload["price_basis"], "bars": bars})
            payload["markets"].append(item)
        return payload
    return make
