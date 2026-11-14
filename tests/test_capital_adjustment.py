"""Exact share transformations, never inferred from rounded reference prices."""
from dataclasses import FrozenInstanceError
from datetime import date, datetime
from fractions import Fraction

import pytest

from daily_stock_report.market_data.capital_adjustment import (
    Action,
    CashReductionAction,
    RightsIssueAction,
    apply_adjustments,
)


D1, D2, D3, D4 = (date(2026, 1, n) for n in range(1, 5))


def test_split_applies_to_dates_before_effective_only_and_preserves_gaps():
    raw = {D3: Fraction(26), D1: Fraction(100)}
    split = Action('A', D3, 'split', 1, 4)
    assert apply_adjustments(raw, [split], D3) == {D1: Fraction(25), D3: Fraction(26)}
    assert raw == {D3: Fraction(26), D1: Fraction(100)}


def test_repeated_events_compound_exactly_without_mutating_actions():
    actions = (Action('A', D2, 'stock_dividend', 5, 7),
               Action('A', D3, 'par_value_change', 1, 4))
    result = apply_adjustments({D1: 100, D2: 72, D3: 19}, actions, D3)
    assert result == {D1: Fraction(125, 7), D2: Fraction(18), D3: Fraction(19)}
    assert actions[0].factor == Fraction(5, 7)


def test_reverse_split_increases_historical_prices():
    action = Action('A', D2, 'reverse_split', 4, 1)
    assert apply_adjustments({D1: 5, D2: 21}, [action], D2) == {D1: 20, D2: 21}


def test_ordinary_cash_dividend_does_not_erase_cash_gap_or_conflict_with_stock():
    cash = Action('A', D2, 'ordinary_cash_dividend')
    stock = Action('A', D2, 'stock_dividend', 5, 7)
    assert cash.factor == 1
    assert apply_adjustments({D1: 100, D2: 70}, [cash, stock, cash], D2) == {
        D1: Fraction(500, 7), D2: Fraction(70)}


def test_identical_cross_source_capital_ratio_is_applied_once():
    actions = [Action('A', D2, 'par_value_change', 1, 4),
               Action('A', D2, 'par_value_change', 10, 40)]
    assert apply_adjustments({D1: 100}, actions, D3) == {D1: Fraction(25)}


@pytest.mark.parametrize('second_kind,old,new', [('split', 1, 2), ('stock_dividend', 5, 7), ('par_value_change', 1, 4)])
def test_different_same_day_ratios_or_kinds_require_caller_to_resolve_or_compose(second_kind, old, new):
    actions = [Action('A', D2, 'split', 1, 4),
               Action('A', D2, second_kind, old, new)]
    with pytest.raises(ValueError, match='Conflicting same-day capital actions'):
        apply_adjustments({D1: 100}, actions, D3)


def test_future_actions_are_not_applied_and_boundary_action_does_apply():
    actions = [Action('A', D3, 'split', 1, 2), Action('A', D4, 'split', 1, 5)]
    assert apply_adjustments({D1: 100, D3: 51}, actions, D3) == {D1: 50, D3: 51}


def test_action_is_frozen_and_normalizes_exact_integer_shares():
    action = Action('A', D2, 'split', Fraction(3, 2), 6)
    assert action.old_shares == Fraction(3, 2)
    assert action.new_shares == Fraction(6)
    assert action.factor == Fraction(1, 4)
    with pytest.raises(FrozenInstanceError):
        action.new_shares = Fraction(9)


@pytest.mark.parametrize('kind', ['cash_reduction', 'rights', 'spin_off', '', None])
def test_unsupported_kinds_are_rejected_instead_of_becoming_noops(kind):
    with pytest.raises(ValueError, match='Unsupported capital action kind'):
        Action('A', D2, kind)


@pytest.mark.parametrize('value', [0, -1, Fraction(-1, 2), True, False, 1.0, '1', None])
@pytest.mark.parametrize('field', ['old_shares', 'new_shares'])
def test_action_requires_exact_positive_shares(field, value):
    arguments = {'old_shares': 1, 'new_shares': 4, field: value}
    with pytest.raises(ValueError):
        Action('A', D2, 'split', **arguments)


def test_cash_action_cannot_smuggle_a_share_transformation():
    with pytest.raises(ValueError):
        Action('A', D2, 'ordinary_cash_dividend', 1, 2)


@pytest.mark.parametrize('symbol', ['', ' A', 'A ', 'A\n', None])
def test_action_rejects_invalid_symbol(symbol):
    with pytest.raises(ValueError):
        Action(symbol, D2, 'split', 1, 2)


@pytest.mark.parametrize('day', ['2026-01-02', datetime(2026, 1, 2), None])
def test_action_rejects_non_date_effective_day(day):
    with pytest.raises(ValueError):
        Action('A', day, 'split', 1, 2)


@pytest.mark.parametrize('raw', [{D1: 0}, {D1: -1}, {D1: True}, {D1: 1.0},
                                 {D1: '1'}, {datetime(2026, 1, 1): 1},
                                 {D4: 1}, [], None])
def test_invalid_or_future_raw_bars_are_rejected(raw):
    with pytest.raises(ValueError):
        apply_adjustments(raw, [], D3)


def test_actions_for_multiple_securities_are_not_mixed_in_one_series():
    actions = [Action('A', D2, 'split', 1, 2), Action('B', D3, 'split', 1, 2)]
    with pytest.raises(ValueError, match='multiple symbols'):
        apply_adjustments({D1: 100}, actions, D3)


@pytest.mark.parametrize('actions', [[object()], ['split'], None])
def test_invalid_action_collections_are_rejected(actions):
    with pytest.raises(ValueError):
        apply_adjustments({D1: 100}, actions, D3)


@pytest.mark.parametrize('as_of', ['2026-01-03', datetime(2026, 1, 3), None])
def test_as_of_requires_a_date(as_of):
    with pytest.raises(ValueError):
        apply_adjustments({D1: 100}, [], as_of)


def test_empty_bars_and_generator_actions_are_supported():
    assert apply_adjustments({}, (Action('A', D2, 'split', 1, 4) for _ in range(2)), D3) == {}
    assert apply_adjustments({D1: 100}, [], D3) == {D1: Fraction(100)}


def test_exact_stock_factor_differs_from_rounded_exchange_reference():
    # 2540: stock dividend 4 with event-time par 10 => 1.4 new shares per old.
    # Cash dividend 1 is deliberately retained; reference 56.07 is not a factor.
    action = Action('2540', D2, 'stock_dividend', 5, 7)
    result = apply_adjustments({D1: Fraction('79.5'), D2: Fraction('56.07')}, [action], D2)
    assert result[D1] == Fraction(795, 14)
    assert result[D2] == Fraction(5607, 100)
    assert result[D1] != Fraction('56.07')


def test_cash_reduction_with_return_of_capital_computes_exact_factor():
    # Example modeled after TWSE 2607 (prior=35, new/old=0.5, cash_return=5 -> ref=60)
    action = CashReductionAction(
        symbol='2607',
        effective_date=D2,
        old_shares=2,
        new_shares=1,
        cash_return_per_old_share=5,
        prior_close=35,
    )
    assert action.kind == 'cash_reduction'
    assert action.factor == Fraction(12, 7)
    result = apply_adjustments({D1: 35, D2: 60}, [action], D3)
    assert result == {D1: Fraction(60), D2: Fraction(60)}
    with pytest.raises(FrozenInstanceError):
        action.new_shares = Fraction(2)


def test_deficit_offset_cash_reduction_allows_zero_cash_without_prior_close():
    action = CashReductionAction(
        symbol='4414',
        effective_date=D2,
        old_shares=Fraction('1000'),
        new_shares=Fraction('263.5078'),
    )
    assert action.cash_return_per_old_share == Fraction(0)
    assert action.factor == Fraction('1000') / Fraction('263.5078')


@pytest.mark.parametrize('kwargs', [
    {'cash_return_per_old_share': -1, 'prior_close': 35},
    {'cash_return_per_old_share': 5, 'prior_close': None},
    {'cash_return_per_old_share': 5, 'prior_close': 5},
    {'cash_return_per_old_share': 6, 'prior_close': 5},
    {'cash_return_per_old_share': 5.0, 'prior_close': 35},
    {'cash_return_per_old_share': 0, 'prior_close': 0},
    {'old_shares': 0, 'new_shares': 1},
])
def test_cash_reduction_rejects_invalid_inputs(kwargs):
    params = {
        'symbol': 'A',
        'effective_date': D2,
        'old_shares': 2,
        'new_shares': 1,
        'cash_return_per_old_share': 0,
        'prior_close': None,
        **kwargs,
    }
    with pytest.raises(ValueError):
        CashReductionAction(**params)


def test_rights_issue_and_combined_bonus_rights_compute_pure_capital_factor():
    pure_rights = RightsIssueAction(
        symbol='1312',
        effective_date=D2,
        rights_shares_per_old_share=Fraction(1, 5),
        subscription_price=20,
        prior_close=40,
    )
    assert pure_rights.kind == 'rights_issue'
    assert pure_rights.factor == Fraction(11, 12)
    assert apply_adjustments({D1: 40, D2: 37}, [pure_rights], D2) == {
        D1: Fraction(110, 3),
        D2: Fraction(37),
    }

    combined = RightsIssueAction(
        symbol='1256',
        effective_date=D2,
        rights_shares_per_old_share=Fraction(1, 5),
        subscription_price=20,
        prior_close=40,
        bonus_shares_per_old_share=Fraction(1, 10),
    )
    # (40 + 20 * 1/5) / (40 * (1 + 1/10 + 1/5)) = 44 / 52 = 11 / 13
    assert combined.factor == Fraction(11, 13)


@pytest.mark.parametrize('kwargs', [
    {'rights_shares_per_old_share': 0},
    {'rights_shares_per_old_share': -1},
    {'subscription_price': 0},
    {'subscription_price': 20.0},
    {'prior_close': 0},
    {'prior_close': None},
    {'bonus_shares_per_old_share': -1},
    {'bonus_shares_per_old_share': True},
])
def test_rights_issue_rejects_invalid_inputs(kwargs):
    params = {
        'symbol': 'A',
        'effective_date': D2,
        'rights_shares_per_old_share': Fraction(1, 5),
        'subscription_price': 20,
        'prior_close': 40,
        'bonus_shares_per_old_share': 0,
        **kwargs,
    }
    with pytest.raises(ValueError):
        RightsIssueAction(**params)


def test_compound_dedup_and_conflict_across_extended_capital_actions():
    reduction = CashReductionAction('A', D2, 2, 1, 5, 35)
    rights = RightsIssueAction('A', D3, Fraction(1, 5), 20, 40)
    future = RightsIssueAction('A', D4, Fraction(1, 10), 10, 50)
    # Duplicate reduction deduplicates cleanly; future event after as_of is ignored
    res = apply_adjustments({D1: 35, D2: 40, D3: 37}, [reduction, reduction, rights, future], D3)
    assert res[D1] == Fraction(35) * Fraction(12, 7) * Fraction(11, 12)
    assert res[D2] == Fraction(40) * Fraction(11, 12)
    assert res[D3] == Fraction(37)

    # Same-day conflicting reduction vs rights is rejected
    conflict = RightsIssueAction('A', D2, Fraction(1, 5), 20, 35)
    with pytest.raises(ValueError, match='Conflicting same-day capital actions'):
        apply_adjustments({D1: 35}, [reduction, conflict], D3)
