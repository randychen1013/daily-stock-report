"""Compose existing screen and low comparisons on one immutable snapshot."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from .models import Snapshot
from .screen import report_to_dict, screen
from .swings import LowBar, RULE_VERSION, SwingConfigurationError, compare_swing_lows


@dataclass(frozen=True)
class SwingRule:
    benchmark: str
    first: date
    second: date
    left: int
    right: int
    radius: int


def _market_mapping(value, names):
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise SwingConfigurationError("invalid_preview_mapping", "Preview options must be market mappings.")
    if any(not isinstance(name, str) or name not in names for name in value):
        raise SwingConfigurationError("unknown_preview_market", "Preview options reference an undeclared market.")
    return value


def _and(base, swing):
    if base is False or swing is False:
        return False
    if base is True and swing is True:
        return True
    return None


def preview(snapshot: Snapshot, *, swing_rules: Mapping[str, SwingRule] | None = None,
            lows: Mapping[str, Mapping[str, tuple[LowBar, ...]]] | None = None) -> dict:
    """Return a deterministic AND preview without changing the ranking universe.

    The caller supplies a validated snapshot and lows with the same declared
    price basis and cutoff. This function validates enabled low-series inputs;
    it does not verify a provider's corporate-action adjustments. Disabling a
    swing rule creates no low-price coverage requirement.
    """
    if not isinstance(snapshot, Snapshot):
        raise SwingConfigurationError("invalid_preview_snapshot", "Provide a validated snapshot for preview.")
    names = {market.market for market in snapshot.markets}
    rules = _market_mapping(swing_rules, names)
    low_maps = _market_mapping(lows, names)
    if any(not isinstance(rule, SwingRule) for rule in rules.values()):
        raise SwingConfigurationError("invalid_swing_rule", "Each enabled market needs an explicit SwingRule.")

    base = report_to_dict(screen(snapshot))
    base_markets = {market["market"]: market for market in base["markets"]}
    comparisons, markets = {}, []
    for market in sorted(snapshot.markets, key=lambda item: item.market):
        base_market = base_markets[market.market]
        rule = rules.get(market.market)
        swing = None
        swing_rows = {}
        if rule is not None:
            swing = compare_swing_lows(
                market, low_maps.get(market.market, {}), rule.benchmark, rule.first, rule.second,
                left=rule.left, right=rule.right, radius=rule.radius,
            )
            comparisons[market.market] = swing
            swing_rows = {item["symbol"]: item for item in swing["securities"]}
        incomplete = base_market["status"] == "incomplete" or (swing is not None and swing["status"] == "incomplete")
        securities = []
        for item in sorted(base_market["securities"], key=lambda row: row["symbol"]):
            swing_match = None if swing is None else swing_rows[item["symbol"]]["matches"]
            combined = item["matches"] if swing is None else _and(item["matches"], swing_match)
            securities.append({
                "symbol": item["symbol"], "base_matches": item["matches"],
                "swing_matches": swing_match, "matches": None if incomplete else combined,
            })
        markets.append({
            "market": market.market, "as_of": market.as_of.isoformat(),
            "swing_enabled": swing is not None, "status": "incomplete" if incomplete else "complete",
            "matched_symbols": None if incomplete else [item["symbol"] for item in securities if item["matches"] is True],
            "unresolved_symbols": [item["symbol"] for item in securities if item["matches"] is None],
            "securities": securities,
        })
    result = {
        "preview_version": "1", "snapshot_id": snapshot.snapshot_id, "is_demo": snapshot.is_demo,
        "price_basis": snapshot.price_basis, "cutoff": snapshot.cutoff.isoformat(),
        "mode": base["mode"], "scope": base["scope"],
        "rule_versions": {"rs": snapshot.rule_version, "swings": RULE_VERSION},
        "status": "incomplete" if any(market["status"] == "incomplete" for market in markets) else "complete",
        "base_report": base, "low_comparisons": comparisons, "markets": markets,
    }
    if "research_warnings" in base:
        result["research_warnings"] = list(base["research_warnings"])
    return result
