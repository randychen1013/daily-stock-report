"""Check dated public Taiwan exchange announcements for unapplied capital events.

Positive evidence can quarantine signals. Coverage of these tables does not
certify emerging stocks, ETFs, issuer identities or adjustment factors.
"""
from datetime import date, timedelta
import re
from urllib.parse import urlencode

from .acquisition_io import ProviderHTTPError, ProviderRequestError, strict_json
from .tw_event_terms import emerging_halts, extract_terms, split_notices
from .tw_reconciliation import REVIEWED
from .tw_daily_batch import _official_get, taiwan_roc_to_iso

REPORTS = {
    "twse_rights": "https://www.twse.com.tw/rwd/zh/exRight/TWT49U",
    "twse_reduction": "https://www.twse.com.tw/rwd/zh/reducation/TWTAUU",
    "twse_etf_split": "https://www.twse.com.tw/rwd/zh/split/TWTCAU",
    "twse_par": "https://www.twse.com.tw/rwd/zh/change/TWTB8U",
    "tpex_rights": "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ",
    "tpex_reduction": "https://www.tpex.org.tw/www/zh-tw/bulletin/revivt",
    "tpex_par": "https://www.tpex.org.tw/www/zh-tw/bulletin/pvChgRslt",
}
# Official date-range reports verified for the one-time pre-release gap.
VERIFIED_THROUGH = "2026-12-17"
VERIFIED_FROM = "2026-11-14"
INITIAL_EVENTS = {
    "twse_rights": (
        ("2026-11-18", "5434"), ("2026-11-19", "6924"), ("2026-11-20", "4562"), ("2026-11-27", "3706"),
        ("2026-12-04", "2345"), ("2026-12-07", "2646"), ("2026-12-10", "6657"), ("2026-12-11", "2236"),
    ),
    "twse_reduction": (("2026-11-16", "3714"), ("2026-11-23", "1808"), ("2026-12-14", "2431")),
    "tpex_rights": (("2026-11-16", "5475"), ("2026-12-03", "6160"), ("2026-12-10", "6596"),
                    ("2026-12-10", "7715"), ("2026-12-11", "6725")),
    "tpex_reduction": (("2026-11-16", "4534"), ("2026-11-30", "8291")),
    "twse_etf_split": (("2026-11-17", "00662"), ("2026-12-08", "0053")),
    "tpex_emerging_notice": (("2026-12-14", "3117"),),
}
SYMBOL = re.compile(r"[0-9A-Z]{4,8}")


def parse_events(report, payload, start, end):
    """Reject misdated/invalid tables, including an unproven empty result."""
    if not isinstance(payload, dict) or str(payload.get("stat")).lower() != "ok":
        raise ValueError("Invalid exchange event report")
    left, right = (day.replace("-", "") for day in (start, end))
    if report.startswith("twse_"):
        if report == "twse_etf_split":
            window = payload.get("startDate"), payload.get("endDate")
        elif report == "twse_par":
            params = payload.get("params")
            window = (params.get("startDate"), params.get("endDate")) if isinstance(params, dict) else None
        else:
            window = payload.get("strDate"), payload.get("endDate")
        table = payload
    else:
        window = (left, right) if payload.get("date") == f"{left}~{right}" else None
        tables = payload.get("tables")
        table = tables[0] if isinstance(tables, list) and tables else None
    if window != (left, right) or not isinstance(table, dict):
        raise ValueError("Exchange event report date mismatch")
    fields, rows = table.get("fields"), table.get("data")
    if not isinstance(fields, list) or not isinstance(rows, list) or len(fields) < 3:
        raise ValueError("Invalid exchange event report fields")
    if fields[1] not in {"股票代號", "證券代號", "代號", "ETF代號"}:
        raise ValueError("Invalid event symbol column")
    rights = report.endswith("_rights")
    if rights and fields.count("權/息") != 1:
        raise ValueError("Missing event type")
    type_field = fields.index("權/息") if rights else None
    checked = set()
    for row in rows:
        if not isinstance(row, list) or len(row) < len(fields):
            raise ValueError("Invalid exchange event row")
        raw_day = str(row[0]).replace("年", "/").replace("月", "/").replace("日", "")
        day = taiwan_roc_to_iso(raw_day)
        symbol = str(row[1]).strip()
        if not day or not start <= day <= end or not SYMBOL.fullmatch(symbol):
            raise ValueError("Invalid event date or symbol")
        if not rights or "權" in str(row[type_field]):
            checked.add((day, symbol))
    return sorted(checked)


def check_capital_events(start, end, prior=None, *, transport=None):
    """Extend individual feed cursors, retaining previously observed evidence."""
    previous = prior if isinstance(prior, dict) else {}
    coverage = {name: VERIFIED_THROUGH for name in REPORTS if start >= VERIFIED_FROM and end >= VERIFIED_THROUGH}
    for name, through in (previous.get("coverage") or {}).items():
        coverage[name] = max(coverage.get(name, ""), through)
    events = {k: [tuple(row) for row in rows] for k, rows in (previous.get("events") or {}).items()
              if isinstance(rows, list)}
    unavailable = []
    errors = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, ArithmeticError,
              ProviderRequestError, ProviderHTTPError)
    def get(url):
        return _official_get(url, transport=transport)

    terms = {(row[0], row[1], symbol): tuple(row) for symbol, row in previous.get("terms", [])}
    conflicts = {tuple(row) for row in previous.get("conflicts", [])}
    notices = {(day, symbol): (halt, ratio) for day, symbol, halt, ratio in previous.get("splits", [])}
    try:
        fresh = split_notices(strict_json(get("https://www.twse.com.tw/rwd/zh/split/TWTC9U?response=json")))
        for key, value in fresh.items():
            if key in notices and notices[key] != value:
                conflicts.add(("twse_etf_split", *key))
            else:
                notices[key] = value
    except errors:
        unavailable.append("twse_split_notice")
    try:
        halts = emerging_halts(get("https://mis.tpex.org.tw/ib150news.aspx").decode("utf-8"))
        # A suspension notice is only a hold. Never guess the subsequent exchange ratio.
        seen = set(events.get("tpex_emerging_halt", []))
        for day, sym in halts:
            reviewed = REVIEWED.get(sym)
            if start <= day <= end and not (reviewed and reviewed[0] == "tpex_emerging_notice" and reviewed[3] == day):
                seen.add((day, sym))
        events["tpex_emerging_halt"] = sorted(seen)
    except errors:
        unavailable.append("tpex_emerging_halt")

    for name, base in REPORTS.items():
        cursor = coverage.get(name)
        try:
            # Revisit a rolling window for late publications. Empty TWSE single-day
            # responses may omit their requested dates, so include earlier sessions.
            last = date.fromisoformat(end)
            begin = date.fromisoformat(cursor) + timedelta(days=1) if cursor else date.fromisoformat(start)
            begin = min(begin, last - timedelta(days=40))
            unresolved = [d for d, symbol in events.get(name, [])
                          if (name, d, symbol) not in terms and d > VERIFIED_THROUGH
                          and d >= (last - timedelta(days=365)).isoformat()]
            if unresolved:
                begin = min(begin, date.fromisoformat(min(unresolved)))
            begin = max(start, begin.isoformat())
            if begin > end:
                continue
            if (last - date.fromisoformat(begin)).days > 366:
                raise ValueError("Event window exceeds one year")
            separator = "" if name.startswith("twse_") else "/"
            query = urlencode({"startDate": begin.replace("-", separator),
                               "endDate": end.replace("-", separator), "response": "json"})
            payload = strict_json(get(f"{base}?{query}"))
            seen = parse_events(name, payload, begin, end)
            events[name] = sorted(set(events.get(name, [])) | set(seen))
            coverage[name] = end
            table = payload if name.startswith("twse_") else payload["tables"][0]
            for row in table["data"]:
                day = taiwan_roc_to_iso(str(row[0]).replace("年", "/").replace("月", "/").replace("日", ""))
                symbol = row[1].strip()
                if (day, symbol) not in seen:
                    continue
                key = name, day, symbol
                reviewed = REVIEWED.get(symbol)
                original = reviewed if reviewed and reviewed[:2] == key[:2] else None
                if original and name == "twse_etf_split" and (day, symbol) not in notices:
                    # TWTC9U only returns recent notices. Preserve the checked historical ratio.
                    notices[day, symbol] = original[3:]
                try:
                    parsed = extract_terms(name, row, table["fields"], day, symbol, get, notices)
                    if original:
                        if parsed != original:
                            conflicts.add(key)
                    elif key in terms and terms[key] != parsed:
                        conflicts.add(key)
                    else:
                        terms[key] = parsed
                except errors:
                    if key not in terms:
                        unavailable.append(name + "_detail")
        except errors:
            unavailable.append(name)
    return {"coverage": coverage, "events": events, "unavailable": sorted(set(unavailable)),
            "terms": [[key[2], list(row)] for key, row in sorted(terms.items())],
            "conflicts": [list(key) for key in sorted(conflicts)],
            "splits": [[*key, *value] for key, value in sorted(notices.items())]}


def pending_events(quality, as_of):
    """Only a matching application receipt or a covering base file clears an event."""
    adjusted = quality.get("capital_actions_evidence_as_of") or ""
    latest = {}
    feed = (quality.get("capital_event_watch") or {}).get("events") or {}
    applied = {tuple(key) for key in quality.get("applied_capital_events", [])}
    for report, events in (*INITIAL_EVENTS.items(), *feed.items()):
        for row in events:
            if (not isinstance(row, (list, tuple)) or len(row) != 2 or
                    not all(isinstance(value, str) for value in row)):
                continue
            day, symbol = row
            if adjusted < day <= as_of and SYMBOL.fullmatch(symbol) and (report, day, symbol) not in applied:
                latest[symbol] = max(day, latest.get(symbol, ""))
    return latest


def _listed_date(raw):
    if isinstance(raw, str) and re.fullmatch(r"\d{8}", raw.strip()):
        try:
            return date.fromisoformat(raw.strip()).isoformat()
        except ValueError:
            return None
    return taiwan_roc_to_iso(raw)


def reconcile_listed_companies(twse_companies, tpex_companies, published_venues, as_of):
    """Compare dated company rosters to the scored equity set, without inferring delistings."""
    markets = (
        ("TWSE", twse_companies, "出表日期", "公司代號", "上市日期"),
        ("TPEx", tpex_companies, "Date", "SecuritiesCompanyCode", "DateOfListing"),
    )
    result = {}
    for market, rows, date_key, symbol_key, first_key in markets:
        dates = {taiwan_roc_to_iso(row.get(date_key)) for row in rows}
        if len(dates) != 1:
            continue
        evidence_date = dates.pop()
        if evidence_date is None or evidence_date > as_of:
            continue
        issuer_symbols = {
            symbol for row in rows
            if SYMBOL.fullmatch(symbol := str(row.get(symbol_key, "")).strip())
            and not symbol.startswith("91")  # TWSE roster also includes TDRs outside this equity universe.
            and (listed := _listed_date(row.get(first_key))) and listed <= evidence_date
        }
        if not issuer_symbols:
            continue
        venues = {"TSE", "TIB", "TWSE", "上市", "上市（創新板）"} if market == "TWSE" else {"TPEX", "OTC", "上櫃"}
        result[market] = {
            "as_of": evidence_date,
            "listed_companies": len(issuer_symbols),
            "not_in_snapshot": sorted(issuer_symbols - published_venues.keys()),
            "venue_review": sorted(
                symbol for symbol in issuer_symbols & published_venues.keys()
                if str(published_venues[symbol]).upper() not in venues
            ),
        }
    return result
