"""Reproducible synthetic input, not an exchange calendar or market feed."""

from datetime import date, datetime, time, timedelta, timezone

from .snapshot import BASIS, RULE, SCHEMA


def demo_snapshot() -> dict[str, object]:
    dates = []
    cursor = date(2026, 11, 11)
    while len(dates) < 253:
        if cursor.weekday() < 5:
            dates.append(cursor)
        cursor -= timedelta(days=1)
    dates.reverse()
    payload = {
        "schema_version": SCHEMA, "snapshot_id": "synthetic-demo-v1", "is_demo": True,
        "price_basis": BASIS, "rule_version": RULE, "cutoff": "2026-11-11T23:00:00+00:00",
        "markets": [],
    }
    for market_name, hour in (("TW", 6), ("US", 21)):
        closes = [datetime.combine(day, time(hour), timezone.utc) for day in dates]
        market = {
            "market": market_name, "as_of": dates[-1].isoformat(),
            "calendar_id": "SYNTHETIC-WEEKDAYS", "calendar_version": "1",
            "universe_id": f"DEMO-{market_name}", "universe_version": "1",
            "sessions": [{"date": day.isoformat(), "closed_at": closed.isoformat()}
                         for day, closed in zip(dates, closes)],
            "universe": [], "series": [], "benchmark": f"{market_name}_INDEX",
            "filters": {"rs_threshold": 85, "rs_operator": ">=", "sma_enabled": True,
                        "rs_line_mode": "at_high"},
        }
        for number, history in enumerate((64, 127, 190, 253, 253)):
            is_index = number == 4
            symbol = f"{market_name}_INDEX" if is_index else f"{market_name}_S{number}"
            market["universe"].append({"symbol": symbol, "kind": "index" if is_index else "common_stock",
                                       "listed_on": dates[-history].isoformat()})
            bars = []
            for index in range(253 - history, 253):
                lag = 252 - index
                scaled = max(200, 6630 - 12 * lag)
                price = "100" if is_index else f"{scaled // 10}.{scaled % 10}"
                if not is_index:
                    price = {63: "510", 126: "442", 189: "390", 252: "331.5"}.get(lag, price)
                bars.append({"date": dates[index].isoformat(), "close": price,
                             "available_at": (closes[index] + timedelta(minutes=1)).isoformat()})
            market["series"].append({"symbol": symbol, "price_basis": BASIS, "bars": bars})
        payload["markets"].append(market)
    return payload
