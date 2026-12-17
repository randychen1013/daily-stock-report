"""Replay Taiwan exchange terms against the unmodified daily price history."""
from dataclasses import replace
from datetime import date
from fractions import Fraction

from .capital_adjustment import Action, CashReductionAction, RightsIssueAction, apply_adjustments

# See docs/data-quality/2026-12-18-tw-actions.md. Dates are effective sessions.
# Report, date, last raw close, halt start, terms. Rights terms are free shares
# per thousand, issued shares, subscription price, shareholder shares and
# subscriptions per thousand. Reduction terms are new shares per thousand and refund.
REVIEWED = {
    "5434": ("twse_rights", "2026-11-18", "478", "", "0", "2500000", "400", "1875000", "9.66455076"),
    "6924": ("twse_rights", "2026-11-19", "134.5", "", "0", "1630000", "103", "1304000", "63.22730799"),
    "4562": ("twse_rights", "2026-11-20", "25.65", "", "0", "13050000", "23", "10440000", "119.25159345"),
    "3706": ("twse_rights", "2026-11-27", "60.1", "", "0", "120000000", "52", "96000000", "65.75641004"),
    "2345": ("twse_rights", "2026-12-04", "1720", "", "0", "10000000", "1217", "7500000", "13.36617498"),
    "2646": ("twse_rights", "2026-12-07", "18.95", "", "0", "300000000", "15.5", "240000000", "79.76774292"),
    "6657": ("twse_rights", "2026-12-10", "31.1", "", "0", "10000000", "30", "7500000", "84.41288028"),
    "2236": ("twse_rights", "2026-12-11", "89.9", "", "24.2", "0", "0", "0", "0"),
    "5475": ("tpex_rights", "2026-11-16", "211", "", "0", "12000000", "140", "9600000", "75.51502605"),
    "6160": ("tpex_rights", "2026-12-03", "10.15", "", "0", "11000000", "10", "8250000", "120.45708866"),
    "6596": ("tpex_rights", "2026-12-10", "97.9", "", "0", "5000000", "89", "3750000", "98.68421053"),
    "7715": ("tpex_rights", "2026-12-10", "20", "", "0", "10000000", "20", "8000000", "243.13153416"),
    "6725": ("tpex_rights", "2026-12-11", "178", "", "0", "2500000", "160", "1875000", "50.49824939"),
    "3714": ("twse_reduction", "2026-11-16", "56.7", "2026-11-05", "542.0491512", "4.579508"),
    "1808": ("twse_reduction", "2026-11-23", "31", "2026-11-12", "800", "2"),
    "2431": ("twse_reduction", "2026-12-14", "7.91", "2026-12-03", "727.6355244", "0"),
    "4534": ("tpex_reduction", "2026-11-16", "25.45", "2026-11-05", "792.60032", "0"),
    "8291": ("tpex_reduction", "2026-11-30", "25.5", "2026-11-19", "490", "0"),
    "3117": ("tpex_emerging_notice", "2026-12-14", "15.9", "2026-12-03", "802.63157895", "0"),
    "0053": ("twse_etf_split", "2026-12-08", "214.75", "2026-12-02", "8"),
    "00662": ("twse_etf_split", "2026-11-17", "117.8", "2026-11-11", "5"),
}


def capital_action(symbol, terms):
    report, day, prior, halt, *numbers = terms
    effective, close = date.fromisoformat(day), Fraction(prior)
    if close <= 0 or (halt and date.fromisoformat(halt) >= effective):
        raise ValueError("Invalid pre-event reference")
    if report in ("twse_rights", "tpex_rights") and not halt:
        bonus, total, subscription, owners, rate = map(Fraction, numbers)
        if total > 0 and 0 < owners <= total and rate > 0:
            return RightsIssueAction(symbol, effective, rate * total / (1000 * owners),
                                     subscription, close, bonus / 1000)
        if bonus > 0 and total == subscription == owners == rate == 0:
            return Action(symbol, effective, "stock_dividend", 1000, 1000 + bonus)
    if report in ("twse_reduction", "tpex_reduction", "tpex_emerging_notice") and halt:
        shares, refund = map(Fraction, numbers)
        if 0 < shares < 1000:
            return CashReductionAction(symbol, effective, 1000, shares, refund, close)
    if report in ("twse_par", "tpex_par") and halt:
        ratio, = map(Fraction, numbers)
        return Action(symbol, effective, "par_value_change", 1, ratio)
    if report == "twse_etf_split" and halt:
        ratio, = map(Fraction, numbers)
        return Action(symbol, effective, "split", 1, ratio)
    raise ValueError("Unconfirmed capital terms")


def apply_verified(market, quality):
    """Apply each new event exactly once, only after matching both sides of its boundary."""
    watch = quality.get("capital_event_watch") or {}
    baseline = quality.get("capital_actions_evidence_as_of", "")
    applied = quality["applied_capital_events"] = []
    sessions = {s.date for s in market.sessions}
    terms = {(row[0], row[1], sym): row for sym, row in REVIEWED.items()}
    conflicts = {tuple(key) for key in watch.get("conflicts", [])}
    seen = {(report, day, sym) for report, entries in watch.get("events", {}).items() for day, sym in entries}
    for sym, row in watch.get("terms", []):
        key = (row[0], row[1], sym)
        if key in seen:
            if key in terms and terms[key] != tuple(row):
                conflicts.add(key)
            else:
                terms[key] = tuple(row)
    actions = {}
    for key, row in sorted(terms.items()):
        report, day, sym = key
        if not baseline < day <= market.as_of.isoformat() or key in conflicts:
            continue
        try:
            action = capital_action(sym, row)
            inst = market.instrument(sym)
            expected = {"twse_etf_split": {"etf"}, "tpex_emerging_notice": {"emerging"}}
            if inst.kind not in expected.get(report, {"stock", "common_stock"}):
                continue
            prices = market.prices(sym) or {}
            effective = action.effective_date
            cutoff = date.fromisoformat(row[3]) if row[3] else effective
            previous = max((day for day in sessions if day < cutoff), default=None)
            if (previous is None or prices.get(previous) != Fraction(row[2]) or effective not in prices
                    or any(cutoff <= d < effective for d in prices)):
                continue
        except (ValueError, TypeError, ZeroDivisionError):
            continue
        actions.setdefault((sym, effective), []).append((key, action))
    by_symbol = {}
    for entries in actions.values():
        if len(entries) != 1:
            continue
        key, action = entries[0]
        applied.append(list(key))
        by_symbol.setdefault(action.symbol, []).append(action)
    result = []
    for series in market.series:
        if series.symbol in by_symbol:
            values = apply_adjustments(market.prices(series.symbol), by_symbol[series.symbol], market.as_of)
            series = replace(series, bars=tuple(replace(b, close=values[b.date]) for b in series.bars))
        result.append(series)
    return replace(market, series=tuple(result))
