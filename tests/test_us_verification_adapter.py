"""US candidate and price-coverage evidence, without requests or IPO guesses."""

import base64
from copy import deepcopy
from datetime import date, datetime
import hashlib
import json
from urllib.parse import urlencode

import pytest

from daily_stock_report.market_data.us_verification_adapter import (
    CachedSource, build_us_source_plan, load_us_source_plan,
)
from daily_stock_report.market_data.us_verification_fetch import EXCHANGES, us_sessions


AS_OF = date(2026, 11, 12)
SESSIONS = us_sessions(AS_OF, 3)
ORIGIN = "https://api.massive.com"


def source(payload, url):
    raw = json.dumps(payload, sort_keys=True).encode()
    return CachedSource(payload, {"request_url": url,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "retrieved_at": "2026-11-13T11:00:00+00:00"})


def reference_url(exchange):
    return ORIGIN + "/v3/reference/tickers?" + urlencode({"market": "stocks", "locale": "us",
        "exchange": exchange, "active": "true", "date": AS_OF.isoformat(), "limit": 1000,
        "sort": "ticker", "order": "asc"})


def ticker(symbol, exchange, kind="CS", **extra):
    return {"ticker": symbol, "name": symbol + " corporation", "type": kind,
        "market": "stocks", "locale": "us", "primary_exchange": exchange,
        "active": True, **extra}


def day_source(day, prices):
    payload = {"status": "OK", "adjusted": True, "results": [
        {"T": symbol, "c": close, "t": int(datetime.fromisoformat(day.isoformat()
            + "T05:00:00+00:00").timestamp() * 1000)} for symbol, close in prices.items()]}
    return source(payload, ORIGIN + "/v2/aggs/grouped/locale/us/market/stocks/"
        + day.isoformat() + "?adjusted=true&include_otc=false")


@pytest.fixture
def inputs():
    identity = {"schema": "us-raw-verification-v1", "as_of": AS_OF.isoformat(),
        "sessions": [d.isoformat() for d in SESSIONS], "exchanges": list(EXCHANGES),
        "adjusted": True, "include_otc": False}
    types = source({"status": "OK", "results": [
        {"code": code, "description": label, "asset_class": "stocks", "locale": "us"}
        for code, label in [("CS", "Common Stock"), ("ADRC", "Common ADR"),
            ("ETF", "Exchange Traded Fund"), ("PFD", "Preferred Stock")]]},
        ORIGIN + "/v3/reference/tickers/types?asset_class=stocks&locale=us")
    references = {"XNAS": [source({"status": "OK", "results": [
        ticker("AAA", "XNAS", cik="000001", composite_figi="FIGI-A"),
        ticker("QQQ", "XNAS", "ETF"), ticker("PREF", "XNAS", "PFD")]}, reference_url("XNAS"))],
        "XNYS": [source({"status": "OK", "results": [
            ticker("REIT", "XNYS"), ticker("ADR", "XNYS", "ADRC")]}, reference_url("XNYS"))],
        "XASE": [source({"status": "OK", "results": [ticker("NEW", "XASE")]}, reference_url("XASE"))]}
    days = [day_source(day, {"QQQ": 500, "AAA": 10+i, "REIT": 50, "ADR": 20,
            **({"NEW": 5} if i == 2 else {})}) for i, day in enumerate(SESSIONS)]
    return identity, types, references, days


def run(inputs):
    return build_us_source_plan(*inputs)


def test_all_common_and_common_adrs_retained_without_invented_reit_type(inputs):
    result = run(inputs)
    rows = {row["symbol"]: row for row in result["universe"]}
    assert list(rows) == ["AAA", "ADR", "NEW", "REIT"]
    assert rows["AAA"]["kind"] == rows["REIT"]["kind"] == "common_stock"
    assert rows["ADR"]["kind"] == "adr"
    assert rows["AAA"]["provider_identifiers"] == {"cik": "000001", "composite_figi": "FIGI-A"}
    assert result["counts"] == {"reference_instruments": 6, "candidates": 4,
        "excluded_instruments": 2, "candidate_types": {"ADRC": 1, "CS": 3},
        "candidate_exchanges": {"XASE": 1, "XNAS": 1, "XNYS": 2},
        "reference_types": {"ADRC": 1, "CS": 3, "ETF": 1, "PFD": 1}}
    assert {(x["symbol"], x["provider_type"]) for x in result["excluded"]} == {("PREF", "PFD"), ("QQQ", "ETF")}
    assert result["benchmark"]["symbol"] == "QQQ"
    assert result["benchmark"]["positive_sessions"] == 3
    assert result["full_market_verified"] is False
    assert "CS_includes_REIT_without_separate_REIT_classification" in result["limitations"]


def test_short_observed_history_does_not_become_an_invented_listing_date(inputs):
    result = run(inputs)
    rows = {row["symbol"]: row for row in result["universe"]}
    new = rows["NEW"]
    assert new["listed_on"] is None
    assert new["first_positive_bar"] == AS_OF.isoformat()
    assert new["missing_bar_sessions"] == [d.isoformat() for d in SESSIONS[:-1]]
    assert new["history_resolution"] == "listing_date_not_verified"
    assert new["needs_gap_review"] is True
    assert rows["AAA"]["listed_on"] is None
    assert rows["AAA"]["positive_sessions"] == 3
    assert rows["AAA"]["needs_gap_review"] is False
    assert rows["AAA"]["as_of_close"] == "12"


def test_human_company_names_preserve_unicode_formatting_characters(inputs):
    name = "BrasilAgro - Companhia Brasileira de Propriedades Agra\u00adcolas"
    inputs[2]["XNAS"][0].payload["results"][0]["name"] = name
    assert next(x for x in run(inputs)["universe"] if x["symbol"] == "AAA")["name"] == name


def test_incomplete_download_is_separate_from_missing_in_an_acquired_day(inputs):
    identity, types, refs, days = inputs
    result = build_us_source_plan(identity, types, refs, days[1:])
    assert result["acquired_sessions"] == [d.isoformat() for d in SESSIONS[1:]]
    assert result["not_acquired_sessions"] == [SESSIONS[0].isoformat()]
    assert result["raw_acquisition_complete"] is False
    aaa = next(x for x in result["universe"] if x["symbol"] == "AAA")
    assert aaa["missing_bar_sessions"] == []
    assert aaa["positive_sessions"] == 2
    assert result["full_market_verified"] is False


def test_zero_is_distinct_from_absent_and_neither_becomes_a_usable_close(inputs):
    identity, types, refs, days = inputs
    days[-1] = day_source(AS_OF, {"QQQ": 500, "AAA": 0, "ADR": 20})
    result = build_us_source_plan(identity, types, refs, days)
    rows = {x["symbol"]: x for x in result["universe"]}
    assert rows["AAA"]["nonpositive_bar_sessions"] == [AS_OF.isoformat()]
    assert rows["AAA"]["missing_bar_sessions"] == []
    assert rows["AAA"]["as_of_close"] is None
    assert rows["REIT"]["missing_bar_sessions"] == [AS_OF.isoformat()]
    assert rows["REIT"]["nonpositive_bar_sessions"] == []
    assert rows["NEW"]["first_positive_bar"] is None
    assert rows["NEW"]["positive_sessions"] == 0
    assert all(x["needs_gap_review"] for x in (rows["AAA"], rows["REIT"], rows["NEW"]))


def test_provenance_and_plan_fingerprint_are_deterministic_and_inputs_untouched(inputs):
    original = deepcopy(inputs)
    result = run(inputs)
    identity, types, refs, days = inputs
    shuffled = build_us_source_plan(identity, types, dict(reversed(list(refs.items()))), reversed(days))
    assert result == shuffled
    assert inputs == original
    assert result["source_evidence"][0]["retrieved_at"] == "2026-11-13T11:00:00+00:00"
    assert result["as_of"] == "2026-11-12"
    claimed = result.pop("plan_sha256")
    assert claimed == hashlib.sha256(json.dumps(result, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


@pytest.mark.parametrize("change", [
    {"market": "crypto"}, {"locale": "gb"}, {"primary_exchange": "XNYS"},
    {"active": False}, {"active": 1}, {"type": "UNKNOWN"}, {"type": {}}, {"name": ""},
    {"name": "company\nname"}, {"name": "company\ud800name"},
])
def test_reference_metadata_mismatch_fails_instead_of_dropping_ticker(inputs, change):
    identity, types, refs, days = inputs
    refs["XNAS"][0].payload["results"][0].update(change)
    with pytest.raises(ValueError):
        build_us_source_plan(identity, types, refs, days)


def test_duplicate_across_reference_pages_or_exchanges_is_not_silently_deduplicated(inputs):
    identity, types, refs, days = inputs
    refs["XNYS"][0].payload["results"].append(ticker("AAA", "XNYS"))
    with pytest.raises(ValueError):
        build_us_source_plan(identity, types, refs, days)


def test_reference_pagination_must_match_previous_next_url(inputs):
    identity, types, refs, days = inputs
    following = ORIGIN + "/v3/reference/tickers?cursor=next"
    refs["XNAS"][0].payload["next_url"] = following
    refs["XNAS"].append(source({"status": "OK", "results": [ticker("ZZZ", "XNAS")]},
        ORIGIN + "/v3/reference/tickers?cursor=different"))
    with pytest.raises(ValueError):
        build_us_source_plan(identity, types, refs, days)


def test_missing_reference_page_is_explicit_partial_audit_not_complete_universe(inputs):
    identity, types, refs, days = inputs
    refs["XNAS"][0].payload["next_url"] = ORIGIN + "/v3/reference/tickers?cursor=next"
    result = build_us_source_plan(identity, types, refs, days)
    assert result["reference_complete"] is False
    assert result["raw_acquisition_complete"] is False
    assert result["pending_reference_exchanges"] == ["XNAS"]


@pytest.mark.parametrize("field,value", [
    ("as_of", "2026-11-14"), ("schema", "other"), ("adjusted", False),
    ("include_otc", True), ("exchanges", ["XNAS"]), ("sessions", ["2026-11-12", "2026-11-11"]),
])
def test_mismatched_acquisition_identity_is_rejected(inputs, field, value):
    inputs[0][field] = value
    with pytest.raises(ValueError):
        run(inputs)


@pytest.mark.parametrize("field,value", [
    ("request_url", "https://example.com/stolen"), ("sha256", "bad"),
    ("retrieved_at", "2026-11-13T11:00:00"), ("retrieved_at", "bad"),
])
def test_invalid_provenance_is_rejected(inputs, field, value):
    inputs[1].provenance[field] = value
    with pytest.raises(ValueError):
        run(inputs)


def test_duplicate_day_is_rejected(inputs):
    identity, types, refs, days = inputs
    with pytest.raises(ValueError):
        build_us_source_plan(identity, types, refs, days + [days[0]])


@pytest.mark.parametrize("provenance", [None, [], {"request_url": []}])
def test_malformed_daily_provenance_has_a_safe_validation_error(inputs, provenance):
    identity, types, refs, days = inputs
    days[0] = CachedSource(days[0].payload, provenance)
    with pytest.raises(ValueError):
        build_us_source_plan(identity, types, refs, days)


def test_out_of_window_day_is_rejected(inputs):
    identity, types, refs, days = inputs
    with pytest.raises(ValueError):
        build_us_source_plan(identity, types, refs,
            days + [day_source(date(2026, 11, 9), {"QQQ": 500})])


def save_source(path, cached):
    raw = json.dumps(cached.payload, sort_keys=True).encode()
    obj = {**cached.provenance, "sha256": hashlib.sha256(raw).hexdigest(),
        "raw_base64": base64.b64encode(raw).decode()}
    path.write_text(json.dumps(obj))
    path.chmod(0o600)


def save_job(tmp_path, inputs):
    identity, types, refs, days = inputs
    tmp_path.chmod(0o700)
    (tmp_path / "identity.json").write_text(json.dumps(identity))
    (tmp_path / "identity.json").chmod(0o600)
    save_source(tmp_path / "ticker-types.json", types)
    for exchange, pages in refs.items():
        for i, page in enumerate(pages, 1):
            save_source(tmp_path / f"tickers-{exchange}-{i:04d}.json", page)
    for day, cached in zip(SESSIONS, days):
        save_source(tmp_path / f"day-{day.isoformat()}.json", cached)


def test_cache_loader_matches_pure_plan_without_touching_running_job(tmp_path, inputs):
    save_job(tmp_path, inputs)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert load_us_source_plan(tmp_path) == run(inputs)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    assert not (tmp_path / "rate.json").exists()
    assert not (tmp_path / ".lock").exists()


def test_cache_loader_accepts_missing_day_as_partial_evidence(tmp_path, inputs):
    save_job(tmp_path, inputs)
    (tmp_path / f"day-{SESSIONS[0].isoformat()}.json").unlink()
    result = load_us_source_plan(tmp_path)
    assert result["not_acquired_sessions"] == [SESSIONS[0].isoformat()]
    assert result["raw_acquisition_complete"] is False


def test_cache_loader_rejects_tampered_hash(tmp_path, inputs):
    save_job(tmp_path, inputs)
    path = tmp_path / "tickers-XNAS-0001.json"
    obj = json.loads(path.read_text())
    obj["sha256"] = "0" * 64
    path.write_text(json.dumps(obj))
    with pytest.raises(ValueError):
        load_us_source_plan(tmp_path)


def test_cache_loader_does_not_follow_symlink(tmp_path, inputs):
    save_job(tmp_path, inputs)
    real = tmp_path / "tickers-XNAS-0001.json"
    moved = tmp_path / "other.json"
    real.rename(moved)
    real.symlink_to(moved)
    with pytest.raises(ValueError):
        load_us_source_plan(tmp_path)
