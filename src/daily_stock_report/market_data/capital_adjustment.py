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


def _non_negative_exact(value: object) -> Fraction:
    if type(value) not in (int, Fraction) or value < 0:
        raise ValueError('Expected a non-negative exact integer or Fraction')
    return Fraction(value)


def _validate_identity(symbol: object, effective_date: object) -> None:
    if (not isinstance(symbol, str) or not symbol
            or symbol != symbol.strip()
            or any(ord(character) < 32 or ord(character) == 127 for character in symbol)):
        raise ValueError('Invalid capital action symbol')
    if type(effective_date) is not date:
        raise ValueError('Capital action effective_date must be a date')


@dataclass(frozen=True)
class Action:
    """One verified event, with new/old shares on its effective trading date.

    ``old_shares`` and ``new_shares`` are any proportional positive exact
    quantities. Ordinary cash dividends must have ratio 1:1 and are ignored.
    Cash capital reductions, subscription rights and spin-offs are unsupported
    on ``Action`` directly; use ``CashReductionAction`` or ``RightsIssueAction``
    so callers must provide exact capital-return or subscription-price terms.
    Same-day separate capital actions must be resolved/composed upstream.
    """
    symbol: str
    effective_date: date
    kind: str
    old_shares: Fraction | int = 1
    new_shares: Fraction | int = 1

    def __post_init__(self) -> None:
        _validate_identity(self.symbol, self.effective_date)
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


@dataclass(frozen=True)
class CashReductionAction:
    """Verified capital reduction (deficit offset or return-of-capital).

    When ``cash_return_per_old_share == 0`` (deficit offset), the backward factor
    equals ``old_shares / new_shares`` like a reverse split. When cash capital
    is returned per old share, ``prior_close > cash_return_per_old_share`` is
    required so the capital return is removed via
    ``((prior_close - cash_return_per_old_share) / prior_close) * (old / new)``.
    """

    symbol: str
    effective_date: date
    old_shares: Fraction | int
    new_shares: Fraction | int
    cash_return_per_old_share: Fraction | int = 0
    prior_close: Fraction | int | None = None

    def __post_init__(self) -> None:
        _validate_identity(self.symbol, self.effective_date)
        old = _positive_exact(self.old_shares)
        new = _positive_exact(self.new_shares)
        cash_return = _non_negative_exact(self.cash_return_per_old_share)
        prior: Fraction | None
        if cash_return > 0:
            if self.prior_close is None:
                raise ValueError('Return-of-capital reduction requires prior_close')
            prior = _positive_exact(self.prior_close)
            if prior <= cash_return:
                raise ValueError('prior_close must exceed cash_return_per_old_share')
        elif self.prior_close is not None:
            prior = _positive_exact(self.prior_close)
        else:
            prior = None
        object.__setattr__(self, 'old_shares', old)
        object.__setattr__(self, 'new_shares', new)
        object.__setattr__(self, 'cash_return_per_old_share', cash_return)
        object.__setattr__(self, 'prior_close', prior)

    @property
    def kind(self) -> str:
        """Distinct capital-action kind key used for conflict checks."""
        return 'cash_reduction'

    @property
    def factor(self) -> Fraction:
        """Exact backward multiplier excluding ordinary cash dividends."""
        share_ratio = self.old_shares / self.new_shares
        if self.cash_return_per_old_share == 0:
            return share_ratio
        assert self.prior_close is not None
        return ((self.prior_close - self.cash_return_per_old_share) / self.prior_close) * share_ratio


@dataclass(frozen=True)
class RightsIssueAction:
    """Verified paid rights subscription, optionally paired with same-day bonus shares.

    Uses pure capital-event basis (excluding ordinary cash dividends):
    ``factor = (prior_close + subscription_price * rights_ratio) / (prior_close * (1 + bonus_ratio + rights_ratio))``.
    """

    symbol: str
    effective_date: date
    rights_shares_per_old_share: Fraction | int
    subscription_price: Fraction | int
    prior_close: Fraction | int
    bonus_shares_per_old_share: Fraction | int = 0

    def __post_init__(self) -> None:
        _validate_identity(self.symbol, self.effective_date)
        rights = _positive_exact(self.rights_shares_per_old_share)
        sub_price = _positive_exact(self.subscription_price)
        prior = _positive_exact(self.prior_close)
        bonus = _non_negative_exact(self.bonus_shares_per_old_share)
        object.__setattr__(self, 'rights_shares_per_old_share', rights)
        object.__setattr__(self, 'subscription_price', sub_price)
        object.__setattr__(self, 'prior_close', prior)
        object.__setattr__(self, 'bonus_shares_per_old_share', bonus)

    @property
    def kind(self) -> str:
        """Distinct capital-action kind key used for conflict checks."""
        return 'rights_issue'

    @property
    def factor(self) -> Fraction:
        """Exact backward dilution multiplier excluding ordinary cash dividends."""
        numerator = self.prior_close + self.subscription_price * self.rights_shares_per_old_share
        denominator = self.prior_close * (
            1 + self.bonus_shares_per_old_share + self.rights_shares_per_old_share
        )
        return numerator / denominator


CapitalAction = Action | CashReductionAction | RightsIssueAction
_ACTION_TYPES = (Action, CashReductionAction, RightsIssueAction)


def apply_adjustments(
    raw: Mapping[date, Fraction | int],
    actions: Iterable[CapitalAction],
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
        raise ValueError('Expected an iterable of capital action instances') from None
    if any(type(action) not in _ACTION_TYPES for action in events):
        raise ValueError('Expected capital action instances')
    if len({action.symbol for action in events}) > 1:
        raise ValueError('Cannot adjust one series with multiple symbols')
    unique: dict[date, CapitalAction] = {}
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
