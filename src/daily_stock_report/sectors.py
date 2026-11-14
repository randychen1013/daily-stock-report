"""Pure domain logic for fine-grained sector strength ranking and notification summary."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from typing import Any

from .verification import VerificationMarket, VerificationSecurity

VALID_MARKETS = frozenset({"TW", "US"})


def _valid_label(value: object, *, limit: int = 200) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > limit
        or any(ord(ch) < 32 or 127 <= ord(ch) <= 159 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)
    ):
        raise ValueError("Invalid sector label")
    return value


def _rounded_decimal_text(value: Fraction, places: int = 1) -> str:
    """Format a Fraction to fixed decimal places with ROUND_HALF_UP."""
    scale = 10**places
    numerator = value.numerator * scale
    integer, remainder = divmod(abs(numerator), value.denominator)
    if remainder * 2 >= value.denominator:
        integer += 1
    sign = "-" if value < 0 and integer > 0 else ""
    whole, frac = divmod(integer, scale)
    return f"{sign}{whole}.{frac:0{places}d}" if places > 0 else f"{sign}{whole}"


@dataclass(frozen=True)
class SectorTaxonomy:
    """Versioned fine-grained sector mapping for one market."""

    market: str
    version: str
    source: str
    symbol_sectors: Mapping[str, tuple[str, ...]]
    sector_names: Mapping[str, str]
    unmapped_symbols: tuple[str, ...] = ()

    def __post_init__(self):
        if self.market not in VALID_MARKETS:
            raise ValueError("Invalid taxonomy market")
        _valid_label(self.version, limit=64)
        _valid_label(self.source, limit=128)
        for sec_id, sec_name in self.sector_names.items():
            _valid_label(sec_id, limit=64)
            _valid_label(sec_name, limit=120)
        for sym, sec_ids in self.symbol_sectors.items():
            _valid_label(sym, limit=32)
            for sec_id in sec_ids:
                if sec_id not in self.sector_names:
                    raise ValueError(f"Unknown sector id: {sec_id}")

    def resolve_sectors(self, symbol: str) -> tuple[str, ...]:
        """Return sorted unique sector IDs assigned to symbol."""
        return tuple(sorted(set(self.symbol_sectors.get(symbol, ()))))


@dataclass(frozen=True)
class SectorStrengthRow:
    """Ranked sector strength metrics using exact rational arithmetic."""

    rank: int
    sector_id: str
    sector_name: str
    total_members: int
    eligible_members: int
    strong_members: int
    strong_ratio: Fraction
    average_pr: Fraction
    composite_score: Fraction


@dataclass(frozen=True)
class MarketSectorSummary:
    """Per-market sector ranking summary with explicit coverage boundaries."""

    market: str
    as_of: date
    taxonomy_version: str
    taxonomy_source: str
    min_members: int
    top_n: int
    total_securities: int
    classified_securities: int
    eligible_securities: int
    evaluated_groups: int
    qualified_groups: int
    is_partial_coverage: bool
    coverage_notes: tuple[str, ...]
    top_sectors: tuple[SectorStrengthRow, ...]


def is_strong_member(row: VerificationSecurity, *, effective_pr: int | None = None) -> bool:
    """Return True iff PR > 80 and close > SMA50 > SMA150 > SMA200 strictly."""
    pr = row.pr if effective_pr is None else effective_pr
    ma = row.moving_averages
    return (
        pr is not None
        and pr > 80
        and row.close is not None
        and ma.sma50 is not None
        and ma.sma150 is not None
        and ma.sma200 is not None
        and row.close > ma.sma50 > ma.sma150 > ma.sma200
    )


def _validated_sample_prs(sample_prs: Mapping[str, int] | None) -> dict[str, int]:
    if sample_prs is None:
        return {}
    if not isinstance(sample_prs, Mapping):
        raise ValueError("sample_prs must be a mapping")
    validated: dict[str, int] = {}
    for sym, pr in sample_prs.items():
        if not isinstance(sym, str) or type(pr) is not int or not 1 <= pr <= 99:
            raise ValueError("Invalid sample PR entry")
        validated[sym] = pr
    return validated


def _coverage_notes(
    market: VerificationMarket,
    *,
    classified: int,
    eligible: int,
    total: int,
    unmapped_count: int,
    used_sample_prs: bool = False,
) -> tuple[bool, tuple[str, ...]]:
    notes: list[str] = []
    partial = False
    if market.ranking_status not in ("ranked", "complete") or used_sample_prs:
        partial = True
        notes.append(f"市場PR狀態為 {market.ranking_status}，僅能計算已取得有效PR樣本")
    if classified < total or unmapped_count > 0:
        partial = True
        notes.append(f"分類覆蓋 {classified}/{total} 檔（未歸類 {max(total - classified, unmapped_count)} 檔）")
    if eligible < total:
        partial = True
        notes.append(f"具完整或部分PR成分 {eligible}/{total} 檔（其餘為新上市、停牌或資料未齊）")
    return partial, tuple(notes)


def rank_market_sectors(
    market: VerificationMarket,
    taxonomy: SectorTaxonomy,
    *,
    min_members: int = 5,
    top_n: int = 5,
    sample_prs: Mapping[str, int] | None = None,
) -> MarketSectorSummary:
    """Compute composite strength for every sector in taxonomy and return Top N."""
    if market.market != taxonomy.market:
        raise ValueError("Market and taxonomy market mismatch")
    if type(min_members) is not int or min_members < 1:
        raise ValueError("min_members must be a positive integer")
    if type(top_n) is not int or top_n < 1:
        raise ValueError("top_n must be a positive integer")
    sample_pr_map = _validated_sample_prs(sample_prs)

    buckets: dict[str, list[VerificationSecurity]] = {}
    effective_prs: dict[str, int | None] = {}
    classified_count = 0
    eligible_count = 0
    used_sample_prs = False
    for row in market.rows:
        pr = row.pr if row.pr is not None else sample_pr_map.get(row.symbol)
        if row.pr is None and pr is not None:
            used_sample_prs = True
        effective_prs[row.symbol] = pr
        if pr is not None:
            eligible_count += 1
        sec_ids = taxonomy.resolve_sectors(row.symbol)
        if sec_ids:
            classified_count += 1
            for sec_id in sec_ids:
                buckets.setdefault(sec_id, []).append(row)

    qualified_candidates: list[SectorStrengthRow] = []
    for sec_id, members in buckets.items():
        eligible_rows = [m for m in members if effective_prs[m.symbol] is not None]
        if len(eligible_rows) < min_members:
            continue
        strong_count = sum(
            1 for m in eligible_rows if is_strong_member(m, effective_pr=effective_prs[m.symbol])
        )
        eligible_n = len(eligible_rows)
        strong_ratio = Fraction(strong_count, eligible_n)
        average_pr = (
            sum((Fraction(effective_prs[m.symbol] or 0) for m in eligible_rows), Fraction(0)) / eligible_n
        )
        composite = (strong_ratio * 100 + average_pr) / 2
        qualified_candidates.append(
            SectorStrengthRow(
                rank=0,
                sector_id=sec_id,
                sector_name=taxonomy.sector_names[sec_id],
                total_members=len(members),
                eligible_members=eligible_n,
                strong_members=strong_count,
                strong_ratio=strong_ratio,
                average_pr=average_pr,
                composite_score=composite,
            )
        )

    qualified_candidates.sort(
        key=lambda item: (
            -item.composite_score,
            -item.strong_ratio,
            -item.average_pr,
            -item.eligible_members,
            item.sector_name,
            item.sector_id,
        )
    )
    ranked_top = tuple(
        SectorStrengthRow(
            rank=index,
            sector_id=item.sector_id,
            sector_name=item.sector_name,
            total_members=item.total_members,
            eligible_members=item.eligible_members,
            strong_members=item.strong_members,
            strong_ratio=item.strong_ratio,
            average_pr=item.average_pr,
            composite_score=item.composite_score,
        )
        for index, item in enumerate(qualified_candidates[:top_n], start=1)
    )
    partial, notes = _coverage_notes(
        market,
        classified=classified_count,
        eligible=eligible_count,
        total=len(market.rows),
        unmapped_count=len(taxonomy.unmapped_symbols),
        used_sample_prs=used_sample_prs,
    )
    return MarketSectorSummary(
        market=market.market,
        as_of=market.as_of,
        taxonomy_version=taxonomy.version,
        taxonomy_source=taxonomy.source,
        min_members=min_members,
        top_n=top_n,
        total_securities=len(market.rows),
        classified_securities=classified_count,
        eligible_securities=eligible_count,
        evaluated_groups=len(buckets),
        qualified_groups=len(qualified_candidates),
        is_partial_coverage=partial,
        coverage_notes=notes,
        top_sectors=ranked_top,
    )


def format_sector_summary_lines(summaries: Sequence[MarketSectorSummary]) -> tuple[str, ...]:
    """Render concise Traditional Chinese sector strength summary lines for reports."""
    if not summaries:
        return ()
    lines = ["", "【各族群強勢比較（綜合分數＝50%強勢股比例＋50%平均PR）】"]
    market_labels = {"TW": "台股", "US": "美股"}
    ordered = sorted(summaries, key=lambda item: (0 if item.market == "TW" else 1, item.market))
    for summary in ordered:
        label = market_labels[summary.market]
        scope_tag = "僅含已覆蓋樣本，非全市場最終結論" if summary.is_partial_coverage else "全市場有效覆蓋"
        lines.append(
            f"{label}前 {summary.top_n} 強族群（基準日 {summary.as_of.isoformat()} · "
            f"有效 {summary.eligible_securities}/{summary.total_securities} 檔 · {scope_tag}）"
        )
        for note in summary.coverage_notes:
            lines.append(f"  提醒：{note}")
        if not summary.top_sectors:
            lines.append(f"  尚無有效成分股達 {summary.min_members} 檔且具完整PR之合格族群。")
            continue
        for row in summary.top_sectors:
            pct = _rounded_decimal_text(row.strong_ratio * 100, 1)
            avg_pr = _rounded_decimal_text(row.average_pr, 1)
            score = _rounded_decimal_text(row.composite_score, 1)
            lines.append(
                f"  {row.rank}. {row.sector_name} · 綜合 {score} · "
                f"強勢股 {row.strong_members}/{row.eligible_members}（{pct}%）· "
                f"平均PR {avg_pr} · 總成分 {row.total_members} 檔"
            )
    return tuple(lines)


def _fraction_pair(value: Fraction) -> list[int]:
    return [value.numerator, value.denominator]


def _parse_fraction_pair(raw: object) -> Fraction:
    if (
        not isinstance(raw, (list, tuple))
        or len(raw) != 2
        or any(type(item) is not int for item in raw)
        or raw[1] <= 0
    ):
        raise ValueError("Invalid fraction representation")
    return Fraction(raw[0], raw[1])


def sector_summary_to_dict(summary: MarketSectorSummary) -> dict[str, Any]:
    """Serialize MarketSectorSummary cleanly with exact rational fractions."""
    return {
        "market": summary.market,
        "as_of": summary.as_of.isoformat(),
        "taxonomy_version": summary.taxonomy_version,
        "taxonomy_source": summary.taxonomy_source,
        "min_members": summary.min_members,
        "top_n": summary.top_n,
        "total_securities": summary.total_securities,
        "classified_securities": summary.classified_securities,
        "eligible_securities": summary.eligible_securities,
        "evaluated_groups": summary.evaluated_groups,
        "qualified_groups": summary.qualified_groups,
        "is_partial_coverage": summary.is_partial_coverage,
        "coverage_notes": list(summary.coverage_notes),
        "top_sectors": [
            {
                "rank": row.rank,
                "sector_id": row.sector_id,
                "sector_name": row.sector_name,
                "total_members": row.total_members,
                "eligible_members": row.eligible_members,
                "strong_members": row.strong_members,
                "strong_ratio": _fraction_pair(row.strong_ratio),
                "average_pr": _fraction_pair(row.average_pr),
                "composite_score": _fraction_pair(row.composite_score),
            }
            for row in summary.top_sectors
        ],
    }


def sector_summary_from_dict(payload: Mapping[str, Any]) -> MarketSectorSummary:
    """Validate and deserialize a serialized MarketSectorSummary."""
    if not isinstance(payload, Mapping):
        raise ValueError("Sector summary must be a mapping")
    market = payload["market"]
    if market not in VALID_MARKETS:
        raise ValueError("Invalid market in sector summary")
    as_of = date.fromisoformat(payload["as_of"])
    min_members = payload["min_members"]
    top_n = payload["top_n"]
    total_securities = payload["total_securities"]
    classified_securities = payload["classified_securities"]
    eligible_securities = payload["eligible_securities"]
    evaluated_groups = payload["evaluated_groups"]
    qualified_groups = payload["qualified_groups"]
    for count in (min_members, top_n, total_securities, classified_securities, eligible_securities, evaluated_groups, qualified_groups):
        if type(count) is not int or count < 0:
            raise ValueError("Invalid count in sector summary")
    if min_members < 1 or top_n < 1 or type(payload["is_partial_coverage"]) is not bool:
        raise ValueError("Invalid configuration or coverage flag in sector summary")
    notes_raw = payload["coverage_notes"]
    if not isinstance(notes_raw, list):
        raise ValueError("Invalid coverage notes")
    notes = tuple(_valid_label(item, limit=300) for item in notes_raw)
    top_raw = payload["top_sectors"]
    if not isinstance(top_raw, list):
        raise ValueError("Invalid top_sectors list")
    rows = tuple(
        SectorStrengthRow(
            rank=int(row["rank"]),
            sector_id=_valid_label(row["sector_id"], limit=64),
            sector_name=_valid_label(row["sector_name"], limit=120),
            total_members=int(row["total_members"]),
            eligible_members=int(row["eligible_members"]),
            strong_members=int(row["strong_members"]),
            strong_ratio=_parse_fraction_pair(row["strong_ratio"]),
            average_pr=_parse_fraction_pair(row["average_pr"]),
            composite_score=_parse_fraction_pair(row["composite_score"]),
        )
        for row in top_raw
    )
    return MarketSectorSummary(
        market=market,
        as_of=as_of,
        taxonomy_version=_valid_label(payload["taxonomy_version"], limit=64),
        taxonomy_source=_valid_label(payload["taxonomy_source"], limit=128),
        min_members=min_members,
        top_n=top_n,
        total_securities=total_securities,
        classified_securities=classified_securities,
        eligible_securities=eligible_securities,
        evaluated_groups=evaluated_groups,
        qualified_groups=qualified_groups,
        is_partial_coverage=payload["is_partial_coverage"],
        coverage_notes=notes,
        top_sectors=rows,
    )
