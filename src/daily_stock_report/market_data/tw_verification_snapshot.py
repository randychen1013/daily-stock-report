"""Materialize all declared Taiwan verification candidates with official capital-event adjustments.

The pure builder consumes verified raw-cache records and official TWSE/TPEx corporate-action
datasets without making network calls or modifying cache state. Every candidate remains in
the output universe; cash dividends are NOT reinvested, board transfers stitch verified
pre-transfer TPEx/TWSE bars under an explicit unresolved-listing boundary (`history_start`),
and exchange-confirmed halt phantom bars are omitted before adjustment.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Context, Decimal, ROUND_HALF_EVEN
from fractions import Fraction
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import stat
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from ..snapshot import BASIS, RULE, UNRESOLVED_SCHEMA, parse_snapshot
from .acquisition_io import MAX_BYTES, load_private, read_cached_response, strict_json
from .capital_adjustment import Action, CapitalAction, CashReductionAction, RightsIssueAction, apply_adjustments
from .tw_history_supplement import build_supplement_plan
from .tw_verification_fetch import requests_for, validate_payload
from .us_verification_adapter import CachedSource

TAIPEI = ZoneInfo("Asia/Taipei")
BENCHMARK_SYMBOL = "IX0001"
_ROC_RE_SLASH = re.compile(r"^(\d{2,3})[/.](\d{2})[/.](\d{2})$")
_ROC_RE_COMPACT = re.compile(r"^(\d{2,3})(\d{2})(\d{2})$")
_ROC_RE_CJK = re.compile(r"^(\d{2,3})年(\d{2})月(\d{2})日$")
_ISO_YYYYMMDD_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")


@dataclass(frozen=True)
class ParsedTwEvents:
    """Official TWSE/TPEx capital actions, halt windows, and exchange zero-trade month proofs."""

    actions: Mapping[str, tuple[CapitalAction, ...]]
    halt_windows: Mapping[str, tuple[tuple[date, date], ...]]
    stock_day_evidence: Mapping[str, Mapping]


def tw_session_close(session: date) -> datetime:
    """Return Taiwan regular session close (13:30 Asia/Taipei) as an aware datetime."""
    if not isinstance(session, date) or isinstance(session, datetime):
        raise ValueError("Invalid Taiwan session date")
    return datetime.combine(session, time(13, 30), TAIPEI)


def _stamp(value) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Invalid Taiwan retrieval timestamp")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("Taiwan retrieval timestamp must include a UTC offset")
    return parsed


def _provenance(value, expected_url: str) -> dict[str, str]:
    if (
        not isinstance(value, Mapping)
        or value.get("request_url") != expected_url
        or not isinstance(value.get("sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", value["sha256"])
    ):
        raise ValueError("Invalid Taiwan source provenance")
    _stamp(value.get("retrieved_at"))
    return {key: value[key] for key in ("request_url", "sha256", "retrieved_at")}


def _absence_proof(proof, expected_url: str) -> dict:
    if (
        not isinstance(proof, Mapping)
        or proof.get("request_url") != expected_url
        or type(proof.get("http_status")) is not int
        or proof["http_status"] != 404
        or proof.get("price_verified") is not False
    ):
        raise ValueError("Invalid Taiwan absence evidence")
    _stamp(proof.get("observed_at"))
    return dict(proof)


def _roc_to_date(raw: str | None) -> date | None:
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    for pattern in (_ROC_RE_SLASH, _ROC_RE_COMPACT, _ROC_RE_CJK):
        match = pattern.match(text)
        if match:
            return date(int(match.group(1)) + 1911, int(match.group(2)), int(match.group(3)))
    return None


def _compact_iso_date(raw: str | None) -> date | None:
    if not raw or not isinstance(raw, str):
        return None
    match = _ISO_YYYYMMDD_RE.match(raw.strip())
    if not match:
        return None
    return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _parse_num(text: str | int | float | None) -> Fraction:
    if text is None:
        return Fraction(0)
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        if not math.isfinite(text):
            raise ValueError("Invalid non-finite numeric field")
        return Fraction(str(text))
    cleaned = re.sub(r"[^0-9.-]", "", str(text).replace(",", ""))
    return Fraction(cleaned) if cleaned else Fraction(0)


def _next_session(calendar: list[date], target: date) -> date:
    for session in calendar:
        if session >= target:
            return session
    return target


def _factor_of_2_and_5(n: int) -> bool:
    for prime in (2, 5):
        while n % prime == 0:
            n //= prime
    return n == 1


def _format_fraction_price(value: Fraction) -> str:
    """Serialize a positive Fraction as a snapshot-compatible decimal string (<=40 sig digits)."""
    if value <= 0:
        raise ValueError("Adjusted close price must remain positive")
    if value.denominator == 1:
        text = str(value.numerator)
        if len(text) <= 40:
            return text
    if _factor_of_2_and_5(value.denominator):
        dec = Decimal(value.numerator) / Decimal(value.denominator)
        if dec.is_finite() and dec > 0 and len(dec.normalize().as_tuple().digits) <= 40:
            normalized = dec.normalize()
            rendered = format(normalized, "f")
            return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered
    # Repeating rationals from capital reductions / paid rights use 24-digit decimal precision.
    ctx = Context(prec=24, rounding=ROUND_HALF_EVEN)
    rounded = ctx.divide(Decimal(value.numerator), Decimal(value.denominator)).normalize(ctx)
    rendered = format(rounded, "f")
    return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered


def _add_rights_or_bonus(
    actions: dict[str, list[CapitalAction]],
    symbol: str,
    ex_date: date,
    prior_close: Fraction,
    bonus_ratio: Fraction,
    rights_ratio: Fraction,
    sub_price: Fraction,
) -> None:
    if rights_ratio > 0 and sub_price > 0:
        actions.setdefault(symbol, []).append(
            RightsIssueAction(
                symbol=symbol,
                effective_date=ex_date,
                rights_shares_per_old_share=rights_ratio,
                subscription_price=sub_price,
                prior_close=prior_close,
                bonus_shares_per_old_share=bonus_ratio,
            )
        )
    elif bonus_ratio > 0:
        actions.setdefault(symbol, []).append(
            Action(
                symbol=symbol,
                effective_date=ex_date,
                kind="stock_dividend",
                old_shares=Fraction(1),
                new_shares=Fraction(1) + bonus_ratio,
            )
        )
    else:
        actions.setdefault(symbol, []).append(Action(symbol=symbol, effective_date=ex_date, kind="ordinary_cash_dividend"))


def _add_cash_reduction(
    actions: dict[str, list[CapitalAction]],
    symbol: str,
    effective_date: date,
    new_per_1k: Fraction,
    cash_returned: Fraction,
    prior_close: Fraction,
) -> None:
    actions.setdefault(symbol, []).append(
        CashReductionAction(
            symbol=symbol,
            effective_date=effective_date,
            old_shares=Fraction(1000),
            new_shares=new_per_1k,
            cash_return_per_old_share=cash_returned,
            prior_close=prior_close if cash_returned > 0 else None,
        )
    )


def _parse_twse_rights_and_dividends(
    raw_events: Mapping,
    calendar: list[date],
    as_of: date,
    actions: dict[str, list[CapitalAction]],
) -> None:
    twt49u_rows = (raw_events.get("twse_twt49u") or {}).get("data") or []
    t49_details = raw_events.get("twse_twt49u_details") or {}
    for row in twt49u_rows:
        ex_raw = _roc_to_date(row[0])
        if ex_raw is None or ex_raw > as_of:
            continue
        ex_date = _next_session(calendar, ex_raw)
        symbol = row[1].strip()
        prior = _parse_num(row[3])
        if "權" not in row[6]:
            actions.setdefault(symbol, []).append(Action(symbol, ex_date, "ordinary_cash_dividend"))
            continue
        detail_key = ",".join(part.strip() for part in str(row[11]).split(","))
        detail_obj = t49_details.get(detail_key)
        if not detail_obj or not detail_obj.get("data"):
            raise ValueError(f"Missing TWSE TWT49UDetail record for {symbol} ({detail_key})")
        det = detail_obj["data"][0]
        if len(det) == 7:
            bonus_ratio = _parse_num(det[4]) / 1000
            rights_ratio = _parse_num(det[5]) / 1000
            sub_price = _parse_num(det[6])
        else:
            bonus_ratio = _parse_num(det[4]) / 1000
            cci_shares = _parse_num(det[6])
            sub_price = _parse_num(det[7])
            shareholder_cci_shares = _parse_num(det[10])
            shareholder_cci_per_1k = _parse_num(det[11])
            if cci_shares > 0 and sub_price > 0:
                if shareholder_cci_shares <= 0 or shareholder_cci_per_1k <= 0:
                    raise ValueError(f"Missing shareholder subscription ratio for {symbol} on {ex_date}")
                rights_ratio = (shareholder_cci_per_1k / 1000) * (cci_shares / shareholder_cci_shares)
            else:
                rights_ratio = Fraction(0)
        _add_rights_or_bonus(actions, symbol, ex_date, prior, bonus_ratio, rights_ratio, sub_price)


def _parse_tpex_rights_and_dividends(
    raw_events: Mapping,
    calendar: list[date],
    as_of: date,
    actions: dict[str, list[CapitalAction]],
) -> None:
    tables = (raw_events.get("tpex_exright_history") or {}).get("tables") or []
    rows = tables[0].get("data", []) if tables else []
    for row in rows:
        ex_raw = _roc_to_date(row[0])
        if ex_raw is None or ex_raw > as_of:
            continue
        ex_date = _next_session(calendar, ex_raw)
        symbol = row[1].strip()
        prior = _parse_num(row[3])
        if "權" not in row[8]:
            actions.setdefault(symbol, []).append(Action(symbol, ex_date, "ordinary_cash_dividend"))
            continue
        bonus_ratio = _parse_num(row[14]) / 1000
        cci_shares = _parse_num(row[15])
        sub_price = _parse_num(row[16])
        shareholder_cci_shares = _parse_num(row[19])
        shareholder_cci_per_1k = _parse_num(row[20])
        if cci_shares > 0 and sub_price > 0:
            if shareholder_cci_shares <= 0 or shareholder_cci_per_1k <= 0:
                raise ValueError(f"Missing TPEx shareholder subscription ratio for {symbol} on {ex_date}")
            rights_ratio = (shareholder_cci_per_1k / 1000) * (cci_shares / shareholder_cci_shares)
        else:
            rights_ratio = Fraction(0)
        _add_rights_or_bonus(actions, symbol, ex_date, prior, bonus_ratio, rights_ratio, sub_price)


def _parse_reductions_and_par_swaps(
    raw_events: Mapping,
    calendar: list[date],
    as_of: date,
    actions: dict[str, list[CapitalAction]],
    halt_windows: dict[str, list[tuple[date, date]]],
) -> None:
    twtauu_rows = (raw_events.get("twse_twtauu") or {}).get("data") or []
    twtauu_det = raw_events.get("twse_twtauu_details") or {}
    for row in twtauu_rows:
        res_raw = _roc_to_date(row[0])
        if res_raw is None or res_raw > as_of:
            continue
        res_date = _next_session(calendar, res_raw)
        symbol = row[1].strip()
        prior = _parse_num(row[3])
        key = ",".join(part.strip() for part in str(row[-1]).split(","))
        det_obj = twtauu_det.get(key)
        if not det_obj or not det_obj.get("data"):
            raise ValueError(f"Missing TWSE TWTAVUDetail record for {symbol} ({key})")
        det = det_obj["data"][0]
        halt_start = _roc_to_date(det[2])
        if halt_start is not None:
            halt_windows.setdefault(symbol, []).append((halt_start, res_date))
        new_per_1k = _parse_num(det[3])
        cash_returned = _parse_num(det[4])
        _add_cash_reduction(actions, symbol, res_date, new_per_1k, cash_returned, prior)

    revivt_tables = (raw_events.get("tpex_revivt") or {}).get("tables") or []
    revivt_rows = revivt_tables[0].get("data", []) if revivt_tables else []
    for row in revivt_rows:
        res_raw = _roc_to_date(row[0])
        if res_raw is None or res_raw > as_of:
            continue
        res_date = _next_session(calendar, res_raw)
        symbol = row[1].strip()
        prior = _parse_num(row[3])
        kv = dict(re.findall(r"<th>([^<]+)</th><td>([^<]+)</td>", html.unescape(str(row[-1]))))
        halt_start = _roc_to_date(kv.get("停止買賣日期:", ""))
        if halt_start is not None:
            halt_windows.setdefault(symbol, []).append((halt_start, res_date))
        cci_rate_s = kv.get("現金增資配股率:", "NA").strip()
        if cci_rate_s and cci_rate_s != "NA" and _parse_num(cci_rate_s) > 0:
            raise ValueError(f"Unsupported simultaneous CCI during TPEx reduction for {symbol} on {res_date}")
        new_per_1k = _parse_num(kv["每壹仟股換發新股票:"])
        cash_returned = _parse_num(kv["每股退還股款:"])
        _add_cash_reduction(actions, symbol, res_date, new_per_1k, cash_returned, prior)

    twtb8u_rows = (raw_events.get("twse_twtb8u") or {}).get("data") or []
    for row in twtb8u_rows:
        res_raw = _roc_to_date(row[0])
        if res_raw is None or res_raw > as_of:
            continue
        res_date = _next_session(calendar, res_raw)
        symbol = row[1].strip()
        prior = _parse_num(row[3])
        ref = _parse_num(row[4])
        if ref <= 0:
            raise ValueError(f"Invalid TWSE par swap reference price for {symbol}")
        parts = [part.strip() for part in str(row[-1]).split(",")]
        if len(parts) >= 2:
            halt_start = _compact_iso_date(parts[1])
            if halt_start is not None:
                halt_windows.setdefault(symbol, []).append((halt_start, res_date))
        actions.setdefault(symbol, []).append(
            Action(symbol=symbol, effective_date=res_date, kind="par_value_change", old_shares=Fraction(1), new_shares=prior / ref)
        )

    pv_tables = (raw_events.get("tpex_pvChgRslt") or {}).get("tables") or []
    pv_rows = pv_tables[0].get("data", []) if pv_tables else []
    for row in pv_rows:
        res_raw = _roc_to_date(row[0])
        if res_raw is None or res_raw > as_of:
            continue
        res_date = _next_session(calendar, res_raw)
        symbol = row[1].strip()
        kv = dict(re.findall(r"<th>([^<]+)</th><td>([^<]+)</td>", html.unescape(str(row[-1]))))
        halt_start = _roc_to_date(kv.get("停止買賣日期:", ""))
        if halt_start is not None:
            halt_windows.setdefault(symbol, []).append((halt_start, res_date))
        swap_ratio = _parse_num(kv["變更股票面額換股率:"])
        actions.setdefault(symbol, []).append(
            Action(symbol=symbol, effective_date=res_date, kind="par_value_change", old_shares=Fraction(1), new_shares=swap_ratio)
        )


def _parse_tpex_spendi_halts(
    raw_events: Mapping,
    as_of: date,
    halt_windows: dict[str, list[tuple[date, date]]],
) -> None:
    spendi_rows = raw_events.get("tpex_spendi_history") or []
    if not isinstance(spendi_rows, list):
        raise ValueError("Invalid TPEx spendi history payload")
    by_symbol: dict[str, list[Mapping]] = {}
    for row in spendi_rows:
        if not isinstance(row, Mapping):
            raise ValueError("Invalid TPEx spendi row")
        symbol = str(row.get("SecuritiesCompanyCode") or "").strip()
        if symbol:
            by_symbol.setdefault(symbol, []).append(row)
    for symbol, rows in by_symbol.items():
        open_susp: date | None = None
        for row in rows:
            susp = _roc_to_date(row.get("DateOfSuspendedTrading"))
            res = _roc_to_date(row.get("DateOfResumedTrading"))
            if susp and res:
                if susp <= as_of and susp < res:
                    halt_windows.setdefault(symbol, []).append((susp, res))
                open_susp = None
            elif susp:
                if susp <= as_of:
                    open_susp = susp
            elif res:
                if open_susp is not None and open_susp <= as_of and open_susp < res:
                    halt_windows.setdefault(symbol, []).append((open_susp, res))
                open_susp = None
        if open_susp is not None and open_susp <= as_of:
            halt_windows.setdefault(symbol, []).append((open_susp, as_of + timedelta(days=1)))


def parse_tw_official_events(raw_events: Mapping, *, calendar: list[date], as_of: date) -> ParsedTwEvents:
    """Parse official TWSE/TPEx event payloads into validated actions and halt windows."""
    if not isinstance(raw_events, Mapping):
        raise ValueError("Invalid Taiwan official events mapping")
    actions: dict[str, list[CapitalAction]] = {}
    halt_windows: dict[str, list[tuple[date, date]]] = {}
    _parse_twse_rights_and_dividends(raw_events, calendar, as_of, actions)
    _parse_tpex_rights_and_dividends(raw_events, calendar, as_of, actions)
    _parse_reductions_and_par_swaps(raw_events, calendar, as_of, actions, halt_windows)
    _parse_tpex_spendi_halts(raw_events, as_of, halt_windows)
    stock_day = raw_events.get("twse_stock_day_halt_evidence") or {}
    if not isinstance(stock_day, Mapping):
        raise ValueError("Invalid TWSE STOCK_DAY halt evidence")
    return ParsedTwEvents(
        actions={sym: tuple(items) for sym, items in actions.items()},
        halt_windows={sym: tuple(items) for sym, items in halt_windows.items()},
        stock_day_evidence=stock_day,
    )


def _is_official_halt_date(symbol: str, day: date, parsed: ParsedTwEvents) -> bool:
    for halt_start, resume_date in parsed.halt_windows.get(symbol, ()):
        if halt_start <= day < resume_date:
            return True
    month_key = f"{symbol}_{day.year}{day.month:02d}01"
    entry = parsed.stock_day_evidence.get(month_key)
    if isinstance(entry, Mapping):
        stat_text = entry.get("stat")
        if stat_text == "很抱歉，沒有符合條件的資料!":
            return True
        if stat_text == "OK":
            roc_day = f"{day.year - 1911}/{day.month:02d}/{day.day:02d}"
            traded = set(entry.get("traded_roc_dates") or ())
            if roc_day not in traded:
                return True
    return False


def _validate_taiex_sources(taiex_sources, sessions: list[str]) -> tuple[dict[str, dict], list[datetime], list[dict]]:
    if isinstance(taiex_sources, Mapping):
        items = list(taiex_sources.items())
    else:
        items = list(taiex_sources)
    calendar = set(sessions)
    taiex_bars: dict[str, dict] = {}
    timestamps: list[datetime] = []
    evidence: list[dict] = []
    for item in items:
        if len(item) != 3:
            raise ValueError("Invalid TAIEX source entry")
        name, payload, meta = item
        if isinstance(meta, str):
            ts = _stamp(meta)
            avail_iso = meta
            evidence.append({"name": name, "retrieved_at": meta})
        elif isinstance(meta, Mapping):
            avail_iso = meta["retrieved_at"]
            ts = _stamp(avail_iso)
            evidence.append({"name": name, **dict(meta)})
        else:
            raise ValueError("Invalid TAIEX provenance timestamp")
        timestamps.append(ts)
        if not isinstance(payload, Mapping) or payload.get("symbol") != BENCHMARK_SYMBOL:
            raise ValueError("TAIEX payload must declare benchmark symbol IX0001")
        rows = payload.get("data")
        if not isinstance(rows, list):
            raise ValueError("TAIEX data rows must be a list")
        for row in rows:
            day = row["date"]
            close = row["close"]
            if day not in calendar:
                raise ValueError(f"TAIEX bar outside declared calendar: {day}")
            if type(close) not in (int, float) or not math.isfinite(close) or close <= 0:
                raise ValueError(f"TAIEX close must be finite and positive on {day}")
            if ts < tw_session_close(date.fromisoformat(day)):
                raise ValueError(f"TAIEX bar retrieved before Taiwan session close on {day}")
            if day in taiex_bars:
                raise ValueError(f"Duplicate TAIEX date {day}")
            taiex_bars[day] = {"date": day, "close": str(Decimal(str(close))), "available_at": avail_iso}
    if set(taiex_bars) != calendar:
        raise ValueError("TAIEX series does not cover all declared Taiwan sessions")
    return taiex_bars, timestamps, evidence


def _ingest_price_chunks(
    requests: list[dict],
    records: Mapping[str, CachedSource],
    absent_proofs: Mapping[str, Mapping],
    calendar: set[str],
    raw_positive: dict[str, dict[str, tuple[Fraction, str]]],
    raw_zeros: dict[str, set[str]],
    timestamps: list[datetime],
    *,
    allow_pre_existing_equal: bool = False,
) -> dict[str, list[str]]:
    req_by_file = {r["file"]: r for r in requests}
    if set(records) - set(req_by_file) or set(absent_proofs) - set(req_by_file):
        raise ValueError("Unexpected Taiwan price chunk outside collection plan")
    overlap = set(records) & set(absent_proofs)
    if overlap:
        raise ValueError("Conflicting positive and absence Taiwan price chunks")
    if set(records) | set(absent_proofs) != set(req_by_file):
        missing = sorted(set(req_by_file) - set(records) - set(absent_proofs))
        raise ValueError(f"Incomplete Taiwan price chunks: {missing[:5]}")

    absences_by_sym: dict[str, list[str]] = {}
    for fname, req in req_by_file.items():
        symbol = req["symbol"]
        if fname in absent_proofs:
            proof = _absence_proof(absent_proofs[fname], req["url"])
            timestamps.append(_stamp(proof["observed_at"]))
            absences_by_sym.setdefault(symbol, []).append(fname)
            continue
        cached = records[fname]
        if not isinstance(cached, CachedSource):
            raise ValueError("Invalid cached Taiwan price chunk")
        provenance = _provenance(cached.provenance, req["url"])
        validate_payload(cached.payload, req, "prices")
        ts = _stamp(provenance["retrieved_at"])
        timestamps.append(ts)
        for row in cached.payload["data"]:
            day_str = row["date"]
            if day_str not in calendar:
                raise ValueError(f"Taiwan bar date outside calendar: {symbol} {day_str}")
            if ts < tw_session_close(date.fromisoformat(day_str)):
                raise ValueError(f"Taiwan price retrieved before market close: {symbol} {day_str}")
            close_val = row["close"]
            if close_val == 0:
                raw_zeros.setdefault(symbol, set()).add(day_str)
                continue
            close_frac = Fraction(str(close_val))
            existing = raw_positive.setdefault(symbol, {}).get(day_str)
            if existing is not None:
                if existing[0] != close_frac or not allow_pre_existing_equal:
                    raise ValueError(f"Conflicting Taiwan close on {symbol} {day_str}")
                continue
            raw_positive[symbol][day_str] = (close_frac, provenance["retrieved_at"])
    return absences_by_sym


def _ingest_daily_batches(
    daily_batches: Mapping[str, Mapping],
    post_base_sessions: list[str],
    raw_positive: dict[str, dict[str, tuple[Fraction, str]]],
    raw_zeros: dict[str, set[str]],
    timestamps: list[datetime],
    absences_by_sym: dict[str, list[str]],
) -> None:
    if not post_base_sessions:
        return
    if set(daily_batches) != set(post_base_sessions):
        missing = sorted(set(post_base_sessions) - set(daily_batches))
        extra = sorted(set(daily_batches) - set(post_base_sessions))
        raise ValueError(f"TW daily batches mismatch post-base sessions (missing={missing[:3]}, extra={extra[:3]})")
    for day_str in post_base_sessions:
        batch = daily_batches[day_str]
        if (
            not isinstance(batch, Mapping)
            or batch.get("schema") != "tw-daily-batch-v1"
            or batch.get("date") != day_str
            or not isinstance(batch.get("bars"), Mapping)
        ):
            raise ValueError(f"Invalid TW daily batch for {day_str}")
        avail_iso = batch.get("retrieved_at")
        if not isinstance(avail_iso, str):
            raise ValueError(f"Missing TW daily batch retrieved_at for {day_str}")
        ts = _stamp(avail_iso)
        if ts < tw_session_close(date.fromisoformat(day_str)):
            raise ValueError(f"TW daily batch retrieved before market close on {day_str}")
        timestamps.append(ts)
        for symbol, entry in batch["bars"].items():
            if not isinstance(symbol, str) or not symbol or not isinstance(entry, Mapping):
                raise ValueError(f"Invalid TW daily batch entry on {day_str}")
            status = entry.get("status")
            if status == "ok":
                close_frac = Fraction(str(entry["close"]))
                if close_frac <= 0:
                    raise ValueError(f"Non-positive ok close in TW daily batch: {symbol} {day_str}")
                raw_positive.setdefault(symbol, {})[day_str] = (close_frac, avail_iso)
            elif status == "zero":
                raw_zeros.setdefault(symbol, set()).add(day_str)
            elif status == "fugle_404":
                absences_by_sym.setdefault(symbol, []).append(f"day-{day_str}")
            elif status == "absent":
                continue
            else:
                raise ValueError(f"Unsupported TW daily batch bar status {status!r} for {symbol} on {day_str}")


def build_tw_verification_payload(
    plan: Mapping,
    price_records: Mapping[str, CachedSource],
    *,
    taiex_sources: Iterable | Mapping,
    absent_price_proofs: Mapping[str, Mapping] = (),
    supplement_plan: Mapping | None = None,
    supplement_records: Mapping[str, CachedSource] = (),
    absent_supplement_proofs: Mapping[str, Mapping] = (),
    stock_info_rows: Iterable[Mapping] = (),
    raw_official_events: Mapping | None = None,
    base_plan: Mapping | None = None,
    daily_batches: Mapping[str, Mapping] | None = None,
):
    """Build schema-4 Taiwan snapshot payload, parsed snapshot, metadata, and quality audit."""
    absent_price_map = dict(absent_price_proofs or {})
    supplement_map = dict(supplement_records or {})
    absent_supp_map = dict(absent_supplement_proofs or {})

    _ = requests_for(plan, "prices")
    if plan.get("benchmark") != BENCHMARK_SYMBOL:
        raise ValueError("Taiwan candidate plan must declare IX0001 benchmark")
    sessions = list(plan["calendar"])
    effective_base = base_plan if base_plan is not None else plan
    v1_requests = requests_for(effective_base, "prices")
    if effective_base is not plan:
        base_sessions = list(effective_base["calendar"])
        if (
            effective_base.get("benchmark") != plan.get("benchmark")
            or len(base_sessions) > len(sessions)
            or sessions[: len(base_sessions)] != base_sessions
            or {row["symbol"] for row in effective_base["universe"]} != {row["symbol"] for row in plan["universe"]}
        ):
            raise ValueError("Taiwan base plan does not match target plan lineage")
    calendar_dates = [date.fromisoformat(s) for s in sessions]
    calendar_set = set(sessions)
    as_of_date = calendar_dates[-1]

    boards_by_sym: dict[str, set[str]] = {}
    for info_row in stock_info_rows:
        sym = info_row.get("stock_id")
        board = info_row.get("type")
        if sym and board:
            boards_by_sym.setdefault(sym, set()).add(board)
    transfer_symbols = {
        sym for sym, boards in boards_by_sym.items() if len(boards - {"emerging"}) >= 2
    }

    raw_positive: dict[str, dict[str, tuple[Fraction, str]]] = {}
    raw_zeros: dict[str, set[str]] = {}
    timestamps: list[datetime] = []

    taiex_bars, taiex_ts, taiex_evidence = _validate_taiex_sources(taiex_sources, sessions)
    timestamps.extend(taiex_ts)

    v1_absences = _ingest_price_chunks(
        v1_requests,
        price_records,
        absent_price_map,
        calendar_set,
        raw_positive,
        raw_zeros,
        timestamps,
    )
    post_base_sessions = [s for s in sessions if s > str(effective_base["as_of"])]
    _ingest_daily_batches(
        daily_batches or {},
        post_base_sessions,
        raw_positive,
        raw_zeros,
        timestamps,
        v1_absences,
    )

    v2_absences: dict[str, list[str]] = {}
    if supplement_plan is not None:
        expected_supp = build_supplement_plan(effective_base)
        if expected_supp is None or dict(supplement_plan) != expected_supp:
            raise ValueError("Taiwan supplement plan does not match primary plan")
        all_supp_reqs = requests_for(supplement_plan, "prices")
        # Require all planned transfer chunks; accept full v2 or transfer-filtered v2 caches.
        selected_supp_reqs = [
            r
            for r in all_supp_reqs
            if r["symbol"] in transfer_symbols
            or r["file"] in supplement_map
            or r["file"] in absent_supp_map
        ]
        v2_absences = _ingest_price_chunks(
            selected_supp_reqs,
            supplement_map,
            absent_supp_map,
            calendar_set,
            raw_positive,
            raw_zeros,
            timestamps,
            allow_pre_existing_equal=True,
        )

    parsed_events = parse_tw_official_events(raw_official_events or {}, calendar=calendar_dates, as_of=as_of_date)

    universe: list[dict] = []
    series: list[dict] = []
    quality_rows: dict[str, dict] = {}
    workbook_metadata: dict[str, dict] = {}

    candidates = {row["symbol"]: row for row in plan["universe"]}
    all_symbols = sorted(set(candidates) | {BENCHMARK_SYMBOL})

    for symbol in all_symbols:
        if symbol == BENCHMARK_SYMBOL:
            bars_sorted = [taiex_bars[s] for s in sessions]
            universe.append(
                {
                    "symbol": BENCHMARK_SYMBOL,
                    "kind": "index",
                    "listed_on": None,
                    "history_start": sessions[0],
                }
            )
            series.append({"symbol": BENCHMARK_SYMBOL, "price_basis": BASIS, "bars": bars_sorted})
            quality_rows[BENCHMARK_SYMBOL] = {
                "listed_on": None,
                "history_start": sessions[0],
                "raw_positive_sessions": len(bars_sorted),
                "trusted_price_sessions": len(bars_sorted),
                "pre_listing_bars_omitted": 0,
                "untrusted_bars_omitted": 0,
                "halt_phantom_bars_excluded": [],
                "official_halt_missing_sessions": [],
                "missing_bar_sessions": [],
                "nonpositive_bar_sessions": [],
                "reason_codes": [],
            }
            continue

        candidate = candidates[symbol]
        raw_listed = candidate["listed_on"]
        is_transfer = symbol in transfer_symbols and raw_listed >= sessions[0]
        reasons: list[str] = []
        notes: list[str] = []

        sym_positive = raw_positive.get(symbol, {})
        sym_zeros = sorted(raw_zeros.get(symbol, ()))

        pre_omitted = 0
        halt_excluded: list[str] = []
        listed: str | None = raw_listed

        if is_transfer:
            listed = None
            reasons.extend(["board_transfer_prior_listing_unverified", "listing_date_unverified"])
            notes.append(f"已轉板（{candidate['venue']} admission {raw_listed}）；採用轉板前連續報價")
        elif raw_listed >= sessions[0] and raw_listed not in calendar_set:
            listed = None
            reasons.extend(["listing_date_not_market_session", "listing_date_unverified"])
            notes.append("來源上市日不是本期交易日，待核對")

        # Keep trusted bars according to verified listing status and omit phantom halt bars.
        avail_map: dict[date, str] = {}
        raw_close_map: dict[date, Fraction] = {}
        if listed is None and not is_transfer:
            # Matches US unresolved non-session listing parity: omit untrusted observations.
            untrusted_omitted = len(sym_positive)
        else:
            effective_floor = sessions[0] if is_transfer else max(sessions[0], raw_listed)
            for day_str, (close_frac, avail_iso) in sorted(sym_positive.items()):
                if day_str < effective_floor:
                    pre_omitted += 1
                    continue
                day_obj = date.fromisoformat(day_str)
                if _is_official_halt_date(symbol, day_obj, parsed_events):
                    halt_excluded.append(day_str)
                    continue
                raw_close_map[day_obj] = close_frac
                avail_map[day_obj] = avail_iso
            untrusted_omitted = len(halt_excluded)

        adjusted_map = apply_adjustments(
            raw_close_map,
            parsed_events.actions.get(symbol, ()),
            as_of_date,
        )
        trusted_bars = [
            {
                "date": day_obj.isoformat(),
                "close": _format_fraction_price(adj_close),
                "available_at": avail_map[day_obj],
            }
            for day_obj, adj_close in sorted(adjusted_map.items())
        ]

        history_start = (
            trusted_bars[0]["date"]
            if trusted_bars and (listed is None or listed < sessions[0])
            else None
        )
        expected_floor = sessions[0] if (is_transfer or raw_listed < sessions[0]) else raw_listed
        expected_sessions = (
            {s for s in sessions if s >= expected_floor}
            if (is_transfer or raw_listed < sessions[0] or raw_listed in calendar_set)
            else set()
        )
        positive_dates = {b["date"] for b in trusted_bars}
        missing_sessions = sorted(expected_sessions - positive_dates - set(sym_zeros))
        official_halt_missing = [
            d for d in missing_sessions if _is_official_halt_date(symbol, date.fromisoformat(d), parsed_events)
        ]
        official_halt_missing_set = set(official_halt_missing)
        unexplained_missing = [d for d in missing_sessions if d not in official_halt_missing_set]

        if not sym_positive:
            reasons.append("no_positive_prices")
        if unexplained_missing:
            reasons.append("missing_market_session_prices")
        if official_halt_missing:
            reasons.append("official_trading_halt_missing_sessions")
        if sym_zeros:
            reasons.append("nonpositive_market_session_prices")
        if halt_excluded:
            reasons.append("official_halt_phantom_bars_excluded")
        if v1_absences.get(symbol) or v2_absences.get(symbol):
            reasons.append("provider_price_chunk_404")

        if listed is not None:
            notes.append("目前證券上市日：" + listed)
        if pre_omitted:
            notes.append(f"已略過上市/掛牌前報價 {pre_omitted} 筆")
        if halt_excluded:
            notes.append(f"排除官方暫停交易期間異常報價 {len(halt_excluded)} 筆")
        if not sym_positive:
            notes.append("未取得有效收盤價")
        if official_halt_missing:
            preview = "、".join(official_halt_missing[:3])
            suffix = " 等" if len(official_halt_missing) > 3 else ""
            notes.append(f"官方暫停交易缺日 {len(official_halt_missing)} 筆（{preview}{suffix}）")
        if unexplained_missing:
            notes.append(f"{len(unexplained_missing)} 個市場日期缺少報價")
        if sym_zeros:
            notes.append(f"{len(sym_zeros)} 個日期報價為零，未視為有效價格")

        universe.append(
            {
                "symbol": symbol,
                "kind": "common_stock",
                "listed_on": listed,
                "history_start": history_start,
            }
        )
        series.append({"symbol": symbol, "price_basis": BASIS, "bars": trusted_bars})
        quality_rows[symbol] = {
            "listed_on": listed,
            "history_start": history_start,
            "raw_positive_sessions": len(sym_positive),
            "trusted_price_sessions": len(trusted_bars),
            "pre_listing_bars_omitted": pre_omitted,
            "untrusted_bars_omitted": untrusted_omitted,
            "halt_phantom_bars_excluded": halt_excluded,
            "official_halt_missing_sessions": official_halt_missing,
            "missing_bar_sessions": missing_sessions,
            "nonpositive_bar_sessions": sym_zeros,
            "reason_codes": sorted(set(reasons)),
        }
        workbook_metadata[symbol] = {
            "name": candidate["name"],
            "venue": candidate["venue"],
            "notes": notes,
        }

    cutoff = max(timestamps).isoformat()
    lineage = {
        "plan_sha256": plan["plan_sha256"],
        "supplement_plan_sha256": supplement_plan.get("plan_sha256") if supplement_plan else None,
        "taiex_evidence": sorted(taiex_evidence, key=lambda x: x["name"]),
    }
    lineage_hash = hashlib.sha256(
        json.dumps(lineage, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()

    payload = {
        "schema_version": UNRESOLVED_SCHEMA,
        "snapshot_id": f"tw-verification-{plan['as_of']}-{lineage_hash[:16]}",
        "is_demo": False,
        "price_basis": BASIS,
        "rule_version": RULE,
        "cutoff": cutoff,
        "markets": [
            {
                "market": "TW",
                "as_of": plan["as_of"],
                "calendar_id": "tw-verification-2025-2026",
                "calendar_version": "1",
                "universe_id": "twse-tpex-tib-common-stock",
                "universe_version": plan["plan_sha256"],
                "sessions": [
                    {"date": s, "closed_at": tw_session_close(date.fromisoformat(s)).isoformat()}
                    for s in sessions
                ],
                "universe": universe,
                "series": series,
                "benchmark": BENCHMARK_SYMBOL,
                "filters": {
                    "rs_threshold": None,
                    "rs_operator": ">=",
                    "sma_enabled": False,
                    "rs_line_mode": None,
                },
            }
        ],
    }

    quality = {
        "full_market_verified": False,
        "candidate_count": len(candidates),
        "plan_sha256": plan["plan_sha256"],
        "rows": quality_rows,
        "listing_unresolved_symbols": sorted(
            s for s in candidates if quality_rows[s]["listed_on"] is None
        ),
        "identity_conflict_symbols": sorted(
            s
            for s in candidates
            if "listing_date_not_market_session" in quality_rows[s]["reason_codes"]
        ),
        "taiex_evidence": taiex_evidence,
    }
    return {
        "payload": payload,
        "snapshot": parse_snapshot(payload),
        "metadata": {"TW": workbook_metadata},
        "quality": quality,
    }


def _read_regular_json(path: Path) -> Mapping:
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Official event file is not a regular file")
            raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Official event file exceeds size limit")
        return strict_json(raw)
    except OSError:
        raise ValueError(f"Official event file unavailable: {path.name}") from None


def _load_taiex_from_source(source_dir: Path, manifest: Mapping) -> list[tuple[str, Mapping, dict]]:
    record_by_name = {
        rec["request"]: rec
        for rec in (manifest.get("records") or ())
        if isinstance(rec, Mapping) and "request" in rec
    }
    loaded = []
    names = ['taiex-first', 'taiex-second'] + sorted(
        name for name in record_by_name if re.fullmatch(r'taiex-part-[0-9]{4}', name))
    for name in names:
        path = source_dir / f"{name}.json"
        if not path.exists():
            continue
        raw = load_private(path)
        sha = hashlib.sha256(raw).hexdigest()
        rec = record_by_name.get(name, {})
        expected = rec.get("sha256")
        if expected and sha != expected:
            raise ValueError(f"TAIEX sha256 mismatch for {name}")
        manifest_retrieved = rec.get("retrieved_at")
        retrieved_at = None
        if isinstance(manifest_retrieved, str) and manifest_retrieved:
            try:
                parsed_ts = datetime.fromisoformat(manifest_retrieved)
                if parsed_ts.utcoffset() is not None:
                    retrieved_at = parsed_ts.astimezone(timezone.utc).isoformat()
            except ValueError:
                retrieved_at = None
        if retrieved_at is None:
            retrieved_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
        loaded.append((name, strict_json(raw), {"sha256": sha, "retrieved_at": retrieved_at}))
    return loaded


def _load_chunk_directory(
    directory: Path, requests: list[dict]
) -> tuple[dict[str, CachedSource], dict[str, dict]]:
    records: dict[str, CachedSource] = {}
    absences: dict[str, dict] = {}
    for req in requests:
        fname = req["file"]
        path = directory / fname
        abs_path = path.with_suffix(".absence.json")
        pos_exists = path.exists() or path.is_symlink()
        abs_exists = abs_path.exists() or abs_path.is_symlink()
        if pos_exists and abs_exists:
            raise ValueError(f"Conflicting Taiwan chunk files for {fname}")
        if pos_exists:
            payload, provenance = read_cached_response(
                path, req["url"], lambda p, r=req: validate_payload(p, r, "prices")
            )
            records[fname] = CachedSource(payload, provenance)
        elif abs_exists:
            absences[fname] = strict_json(load_private(abs_path))
    return records, absences


def _load_official_events_dir(events_dir: Path) -> dict[str, object]:
    names = (
        "twse_twt49u",
        "twse_twt49u_details",
        "twse_twtauu",
        "twse_twtauu_details",
        "twse_twtb8u",
        "tpex_exright_history",
        "tpex_revivt",
        "tpex_pvChgRslt",
        "tpex_spendi_history",
        "twse_stock_day_halt_evidence",
    )
    loaded: dict[str, object] = {}
    for name in names:
        path = events_dir / f"{name}.json"
        if path.exists() or path.is_symlink():
            loaded[name] = _read_regular_json(path)
    return loaded


def load_tw_verification_snapshot(
    source_dir: str | Path,
    prices_dir: str | Path,
    *,
    supplement_dir: str | Path | None = None,
    events_dir: str | Path | None = None,
    daily_dir: str | Path | None = None,
):
    """Read local cached Taiwan prices, TAIEX, optional daily batches, metadata, and official events."""
    src = Path(source_dir)
    pdir = Path(prices_dir)

    plan = strict_json(load_private(src / "plan.json"))
    base_plan_path = src / "base-plan.json"
    base_plan = strict_json(load_private(base_plan_path)) if base_plan_path.exists() or base_plan_path.is_symlink() else None
    effective_base = base_plan if base_plan is not None else plan
    manifest = strict_json(load_private(src / "manifest.json"))
    stock_info = strict_json(load_private(src / "stock-info.json"))["data"]
    taiex_sources = _load_taiex_from_source(src, manifest)

    v1_requests = requests_for(effective_base, "prices")
    price_records, absent_price_proofs = _load_chunk_directory(pdir, v1_requests)

    post_base_sessions = [s for s in plan["calendar"] if s > str(effective_base["as_of"])]
    resolved_daily = daily_dir
    if resolved_daily is None and post_base_sessions and (src.parent / "daily").is_dir():
        resolved_daily = src.parent / "daily"
    daily_batches: dict[str, dict] = {}
    if post_base_sessions:
        from .tw_daily_batch import load_tw_daily_batches

        daily_batches = load_tw_daily_batches(resolved_daily, post_base_sessions)

    supplement_plan = None
    supplement_records: dict[str, CachedSource] = {}
    absent_supp_proofs: dict[str, dict] = {}
    if supplement_dir is not None:
        sdir = Path(supplement_dir)
        supp_plan_path = src / "history-supplement-plan.json"
        if supp_plan_path.exists():
            supplement_plan = strict_json(load_private(supp_plan_path))
            supp_reqs = requests_for(supplement_plan, "prices")
            supplement_records, absent_supp_proofs = _load_chunk_directory(sdir, supp_reqs)

    raw_events = _load_official_events_dir(Path(events_dir)) if events_dir is not None else {}

    return build_tw_verification_payload(
        plan,
        price_records,
        taiex_sources=taiex_sources,
        absent_price_proofs=absent_price_proofs,
        supplement_plan=supplement_plan,
        supplement_records=supplement_records,
        absent_supplement_proofs=absent_supp_proofs,
        stock_info_rows=stock_info,
        raw_official_events=raw_events,
        base_plan=base_plan,
        daily_batches=daily_batches,
    )
