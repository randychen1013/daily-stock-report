"""Independent, synthetic inputs for public API behavior tests."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import socket

import pytest

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", ""})


def _is_loopback_address(family: int, address: object) -> bool:
    if family not in (socket.AF_INET, socket.AF_INET6):
        return True
    if isinstance(address, tuple) and address:
        host = str(address[0]).strip().lower()
        return host in _LOOPBACK_HOSTS or host.startswith("127.")
    return False


@pytest.fixture(autouse=True)
def block_non_loopback_network(request, monkeypatch):
    """Fail closed if any unit/integration test attempts an outbound non-loopback connection."""
    if request.node.get_closest_marker("allow_network"):
        return
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def guarded_connect(self, address):
        if not _is_loopback_address(self.family, address):
            raise RuntimeError(f"Outbound network blocked in tests: {address!r}")
        return real_connect(self, address)

    def guarded_connect_ex(self, address):
        if not _is_loopback_address(self.family, address):
            raise RuntimeError(f"Outbound network blocked in tests: {address!r}")
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)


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
