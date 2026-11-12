"""Verify bounded acquisition without hitting the public API."""

from datetime import date, datetime, timezone
from hashlib import sha256
import json
from urllib.parse import parse_qs, urlsplit
from urllib.error import URLError

import pytest

from daily_stock_report.market_data.fetch import DataSourceError, fetch_sample


START = date(2025, 1, 1)
END = date(2025, 1, 3)
NOW = datetime(2025, 1, 4, 6, tzinfo=timezone.utc)


def response(url):
    query = parse_qs(urlsplit(url).query)
    row = {"date": "2025-01-02"}
    if "data_id" in query:
        row.update(stock_id=query["data_id"][0], close=100.25)
    return json.dumps({"msg": "success", "status": 200, "data": [row]}).encode()


def fetch(tmp_path, transport=response, **kwargs):
    return fetch_sample(tmp_path / "raw", START, END, transport=transport,
                        now=lambda: NOW, sleep=lambda _: None, **kwargs)


def test_complete_manifest_preserves_exact_responses_and_request_scope(tmp_path):
    calls, pauses = [], []

    def transport(url):
        calls.append(url)
        return response(url)

    manifest = fetch_sample(tmp_path / "raw", START, END, transport=transport,
                            now=lambda: NOW, sleep=pauses.append)
    assert manifest["status"] == "complete"
    assert manifest["schema_version"] == "1"
    assert manifest["source"] == "FinMind"
    assert manifest["usage"] == "local_noncommercial_research_only"
    assert manifest["requested_start"] == START.isoformat()
    assert manifest["requested_end"] == END.isoformat()
    assert len(calls) == len(set(calls)) == len(manifest["records"]) == 11
    assert pauses == [12.1] * 10
    pairs = {(record["dataset"], record["symbol"]) for record in manifest["records"]}
    assert pairs == {
        ("TaiwanStockPrice", symbol) for symbol in ("2330", "2317", "2454", "6488", "TAIEX")
    } | {
        ("USStockPrice", symbol) for symbol in ("AAPL", "MSFT", "NVDA", "QQQ", "^GSPC")
    } | {("TaiwanStockTradingDate", None)}
    for record in manifest["records"]:
        parts = urlsplit(record["url"])
        assert parts.scheme == "https" and parts.netloc == "api.finmindtrade.com"
        assert parts.path == "/api/v4/data"
        assert parse_qs(parts.query) == {key: [value] for key, value in record["request"].items()}
        assert record["request"]["start_date"] == START.isoformat()
        assert record["request"]["end_date"] == END.isoformat()
        raw = (tmp_path / "raw" / record["file"]).read_bytes()
        assert raw == response(record["url"])
        assert record["sha256"] == sha256(raw).hexdigest()
        assert record["retrieved_at"] == NOW.isoformat()
        assert record["api_status"] == 200 and record["rows"] == 1
        assert record["first_date"] == record["last_date"] == "2025-01-02"
        assert record["fields"] == sorted(json.loads(raw)["data"][0])
        assert "/" not in record["file"] and ".." not in record["file"]
    assert json.loads((tmp_path / "raw" / "manifest.json").read_text()) == manifest
    assert len(list((tmp_path / "raw").iterdir())) == 12


@pytest.mark.parametrize("payload,code", [
    (b"not json", "invalid_response"),
    (b'{"status":200,"status":200,"data":[]}', "invalid_response"),
    (b'{"status":200,"data":[{"date":"2025-01-02","stock_id":"2330","close":NaN}]}',
     "invalid_response"),
    (b'{"status":200,"data":[{"date":"2025-01-02","stock_id":"2330",'
     b'"close":1e9999999999999999999999999999999999999}]}', "invalid_response"),
    (b'{"status":402,"data":[],"msg":"paid only"}', "provider_error"),
    (b'{"status":true,"data":[]}', "provider_error"),
    (b'{"status":200,"data":[]}', "empty_response"),
    (b'{"status":200,"data":{}}', "invalid_response"),
    (b'{"status":200,"data":[{"date":"2025-01-02","stock_id":"OTHER"}]}', "symbol_mismatch"),
    (b'{"status":200,"data":[{"date":"2024-12-31","stock_id":"2330"}]}', "date_out_of_range"),
    (b'{"status":200,"data":[{"date":"2025-01-04","stock_id":"2330"}]}', "date_out_of_range"),
    (b'{"status":200,"data":[{"date":"2025-1-2","stock_id":"2330"}]}', "invalid_response"),
    (b'{"status":200,"data":[{"date":"2025-01-02","stock_id":"2330"},'
     b'{"date":"2025-01-02","stock_id":"2330"}]}', "duplicate_date"),
])
def test_bad_response_is_not_recorded_as_success(tmp_path, payload, code):
    with pytest.raises(DataSourceError) as caught:
        fetch(tmp_path, lambda _: payload)
    assert caught.value.code == code
    manifest = json.loads((tmp_path / "raw" / "manifest.json").read_text())
    assert manifest["status"] == "incomplete"
    assert manifest["error"]["code"] == code
    assert manifest["records"] == []
    assert [path.name for path in (tmp_path / "raw").iterdir()] == ["manifest.json"]


def test_partial_failure_retains_verified_evidence_and_stops(tmp_path):
    calls = []

    def transport(url):
        calls.append(url)
        if len(calls) == 3:
            raise URLError("sensitive upstream diagnostic /Users/private")
        return response(url)

    with pytest.raises(DataSourceError) as caught:
        fetch(tmp_path, transport)
    assert caught.value.code == "transport_error"
    assert "private" not in str(caught.value)
    manifest = json.loads((tmp_path / "raw" / "manifest.json").read_text())
    assert len(calls) == 3 and len(manifest["records"]) == 2
    assert manifest["status"] == "incomplete"
    assert len(list((tmp_path / "raw").iterdir())) == 3
    assert "private" not in json.dumps(manifest)


def test_existing_destination_is_never_overwritten_or_requested(tmp_path):
    directory = tmp_path / "raw"
    directory.mkdir()
    saved = directory / "keep.txt"
    saved.write_text("keep")
    with pytest.raises(DataSourceError, match="destination") as caught:
        fetch(tmp_path, lambda _: pytest.fail("must not request"))
    assert caught.value.code == "destination_exists"
    assert saved.read_text() == "keep" and len(list(directory.iterdir())) == 1


@pytest.mark.parametrize("start,end", [(END, START), ("2025-01-01", END),
                                        (datetime(2025, 1, 1), END)])
def test_invalid_request_dates_do_not_create_files_or_request(tmp_path, start, end):
    with pytest.raises(DataSourceError) as caught:
        fetch_sample(tmp_path / "raw", start, end,
                     transport=lambda _: pytest.fail("must not request"))
    assert caught.value.code == "invalid_request"
    assert not (tmp_path / "raw").exists()


def test_response_size_is_bounded_even_for_injected_transport(tmp_path):
    with pytest.raises(DataSourceError) as caught:
        fetch(tmp_path, lambda _: b" " * (20 * 1024 * 1024 + 1))
    assert caught.value.code == "response_too_large"


def test_retrieval_clock_must_be_aware(tmp_path):
    with pytest.raises(DataSourceError) as caught:
        fetch_sample(tmp_path / "raw", START, END, transport=response,
                     now=lambda: datetime(2025, 1, 4), sleep=lambda _: None)
    assert caught.value.code == "invalid_clock"


def test_numeric_precision_is_not_rewritten_in_raw_evidence(tmp_path):
    def precise(url):
        return response(url).replace(b"100.25", b"100.2500000000000000000000000001")

    manifest = fetch(tmp_path, precise)
    raw = (tmp_path / "raw" / manifest["records"][0]["file"]).read_bytes()
    assert b"100.2500000000000000000000000001" in raw
