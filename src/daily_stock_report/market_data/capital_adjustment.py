"""Apply exact, independently verified share ratios to one raw close series.

This module is a calculator, not a corporate-action source or coverage certificate.
Callers must obtain event-time share ratios and normalize duplicate provider kinds.
It never infers ratios from rounded reference prices, a current par value, cash
amounts, or market-price gaps. Unsupported events require upstream resolution.
"""
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from fractions import Fraction


_CAPITAL_KINDS = frozenset({
    'split', 'reverse_split', 'par_value_change', 'stock_dividend',
})
_CASH_KIND = 'ordinary_cash_dividend'


def _positive_exact(value: object) -> Fraction:
    if type(value) not in (int, Fraction) or value <= 0:
        raise ValueError('Expected a positive exact integer or Fraction')
    return Fraction(value)


@dataclass(frozen=True)
class Action:
    """One verified event, with new/old shares on its effective trading date.

    ``old_shares`` and ``new_shares`` are any proportional positive exact
    quantities. Ordinary cash dividends must have ratio 1:1 and are ignored.
    Cash capital reductions, subscription rights and spin-offs are unsupported;
    the caller must not relabel them as splits to suppress their unresolved risk.
    Same-day separate capital actions must be resolved/composed upstream.
    """
    symbol: str
    effective_date: date
    kind: str
    old_shares: Fraction | int = 1
    new_shares: Fraction | int = 1

    def __post_init__(self) -> None:
        if (not isinstance(self.symbol, str) or not self.symbol
                or self.symbol != self.symbol.strip()
                or any(ord(character) < 32 or ord(character) == 127 for character in self.symbol)):
            raise ValueError('Invalid capital action symbol')
        if type(self.effective_date) is not date:
            raise ValueError('Capital action effective_date must be a date')
        if not isinstance(self.kind, str) or self.kind not in _CAPITAL_KINDS | {_CASH_KIND}:
            raise ValueError('Unsupported capital action kind')
        old = _positive_exact(self.old_shares)
        new = _positive_exact(self.new_shares)
        if self.kind == _CASH_KIND and old != new:
            raise ValueError('An ordinary cash dividend cannot transform shares')
        object.__setattr__(self, 'old_shares', old)
        object.__setattr__(self, 'new_shares', new)

    @property
    def factor(self) -> Fraction:
        """Backward price multiplier; ordinary cash dividends yield one."""
        return self.old_shares / self.new_shares


def apply_adjustments(
    raw: Mapping[date, Fraction | int],
    actions: Iterable[Action],
    as_of: date,
) -> dict[date, Fraction]:
    """Return exact closes, applying each event only to dates before its date.

    Input bars must be positive exact values with date keys no later than as_of.
    The mapping belongs to one security; all actions must share a symbol, whose
    association with the raw series is the caller's responsibility. Future events
    are validated but not applied. Missing bars are retained as gaps, never filled.

    Identical (symbol, effective_date, kind, factor) events are applied once.
    Conflicting ratios or different capital kinds on the same date raise
    ValueError, even if their ratios agree. Normalize cross-source names before
    calling. Ordinary cash dividends can coexist with capital events and cause
    no price adjustment. Invalid inputs also raise ValueError. Inputs are unmodified.
    """
    if type(as_of) is not date or not isinstance(raw, Mapping):
        raise ValueError('Expected a raw price mapping and an as_of date')
    closes: dict[date, Fraction] = {}
    for day, value in raw.items():
        if type(day) is not date or day > as_of:
            raise ValueError('Raw bar date is invalid or after as_of')
        closes[day] = _positive_exact(value)
    try:
        events = tuple(actions)
    except TypeError:
        raise ValueError('Expected an iterable of Action instances') from None
    if any(type(action) is not Action for action in events):
        raise ValueError('Expected Action instances')
    if len({action.symbol for action in events}) > 1:
        raise ValueError('Cannot adjust one series with multiple symbols')
    unique: dict[date, Action] = {}
    for action in events:
        if action.kind == _CASH_KIND:
            continue
        existing = unique.get(action.effective_date)
        if existing is not None:
            if existing.kind != action.kind or existing.factor != action.factor:
                raise ValueError('Conflicting same-day capital actions')
        else:
            unique[action.effective_date] = action
    applicable = [action for day, action in unique.items() if day <= as_of]
    result: dict[date, Fraction] = {}
    for day, close in sorted(closes.items()):
        for action in applicable:
            if day < action.effective_date:
                close *= action.factor
        result[day] = close
    return result
