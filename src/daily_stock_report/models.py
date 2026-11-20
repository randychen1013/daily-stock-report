"""Immutable contracts shared by the offline calculation modules."""

from dataclasses import dataclass
from datetime import date, datetime
from fractions import Fraction


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    path: str
    message: str


class SnapshotValidationError(ValueError):
    def __init__(self, issues: tuple[ValidationIssue, ...]):
        self.issues = tuple(sorted(issues, key=lambda x: (x.path, x.code, x.message)))
        super().__init__("; ".join(f"{i.path}: {i.message}" for i in self.issues))


@dataclass(frozen=True)
class Session:
    date: date
    closed_at: datetime


@dataclass(frozen=True)
class Instrument:
    symbol: str
    kind: str
    listed_on: date | None
    history_start: date | None = None


@dataclass(frozen=True)
class Bar:
    date: date
    close: Fraction
    available_at: datetime


@dataclass(frozen=True)
class PriceSeries:
    symbol: str
    price_basis: str
    bars: tuple[Bar, ...]


@dataclass(frozen=True)
class Filters:
    rs_threshold: int | None
    rs_operator: str
    sma_enabled: bool
    rs_line_mode: str | None


@dataclass(frozen=True)
class Market:
    market: str
    as_of: date
    calendar_id: str
    calendar_version: str
    universe_id: str
    universe_version: str
    sessions: tuple[Session, ...]
    universe: tuple[Instrument, ...]
    series: tuple[PriceSeries, ...]
    benchmark: str | None
    filters: Filters
    cutoff: datetime
    price_basis: str
    rule_version: str

    def __post_init__(self) -> None:
        inst_map: dict[str, Instrument] = {}
        for inst in self.universe:
            inst_map.setdefault(inst.symbol, inst)
        series_map: dict[str, PriceSeries] = {}
        for item in self.series:
            series_map.setdefault(item.symbol, item)
        session_map: dict[date, int] = {}
        for idx, session in enumerate(self.sessions):
            session_map.setdefault(session.date, idx)
        # Keep lookup maps outside dataclass fields so dataclasses.asdict() & snapshot_id hashes stay unchanged.
        object.__setattr__(self, "_instrument_index", inst_map)
        object.__setattr__(self, "_series_index", series_map)
        object.__setattr__(self, "_session_index", session_map)

    def instrument(self, symbol: str) -> Instrument:
        inst = self._instrument_index.get(symbol)
        if inst is not None:
            return inst
        raise ValueError("Unknown symbol in market")

    def prices(self, symbol: str) -> dict[date, Fraction] | None:
        self.instrument(symbol)
        series = self._series_index.get(symbol)
        if series is not None:
            return {bar.date: bar.close for bar in series.bars}
        return None

    def history(self, symbol: str) -> int:
        instrument = self.instrument(symbol)
        start = (instrument.history_start if self.history_is_lower_bound(symbol)
                 else instrument.listed_on)
        if start is None:
            return 0
        idx = self._session_index.get(start)
        if idx is None:
            raise StopIteration
        return len(self.sessions) - idx

    def history_is_lower_bound(self, symbol: str) -> bool:
        listed = self.instrument(symbol).listed_on
        return listed is None or listed < self.sessions[0].date


@dataclass(frozen=True)
class Snapshot:
    schema_version: str
    snapshot_id: str
    is_demo: bool
    price_basis: str
    rule_version: str
    cutoff: datetime
    markets: tuple[Market, ...]


@dataclass(frozen=True)
class CoverageIssue:
    symbol: str
    reason_code: str
    dates: tuple[date, ...] = ()


@dataclass(frozen=True)
class ScoreResult:
    symbol: str
    history_sessions: int
    periods: tuple[int, ...]
    weights: tuple[Fraction, ...]
    raw: Fraction | None
    sorting_score: str | None
    score_status: str
    reason_codes: tuple[str, ...] = ()
    missing_dates: tuple[date, ...] = ()


@dataclass(frozen=True)
class RankResult:
    sorting_score: str
    rs: int | None
    ranking_status: str


@dataclass(frozen=True)
class ConditionResult:
    name: str
    state: str
    reason_codes: tuple[str, ...] = ()
    coverage_issues: tuple[CoverageIssue, ...] = ()


@dataclass(frozen=True)
class SecurityResult:
    symbol: str
    kind: str
    listed_on: date | None
    history_sessions: int
    short_history: bool
    periods: tuple[int, ...]
    weights: tuple[Fraction, ...]
    raw: Fraction | None
    sorting_score: str | None
    rs: int | None
    score_status: str
    ranking_status: str
    reason_codes: tuple[str, ...]
    conditions: tuple[ConditionResult, ...]
    matches: bool | None
    history_start: date | None = None
    history_sessions_is_lower_bound: bool = False


@dataclass(frozen=True)
class Counts:
    declared: int
    ranking_eligible: int
    excluded_asset: int
    scoreable: int
    insufficient_history: int
    source_incomplete: int
    ranked: int
    matched: int | None


@dataclass(frozen=True)
class MarketReport:
    market: str
    as_of: date
    calendar_id: str
    calendar_version: str
    universe_id: str
    universe_version: str
    benchmark: str | None
    filters: Filters
    status: str
    ranking_status: str
    counts: Counts
    reason_codes: tuple[str, ...]
    coverage_issues: tuple[CoverageIssue, ...]
    matched_symbols: tuple[str, ...] | None
    securities: tuple[SecurityResult, ...]


@dataclass(frozen=True)
class Report:
    schema_version: str
    snapshot_id: str
    is_demo: bool
    price_basis: str
    rule_version: str
    cutoff: datetime
    mode: str
    scope: str
    status: str
    markets: tuple[MarketReport, ...]
