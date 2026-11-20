"""Common-share capitalization estimates from explicit official share counts.

TWSE/TPEx profiles expose issued common shares separately from paid-in capital,
par value, private placements and preferred shares. Never divide capital by par.
Uses the latest known official issued common shares (``day <= as_of``) paired
with ``as_of`` raw close (falling back to ``day`` raw close if halted on
``as_of``), always preserving ``market_cap_shares_as_of``.

Field sources: https://data.gov.tw/dataset/28567 and /dataset/25036.
Price-times-issued-shares convention: TWSE TAIEX Methodology, section 4.
"""

from collections.abc import Iterable, Mapping
from datetime import date
from fractions import Fraction
import math
import re


def _profile_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text)
        if re.fullmatch(r"\d{8}", text):
            return date(int(text[:4]), int(text[4:6]), int(text[6:]))
        if re.fullmatch(r"\d{7}", text):
            return date(int(text[:3]) + 1911, int(text[3:5]), int(text[5:]))
        if re.fullmatch(r"\d{2,3}/\d{2}/\d{2}", text):
            year, month, day = map(int, text.split("/"))
            return date(year + 1911, month, day)
    except ValueError:
        return None
    return None


def _issued_shares(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    text = str(value).strip()
    if len(text) > 30 or not re.fullmatch(r"(?:[1-9]\d*|[1-9]\d{0,2}(?:,\d{3})+)(?:\.0+)?", text):
        return None
    number = Fraction(text.replace(",", ""))
    return number.numerator if number.denominator == 1 and number > 0 else None


def tw_market_cap_metadata(
    twse_rows: Iterable[Mapping], tpex_rows: Iterable[Mapping],
    raw_ohlcv: Mapping[str, Mapping[str, tuple]], *, as_of: date,
) -> dict[str, dict]:
    """Return source-backed, date-matched TWD estimates; missing/conflicts omit.

    Calling code must restrict results to its ordinary-share universe. TDRs and
    preferred securities must not be assigned ordinary-share counts by symbol.
    This function never substitutes an earlier/later close or assumes that a
    profile's counts apply to another date.
    """
    observations, conflicts = {}, set()
    for rows, symbol_key, shares_key, date_key, source in (
        (twse_rows, "公司代號", "已發行普通股數或TDR原股發行股數", "出表日期", "TWSE t187ap03_L issued common shares"),
        (tpex_rows, "SecuritiesCompanyCode", "IssueShares", "Date", "TPEx mopsfin_t187ap03_O issued common shares"),
    ):
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            symbol = str(row.get(symbol_key, "")).strip()
            if not re.fullmatch(r"[0-9]{4,6}", symbol):
                continue
            day, shares = _profile_date(row.get(date_key)), _issued_shares(row.get(shares_key))
            if day is None or day > as_of or shares is None:
                continue
            observation = (day, shares, source)
            previous = observations.get(symbol)
            if previous is not None and previous != observation:
                conflicts.add(symbol)
            observations[symbol] = observation
    result = {}
    as_of_iso = as_of.isoformat()
    for symbol, (day, shares, source) in observations.items():
        if symbol in conflicts:
            continue
        sym_bars = raw_ohlcv.get(symbol, {})
        raw = sym_bars.get(as_of_iso)
        if raw is not None:
            cap_day = as_of
            basis = (
                "issued-common-shares-times-matching-date-raw-close"
                if day == as_of
                else "latest-known-issued-shares-times-as-of-raw-close"
            )
        else:
            raw = sym_bars.get(day.isoformat())
            cap_day = day
            basis = "issued-common-shares-times-matching-date-raw-close"
        if raw is None or len(raw) < 4 or isinstance(raw[3], bool):
            continue
        try:
            close = Fraction(str(raw[3]))
            cap = float(close * shares)
        except (ValueError, TypeError, OverflowError, ZeroDivisionError):
            continue
        if close <= 0 or not math.isfinite(cap) or cap <= 0:
            continue
        result[symbol] = {
            "market_cap": cap,
            "market_cap_as_of": cap_day.isoformat(),
            "market_cap_shares_as_of": day.isoformat(),
            "market_cap_currency": "TWD",
            "market_cap_basis": basis,
            "market_cap_source": source,
            "issued_shares": shares,
        }
    return result
