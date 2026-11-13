"""Offline boundaries for raw US verification acquisition; no provider calls."""

from copy import deepcopy
from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlsplit

import pytest

from daily_stock_report.market_data.us_verification_fetch import (
    next_ticker_url,
    us_sessions,
    validate_daily,
    validate_tickers,
)


SESSION = date(2026, 11, 12)
UNTRUSTED = "UNTRUSTED_PAYLOAD_SENTINEL"


def _milliseconds(iso_datetime):
    return int(datetime.fromisoformat(iso_datetime).timestamp() * 1000)


@pytest.fixture
def daily_payload():
    timestamp = _milliseconds("2026-11-12T05:00:00+00:00")
    return {
        "status": "OK",
        "adjusted": True,
        "results": [
            {"T": "QQQ", "t": timestamp, "c": 500.25},
            {"T": "AAPL", "t": timestamp, "c": 200},
        ],
    }


@pytest.fixture
def ticker_payload():
    return {"status": "OK", "results": [{"ticker": "QQQ"}, {"ticker": "AAPL"}]}


def test_default_calendar_has_exact_314_ordered_sessions():
    sessions = us_sessions(SESSION)

    assert isinstance(sessions, tuple)
    assert len(sessions) == len(set(sessions)) == 314
    assert sessions == tuple(sorted(sessions))
    assert sessions[0] == date(2025, 8, 15)
    assert sessions[-1] == SESSION
    assert all(type(session) is date and session.weekday() < 5 for session in sessions)


@pytest.mark.parametrize("holiday,as_of", [
    (date(2025, 9, 1), date(2025, 9, 2)),
    (date(2025, 11, 27), date(2025, 11, 28)),
    (date(2025, 12, 25), date(2025, 12, 26)),
    (date(2026, 1, 1), date(2026, 1, 2)),
    (date(2026, 1, 19), date(2026, 1, 20)),
    (date(2026, 2, 16), date(2026, 2, 17)),
    (date(2026, 4, 3), date(2026, 4, 6)),
    (date(2026, 5, 25), date(2026, 5, 26)),
    (date(2026, 6, 19), date(2026, 6, 22)),
    (date(2026, 7, 3), date(2026, 7, 6)),
    (date(2026, 9, 7), date(2026, 9, 8)),
    (date(2026, 11, 26), date(2026, 11, 27)),
    (date(2026, 12, 25), date(2026, 12, 28)),
])
def test_calendar_omits_each_declared_nyse_holiday(holiday, as_of):
    sessions = us_sessions(as_of, count=3)

    assert sessions[0] < holiday < sessions[-1]
    assert holiday not in sessions


@pytest.mark.parametrize("early_close", [date(2025, 11, 28), date(2025, 12, 24)])
def test_early_closes_are_trading_sessions(early_close):
    assert us_sessions(early_close, count=1) == (early_close,)


def test_veterans_day_remains_a_trading_session():
    assert us_sessions(SESSION, count=2) == (date(2026, 11, 11), SESSION)


@pytest.mark.parametrize("boundary", [date(2025, 8, 1), date(2026, 12, 31)])
def test_calendar_supports_both_declared_scope_boundaries(boundary):
    assert us_sessions(boundary, count=1) == (boundary,)


@pytest.mark.parametrize("as_of", [
    None, "2026-11-12", True, datetime(2026, 11, 12, tzinfo=timezone.utc),
    date(2025, 7, 31), date(2027, 1, 4), date(2026, 11, 14), date(2026, 11, 26),
])
def test_calendar_rejects_invalid_or_nontrading_as_of(as_of):
    with pytest.raises(ValueError):
        us_sessions(as_of, count=1)


@pytest.mark.parametrize("count", [True, False, 0, -1, 1.5, "314", None])
def test_calendar_rejects_nonpositive_or_noninteger_counts(count):
    with pytest.raises(ValueError):
        us_sessions(SESSION, count=count)


def test_calendar_rejects_insufficient_history_in_declared_scope():
    with pytest.raises(ValueError):
        us_sessions(date(2025, 8, 1), count=2)


def test_no_next_page_has_no_next_url():
    assert next_ticker_url(None) is None


@pytest.mark.parametrize("host", ["api.massive.com", "api.polygon.io"])
def test_next_url_canonicalizes_supported_hosts_without_losing_cursor(host):
    result = next_ticker_url(
        f"https://{host}/v3/reference/tickers?cursor=opaque%2B%2F%3D&limit=1000"
    )
    parsed = urlsplit(result)

    assert (parsed.scheme, parsed.netloc, parsed.path) == (
        "https", "api.massive.com", "/v3/reference/tickers",
    )
    assert parse_qs(parsed.query) == {"cursor": ["opaque+/="], "limit": ["1000"]}
    assert parsed.fragment == ""


def test_next_url_accepts_only_the_documented_reference_query_fields():
    query = (
        "cursor=opaque&limit=1000&market=stocks&active=true&date=2026-11-12"
        "&sort=ticker&order=asc&exchange=XNAS&locale=us"
    )
    result = next_ticker_url(f"https://api.massive.com/v3/reference/tickers?{query}")

    assert parse_qs(urlsplit(result).query) == parse_qs(query)


@pytest.mark.parametrize("url", [
    1, True, {}, "", "/v3/reference/tickers?cursor=opaque",
    "http://api.massive.com/v3/reference/tickers?cursor=opaque",
    "ftp://api.massive.com/v3/reference/tickers?cursor=opaque",
    "https://example.com/v3/reference/tickers?cursor=opaque",
    "https://api.massive.com.example.com/v3/reference/tickers?cursor=opaque",
    "https://user@api.massive.com/v3/reference/tickers?cursor=opaque",
    "https://user:password@api.massive.com/v3/reference/tickers?cursor=opaque",
    "https://api.massive.com:443/v3/reference/tickers?cursor=opaque",
    "https://api.massive.com:8443/v3/reference/tickers?cursor=opaque",
    "https://api.massive.com/v3/reference/tickers/?cursor=opaque",
    "https://api.massive.com/v2/aggs/grouped?cursor=opaque",
    "https://api.massive.com/v3/reference/tickers?cursor=opaque#fragment",
])
def test_next_url_rejects_noncanonical_or_untrusted_destinations(url):
    with pytest.raises(ValueError):
        next_ticker_url(url)


@pytest.mark.parametrize("query", [
    "", "limit=1000", "cursor=", "cursor", "cursor=one&cursor=two",
    "cursor=one&limit=100&limit=1000", "cursor=one&unknown=value",
    "cursor=one&apiKey=fixture-placeholder", "cursor=one&%61piKey=fixture-placeholder",
])
def test_next_url_rejects_missing_cursor_duplicates_unknown_fields_and_api_keys(query):
    with pytest.raises(ValueError):
        next_ticker_url(f"https://api.massive.com/v3/reference/tickers?{query}")


@pytest.mark.parametrize("status", ["OK", "DELAYED"])
def test_daily_validation_accepts_raw_rows_and_does_not_mutate_payload(daily_payload, status):
    daily_payload["status"] = status
    original = deepcopy(daily_payload)

    assert validate_daily(daily_payload, SESSION) == 2
    assert daily_payload == original


def test_daily_acquisition_accepts_zero_for_later_price_quality_classification(daily_payload):
    daily_payload["results"][1]["c"] = 0

    assert validate_daily(daily_payload, SESSION) == 2


@pytest.mark.parametrize("session,timestamp", [
    (SESSION, "2026-11-12T05:00:00+00:00"),
    (SESSION, "2026-11-13T04:59:59+00:00"),
    (date(2026, 7, 1), "2026-07-01T04:00:00+00:00"),
    (date(2026, 7, 1), "2026-07-02T03:59:59+00:00"),
])
def test_daily_timestamps_use_new_york_calendar_date_including_dst(
    daily_payload, session, timestamp,
):
    for row in daily_payload["results"]:
        row["t"] = _milliseconds(timestamp)

    assert validate_daily(daily_payload, session) == 2


@pytest.mark.parametrize("payload", [
    None, [], "{}", True,
    {"status": "ERROR", "adjusted": True, "results": [{"T": "QQQ"}]},
    {"adjusted": True, "results": [{"T": "QQQ"}]},
    {"status": "OK", "results": []},
    {"status": "OK", "adjusted": False, "results": []},
    {"status": "OK", "adjusted": 1, "results": []},
    {"status": "OK", "adjusted": True, "results": []},
    {"status": "OK", "adjusted": True, "results": {}},
    {"status": "OK", "adjusted": True, "results": [None]},
])
def test_daily_rejects_invalid_envelopes(payload):
    with pytest.raises(ValueError):
        validate_daily(payload, SESSION)


@pytest.mark.parametrize("field,value", [
    ("status", "ERROR"), ("status", "ok"), ("status", None), ("status", True),
    ("adjusted", False), ("adjusted", 1), ("adjusted", None),
])
def test_daily_envelope_flags_are_required_independently(daily_payload, field, value):
    daily_payload[field] = value

    with pytest.raises(ValueError):
        validate_daily(daily_payload, SESSION)


@pytest.mark.parametrize("symbol", [None, "", " AAPL", "AAPL ", "AA\nPL", 123, True, "QQQ"])
def test_daily_rejects_unclean_or_duplicate_ticker_symbols(daily_payload, symbol):
    daily_payload["results"][1]["T"] = symbol

    with pytest.raises(ValueError):
        validate_daily(daily_payload, SESSION)


def test_daily_requires_the_qqq_benchmark(daily_payload):
    daily_payload["results"] = daily_payload["results"][1:]

    with pytest.raises(ValueError):
        validate_daily(daily_payload, SESSION)


@pytest.mark.parametrize("timestamp", [
    None, True, "1794459600000", float("nan"), float("inf"), -float("inf"),
    10**100, 1_794_459_600, _milliseconds("2026-11-12T00:00:00+00:00"),
    _milliseconds("2026-11-13T05:00:00+00:00"),
])
def test_daily_rejects_invalid_or_wrong_new_york_date_timestamps(daily_payload, timestamp):
    daily_payload["results"][1]["t"] = timestamp

    with pytest.raises(ValueError):
        validate_daily(daily_payload, SESSION)


@pytest.mark.parametrize("close", [None, True, False, "200", -0.01, float("nan"), float("inf"), -float("inf")])
def test_daily_rejects_nonfinite_negative_or_nonnumeric_closes(daily_payload, close):
    daily_payload["results"][1]["c"] = close

    with pytest.raises(ValueError):
        validate_daily(daily_payload, SESSION)


def test_ticker_validation_accepts_minimal_classifiable_records_without_mutation(ticker_payload):
    original = deepcopy(ticker_payload)

    assert validate_tickers(ticker_payload) == 2
    assert ticker_payload == original


@pytest.mark.parametrize("payload", [
    None, [], "{}", True, {},
    {"status": "DELAYED", "results": [{"ticker": "QQQ"}]},
    {"status": "ERROR", "results": [{"ticker": "QQQ"}]},
    {"status": "OK"}, {"status": "OK", "results": []},
    {"status": "OK", "results": {}}, {"status": "OK", "results": [None]},
])
def test_ticker_validation_rejects_invalid_envelopes(payload):
    with pytest.raises(ValueError):
        validate_tickers(payload)


@pytest.mark.parametrize("symbol", [None, "", " AAPL", "AAPL ", "AA\nPL", 123, True, "QQQ"])
def test_ticker_validation_rejects_unclean_or_duplicate_symbols(ticker_payload, symbol):
    ticker_payload["results"][1]["ticker"] = symbol

    with pytest.raises(ValueError):
        validate_tickers(ticker_payload)


@pytest.mark.parametrize("field", ["T", "t", "c"])
def test_daily_rows_require_each_acquisition_field(daily_payload, field):
    del daily_payload["results"][1][field]

    with pytest.raises(ValueError):
        validate_daily(daily_payload, SESSION)


@pytest.mark.parametrize("validate,args", [
    (next_ticker_url, (f"https://{UNTRUSTED}.example/v3/reference/tickers?cursor=opaque",)),
    (validate_daily, ({"status": UNTRUSTED, "results": []}, SESSION)),
    (validate_tickers, ({"status": UNTRUSTED, "results": []},)),
])
def test_validation_errors_do_not_disclose_untrusted_payloads(validate, args):
    with pytest.raises(ValueError) as caught:
        validate(*args)

    assert UNTRUSTED not in str(caught.value)
