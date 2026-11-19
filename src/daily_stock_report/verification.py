"""Unfiltered verification columns over a validated declared snapshot.

Calculation cannot attest that a provider supplied the whole market. Preserve
the snapshot provenance and never turn this output into a delivery approval.
"""

from collections import deque
from dataclasses import dataclass
from datetime import date, datetime
from fractions import Fraction

from .models import Market, ScoreResult, Snapshot
from .rs import MIXED_EXCLUDED_KINDS, rank_scores, score_security


@dataclass(frozen=True)
class MovingAverageColumns:
    sma50: Fraction | None
    sma150: Fraction | None
    sma200: Fraction | None
    above_50_150: bool | None
    above_50_200: bool | None
    above_150_200: bool | None
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class RsLineHistory:
    ever_new_high: bool | None
    latest_confirmed_date: date | None
    checked_sessions: int
    requested_sessions: int
    window_complete: bool
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class VerificationSecurity:
    symbol: str
    close: Fraction | None
    moving_averages: MovingAverageColumns
    score: ScoreResult
    pr: int | None
    ranking_status: str
    rs_line: RsLineHistory
    listed_on: date | None = None
    history_start: date | None = None
    history_sessions_is_lower_bound: bool = False
    kind: str = "common_stock"
    equity_pr: int | None = None


@dataclass(frozen=True)
class VerificationMarket:
    market: str
    as_of: date
    benchmark: str | None
    universe_id: str
    universe_version: str
    ranking_status: str
    stock_count: int
    ranked_count: int
    rows: tuple[VerificationSecurity, ...]


@dataclass(frozen=True)
class VerificationExport:
    snapshot_id: str
    is_demo: bool
    schema_version: str
    price_basis: str
    cutoff: datetime
    scope: str
    markets: tuple[VerificationMarket, ...]


def moving_average_columns(market: Market, symbol: str) -> MovingAverageColumns:
    history = market.history(symbol)
    prices = market.prices(symbol) or {}
    averages = []
    reasons = []
    for length in (50, 150, 200):
        if history < length:
            averages.append(None)
            reasons.append(f'insufficient_sma{length}_history')
            continue
        dates = tuple(session.date for session in market.sessions[-length:])
        if any(day not in prices for day in dates):
            averages.append(None)
            reasons.append(f'missing_sma{length}_price')
        else:
            averages.append(sum((prices[day] for day in dates), Fraction(0)) / length)

    def above(left, right):
        return None if left is None or right is None else left > right

    a, b, c = averages
    return MovingAverageColumns(a, b, c, above(a, b), above(a, c), above(b, c), tuple(sorted(reasons)))


def rs_line_history(market: Market, symbol: str) -> RsLineHistory:
    # A true witness settles an existential condition even when some earlier
    # windows are unknown. A negative answer requires all 63 complete checks.
    requested, window = 63, 252
    if market.benchmark is None:
        return RsLineHistory(None, None, 0, requested, False, ('missing_benchmark',))
    stock = market.prices(symbol) or {}
    benchmark = market.prices(market.benchmark) or {}
    count = len(market.sessions)
    starts_at = max(count - market.history(symbol), count - market.history(market.benchmark))
    first = max(0, count - (requested + window - 1))
    anchor_start = max(0, count - requested)
    dates = tuple(session.date for session in market.sessions[first:])
    ratios = [stock[day] / benchmark[day] if day in stock and day in benchmark else None for day in dates]
    missing_prefix = [0]
    for value in ratios:
        missing_prefix.append(missing_prefix[-1] + (value is None))
    previous_highs = deque()
    checked = 0
    latest = None
    reasons = set()
    if count < requested:
        reasons.add('insufficient_rs_line_history')
    for local, (day, value) in enumerate(zip(dates, ratios)):
        position = first + local
        while previous_highs and previous_highs[0][0] < local - window + 1:
            previous_highs.popleft()
        if position >= anchor_start:
            if local < window - 1 or position - window + 1 < starts_at:
                reasons.add('insufficient_rs_line_history')
            elif missing_prefix[local + 1] != missing_prefix[local - window + 1]:
                reasons.add('missing_rs_line_price')
            else:
                checked += 1
                if value > previous_highs[0][1]:
                    latest = day
        if value is not None:
            while previous_highs and previous_highs[-1][1] <= value:
                previous_highs.pop()
            previous_highs.append((local, value))
    complete = checked == requested
    answer = True if latest is not None else False if complete else None
    return RsLineHistory(answer, latest, checked, requested, complete, tuple(sorted(reasons)))


PURE_EQUITY_KINDS: tuple[str, ...] = ("common_stock", "adr", "reit", "stock")


def _market_table(
    market: Market,
    *,
    include_listing_quality: bool = False,
    excluded_kinds: tuple[str, ...] = MIXED_EXCLUDED_KINDS,
) -> VerificationMarket:
    symbols = sorted(item.symbol for item in market.universe if item.kind not in excluded_kinds)
    scores = {symbol: score_security(market, symbol, excluded_kinds=excluded_kinds) for symbol in symbols}
    incomplete = any(score.score_status == 'source_incomplete' for score in scores.values())
    computed = {symbol: score.raw for symbol, score in scores.items() if score.raw is not None}
    ranking_status = 'blocked_incomplete' if incomplete else 'ranked' if len(computed) >= 2 else 'insufficient_population'
    rankings = {} if incomplete else rank_scores(computed)

    equity_symbols = {symbol for symbol in symbols if market.instrument(symbol).kind in PURE_EQUITY_KINDS}
    equity_incomplete = any(scores[symbol].score_status == 'source_incomplete' for symbol in equity_symbols)
    equity_computed = {
        symbol: scores[symbol].raw
        for symbol in equity_symbols
        if scores[symbol].raw is not None
    }
    equity_rankings = {} if equity_incomplete else rank_scores(equity_computed)

    rows = []
    for symbol in symbols:
        instrument = market.instrument(symbol)
        score = scores[symbol]
        status = ('blocked_incomplete' if incomplete else
                  score.score_status if score.score_status != 'computed' else ranking_status)
        rows.append(VerificationSecurity(symbol, (market.prices(symbol) or {}).get(market.as_of),
            moving_average_columns(market, symbol), score,
            rankings[symbol].rs if symbol in rankings else None, status, rs_line_history(market, symbol),
            listed_on=instrument.listed_on if include_listing_quality else None,
            history_start=instrument.history_start if include_listing_quality else None,
            history_sessions_is_lower_bound=include_listing_quality and market.history_is_lower_bound(symbol),
            kind=instrument.kind,
            equity_pr=equity_rankings[symbol].rs if symbol in equity_rankings else None))
    return VerificationMarket(market.market, market.as_of, market.benchmark, market.universe_id,
        market.universe_version, ranking_status, len(rows), sum(row.pr is not None for row in rows), tuple(rows))


def build_verification_export(
    snapshot: Snapshot,
    *,
    excluded_kinds: tuple[str, ...] = MIXED_EXCLUDED_KINDS,
) -> VerificationExport:
    return VerificationExport(snapshot.snapshot_id, snapshot.is_demo, snapshot.schema_version,
        snapshot.price_basis, snapshot.cutoff, 'declared_snapshot_universe',
        tuple(_market_table(market, include_listing_quality=snapshot.schema_version == '4', excluded_kinds=excluded_kinds)
              for market in sorted(snapshot.markets, key=lambda item: item.market)))


def sample_rankings(export: VerificationExport, *, kinds=None) -> dict[str, dict[str, int]]:
    """Rank exact computed raw scores separately, optionally filtered to instrument kinds."""
    allowed = set(kinds) if kinds is not None else None
    return {
        market.market: {
            symbol: rank.rs
            for symbol, rank in rank_scores(
                {
                    row.symbol: row.score.raw
                    for row in market.rows
                    if row.score.score_status == "computed"
                    and row.score.raw is not None
                    and (allowed is None or getattr(row, "kind", "common_stock") in allowed)
                }
            ).items()
            if rank.rs is not None
        }
        for market in export.markets
    }


def verification_to_dict(export: VerificationExport) -> dict:
    def number(value):
        return None if value is None else float(value)

    markets = []
    for market in export.markets:
        rows = []
        for row in market.rows:
            ma, line, score = row.moving_averages, row.rs_line, row.score
            encoded = {
                'symbol': row.symbol, 'kind': row.kind, 'close': number(row.close),
                'sma50': number(ma.sma50), 'sma150': number(ma.sma150), 'sma200': number(ma.sma200),
                'sma50_gt150': ma.above_50_150, 'sma50_gt200': ma.above_50_200, 'sma150_gt200': ma.above_150_200,
                'ma_reason_codes': list(ma.reason_codes), 'pr': row.pr, 'equity_pr': row.equity_pr,
                'pr_status': row.ranking_status,
                'score_status': score.score_status, 'history_sessions': score.history_sessions,
                'short_history': score.history_sessions < 253, 'pr_periods': list(score.periods),
                'pr_weights': [{'period': period, 'numerator': weight.numerator, 'denominator': weight.denominator}
                               for period, weight in zip(score.periods, score.weights)],
                'pr_raw': number(score.raw), 'rs_line_new_high_3m': line.ever_new_high,
                'rs_line_latest_confirmed_high_date': line.latest_confirmed_date.isoformat() if line.latest_confirmed_date else None,
                'rs_line_checked_sessions': line.checked_sessions, 'rs_line_requested_sessions': line.requested_sessions,
                'rs_line_window_complete': line.window_complete, 'rs_line_reason_codes': list(line.reason_codes),
            }
            if export.schema_version == '4':
                encoded.update({
                    'listed_on': row.listed_on.isoformat() if row.listed_on else None,
                    'history_start': row.history_start.isoformat() if row.history_start else None,
                    'history_sessions_is_lower_bound': row.history_sessions_is_lower_bound,
                    'score_reason_codes': list(score.reason_codes),
                    'score_missing_dates': [day.isoformat() for day in score.missing_dates],
                })
            rows.append(encoded)
        markets.append({'market': market.market, 'as_of': market.as_of.isoformat(), 'benchmark': market.benchmark,
            'universe_id': market.universe_id, 'universe_version': market.universe_version,
            'ranking_status': market.ranking_status, 'stock_count': market.stock_count,
            'ranked_count': market.ranked_count, 'rows': rows})
    return {'snapshot_id': export.snapshot_id, 'is_demo': export.is_demo, 'schema_version': export.schema_version,
        'price_basis': export.price_basis, 'cutoff': export.cutoff.isoformat(), 'scope': export.scope, 'markets': markets}
