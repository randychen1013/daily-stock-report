"""Pure setup, breakout, and forward-observation rules for the daily journal."""
from datetime import datetime
from fractions import Fraction
import math

from .candles import is_zero_volume_source_bar
from .verification import PURE_EQUITY_KINDS

PROFILES = ("setup", "breakout")
HORIZONS = (5, 10, 20)


def default_profiles(market):
    common = {"high_days": 60, "pr_min": 70, "turnover_min": 30_000_000 if market == "TW" else 2_000_000,
              "cost_bps": 30}
    return {
        "setup": {**common, "distance_max": 8, "volume_limit": 0.8, "recent": 5, "prior": 20, "min_pct": 30},
        "breakout": {**common, "volume_limit": 1.5},
    }


def validate_profile(market, profile, raw):
    base = default_profiles(market)[profile]
    if not isinstance(raw, dict) or raw.keys() != base.keys():
        raise ValueError("Incomplete profile")
    bounds = {"pr_min": (1, 99), "turnover_min": (0, 10**12), "cost_bps": (0, 1000),
              "distance_max": (1, 50), "volume_limit": (0.1, 20),
              "recent": (2, 100), "prior": (2, 150), "min_pct": (1, 100)}
    for key, val in raw.items():
        expected = (int, float) if key == "volume_limit" else (int,)
        if type(val) not in expected or abs(val) > 10**12 or not math.isfinite(val):
            raise ValueError(key)
        if key == "high_days":
            if val not in (20, 60, 252):
                raise ValueError(key)
        elif not bounds[key][0] <= val <= bounds[key][1]:
            raise ValueError(key)
    if profile == "setup" and raw["recent"] + raw["prior"] > 252:
        raise ValueError("period")
    return raw


def evaluate(row, profile, rule, contraction=None, *, contraction_known=False):
    data = row["indicators"]
    k = rule["high_days"]
    cap = data.get(f"close_prior_high_{k}")
    close = row["close"] if (data.get("close_valid_span") or 0) >= k else None
    distance = data.get(f"close_vs_prior_high_pct_{k}") if close and cap else None
    atr = data.get("atr14_pct")
    vol = data.get("volume_ratio20")
    pr = row.get("equity_pr")
    sample = row.get("equity_sample_pr")
    equity = pr if pr is not None else sample
    liquidity = data.get("avg_turnover20")
    tests = {
        "stock": row["kind"] in PURE_EQUITY_KINDS,
        "price": None if distance is None else (
            -rule["distance_max"] <= distance and data.get(f"breakout_{k}") is False
            if profile == "setup" else data.get(f"breakout_{k}")
        ),
        "volume": None if vol is None else (
            vol <= rule["volume_limit"] if profile == "setup" else vol >= rule["volume_limit"]
        ),
        "pr": None if equity is None else equity >= rule["pr_min"],
        "liquidity": None if liquidity is None else liquidity >= rule["turnover_min"],
    }
    if data.get("pending_capital_event"):
        tests["corporate_action"] = None
    if profile == "setup":
        tests["contraction"] = True if contraction else (False if contraction_known else None)
    if "corporate_action" in tests:
        state = "unknown"
    else:
        state = "fail" if False in tests.values() else "unknown" if None in tests.values() else "pass"
    return {
        "state": state, "checks": tests, "symbol": row["symbol"], "name": row.get("name", ""),
        "listed_on": row.get("listed_on"), "close": close, "prior_high": cap,
        "distance_pct": None if distance is None else round(distance, 6),
        "atr_extension": round(distance / atr, 4) if atr and distance is not None else None,
        "volume_ratio": vol, "turnover": liquidity, "pr": equity,
        "pr_scope": "official" if pr is not None else "sample" if sample is not None else "unknown",
        "contraction": contraction,
        "sector": next(iter(row.get("sector_names", [])), ""),
    }


def changes(previous, current, *, contiguous):
    results = {}
    for symbol, row in current.items():
        if row["state"] == "pass":
            previous_state = previous.get(symbol, {}).get("state")
            if not contiguous or previous_state == "unknown":
                state = "first_observed"
            else:
                state = "retained" if previous_state in {"first_observed", "new", "retained"} else "new"
            results[symbol] = {**row, "state": state}
    for symbol in previous.keys() - results.keys():
        if previous[symbol]["state"] == "removed":
            continue
        row = current.get(symbol)
        state = "removed" if contiguous and row and row["state"] == "fail" else "unknown"
        results[symbol] = {**(row or previous[symbol]), "state": state}
        if row is None:
            results[symbol]["checks"] = {"universe": None}
    return results


def _price(bar, column=4):
    try:
        val = Fraction(str(bar[column]))
        return val if val > 0 else None
    except (IndexError, ValueError, ZeroDivisionError, TypeError):
        return None


def entry_block(sessions, closes, signal_day, confirmed_at):
    """Require dated proof of availability before the next actual session close."""
    if signal_day not in sessions:
        return "outside_coverage"
    index = sessions.index(signal_day) + 1
    if index == len(sessions):
        return None  # The next session has not yet been published.
    try:
        entry = sessions[index]
        cutoff = datetime.fromisoformat(closes[entry])
        if cutoff.utcoffset() is None or confirmed_at.utcoffset() is None:
            return "unverified_entry"
    except (AttributeError, KeyError, ValueError, TypeError):
        return "unverified_entry"
    return "late_capture" if confirmed_at >= cutoff else None


def forward_path(sessions, signal_day, bars, benchmark, signal_close, signal_high, cost_bps):
    """Enter at the next session close, exit n sessions later, including estimated costs."""
    if signal_day not in sessions:
        return {str(h): {"status": "outside_coverage"} for h in HORIZONS}
    pos = sessions.index(signal_day) + 1
    results = {}
    for h in HORIZONS:
        key = str(h)
        if pos + h >= len(sessions):
            results[key] = {"status": "pending"}
            continue
        segment = sessions[pos:pos + h + 1]
        quotes = [bars.get(d) for d in segment]
        closes = [_price(b) if b and not is_zero_volume_source_bar(b) else None for b in quotes]
        if closes[0] is None:
            results[key] = {"status": "missing_entry"}
            continue
        if any(p is None for p in closes):
            results[key] = {"status": "missing_session"}
            continue
        lows = [_price(b, 7) if len(b) > 7 and b[6] is True else None for b in quotes[1:]]
        start, end = (_price(benchmark.get(d)) for d in (segment[0], segment[-1]))
        stock_pct = float((closes[-1] / closes[0] - 1) * 100)
        net_pct = stock_pct - cost_bps / 100
        ref_pct = float((end / start - 1) * 100) if start and end else None
        anchor = _price(bars.get(signal_day))
        floor = anchor * Fraction(str(signal_high)) / Fraction(str(signal_close)) if anchor and signal_high and signal_close else None
        results[key] = {
            "status": "complete", "entry_date": segment[0], "exit_date": segment[-1],
            "net_pct": round(net_pct, 6),
            "relative_pct": round(net_pct - ref_pct, 6) if ref_pct is not None else None,
            "mae_pct": min(0.0, round(float((min(lows) / closes[0] - 1) * 100), 6)) if all(p is not None for p in lows) else None,
            "lost_breakout": any(price < floor for price in closes) if floor is not None else None,
        }
    return results
