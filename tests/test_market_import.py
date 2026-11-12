"""Import real-source envelopes only when their declared evidence is coherent."""

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from urllib.parse import quote, urlencode

import pytest

from daily_stock_report import parse_snapshot, report_to_dict, screen
from daily_stock_report.market_data.fetch import DataSourceError
from daily_stock_report.market_data.importer import build_research_snapshot


REQUESTS = (
    *(("TaiwanStockPrice", symbol) for symbol in ("2330", "2317", "2454", "6488", "TAIEX")),
    *(("USStockPrice", symbol) for symbol in ("AAPL", "MSFT", "NVDA", "QQQ", "^GSPC")),
    ("TaiwanStockTradingDate", None),
)
ENDPOINT = "https://api.finmindtrade.com/api/v4/data"


def save_manifest(directory, manifest):
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def rewrite_raw(directory, manifest, number, change, *, update_metadata=True):
    record = manifest["records"][number]
    path = directory / record["file"]
    payload = json.loads(path.read_text(encoding="utf-8"))
    change(payload)
    raw = json.dumps(payload).encode("utf-8")
    path.write_bytes(raw)
    if update_metadata:
        rows = payload["data"]
        record.update(
            sha256=sha256(raw).hexdigest(), rows=len(rows),
            fields=sorted({key for row in rows for key in row}),
            first_date=min(row["date"] for row in rows),
            last_date=max(row["date"] for row in rows),
        )
        save_manifest(directory, manifest)


@pytest.fixture
def acquisition(tmp_path):
    def make(count=253):
        directory = tmp_path / f"source-{count}"
        directory.mkdir()
        dates = []
        cursor = date(2025, 1, 2)
        while len(dates) < count:
            if cursor.weekday() < 5:
                dates.append(cursor.isoformat())
            cursor += timedelta(days=1)
        manifest = {
            "schema_version": "1", "source": "FinMind",
            "usage": "local_noncommercial_research_only", "status": "complete",
            "requested_start": "2025-01-01", "requested_end": "2026-11-11", "records": [],
        }
        for number, (dataset, symbol) in enumerate(REQUESTS):
            query = {"dataset": dataset, "start_date": "2025-01-01", "end_date": "2026-11-11"}
            if symbol is not None:
                query["data_id"] = symbol
            close_field = "Close" if dataset == "USStockPrice" else "close"
            benchmark = symbol in ("TAIEX", "QQQ", "^GSPC")
            rows = [{"date": day} if symbol is None else {
                "date": day, "stock_id": symbol,
                close_field: 100 if benchmark else 100 + (number + 1) * index,
            } for index, day in enumerate(dates)]
            raw = json.dumps({"status": 200, "msg": "success", "data": rows}).encode("utf-8")
            filename = f"{dataset}-{quote(symbol, safe='') if symbol else 'all'}.json"
            (directory / filename).write_bytes(raw)
            retrieved = datetime(2026, 11, 12, 5, 0, number, tzinfo=timezone.utc)
            manifest["records"].append({
                "dataset": dataset, "symbol": symbol, "request": query,
                "url": ENDPOINT + "?" + urlencode(query), "retrieved_at": retrieved.isoformat(),
                "sha256": sha256(raw).hexdigest(), "file": filename, "api_status": 200,
                "rows": count, "fields": sorted({key for row in rows for key in row}),
                "first_date": dates[0], "last_date": dates[-1],
            })
        save_manifest(directory, manifest)
        return directory, manifest, dates
    return make


def test_import_is_reproducible_and_screenable_with_explicit_research_limits(acquisition):
    directory, manifest, dates = acquisition()
    original_manifest = deepcopy(manifest)
    imported = build_research_snapshot(directory)
    repeated = build_research_snapshot(directory)
    assert imported.snapshot == repeated.snapshot
    assert imported.quality == repeated.quality
    assert json.loads((directory / "manifest.json").read_text()) == original_manifest
    assert imported.quality["usage"] == "local_noncommercial_research_only"
    assert imported.quality["price_basis"] == "provider-close-unverified-v1"
    snapshot = parse_snapshot(imported.snapshot)
    assert snapshot.schema_version == "2"
    assert snapshot.is_demo is False
    assert {market.market for market in snapshot.markets} == {"TW", "US"}
    for market in snapshot.markets:
        assert market.as_of.isoformat() == dates[-1]
        assert len(market.sessions) == 253
        assert all(instrument.listed_on is None for instrument in market.universe)
        assert all(instrument.history_start.isoformat() == dates[0] for instrument in market.universe)
        assert all(market.history_is_lower_bound(instrument.symbol) for instrument in market.universe)
    report = report_to_dict(screen(snapshot))
    assert report["status"] == "complete"
    assert report["mode"] == "local_research"
    assert "sample_universe_not_marketwide" in report["research_warnings"]
    assert {market["market"]: market["counts"]["ranking_eligible"] for market in report["markets"]} == {"TW": 4, "US": 3}


def test_custom_filters_are_used_without_changing_source_evidence(acquisition):
    directory, _, _ = acquisition()
    filters = {"rs_threshold": 85, "rs_operator": ">", "sma_enabled": True, "rs_line_mode": "breakout"}
    before = deepcopy(filters)
    imported = build_research_snapshot(directory, filters=filters)
    assert filters == before
    assert all(market["filters"] == filters for market in imported.snapshot["markets"])
    assert report_to_dict(screen(parse_snapshot(imported.snapshot)))["status"] == "complete"


def test_availability_uses_actual_record_retrieval_time(acquisition):
    directory, manifest, _ = acquisition()
    snapshot = parse_snapshot(build_research_snapshot(directory).snapshot)
    retrievals = {record["symbol"]: datetime.fromisoformat(record["retrieved_at"])
                  for record in manifest["records"] if record["symbol"] is not None}
    assert snapshot.cutoff == max(datetime.fromisoformat(record["retrieved_at"]) for record in manifest["records"])
    for market in snapshot.markets:
        for series in market.series:
            assert all(bar.available_at == retrievals[series.symbol] for bar in series.bars)


def test_original_byte_changes_are_detected_before_normalizing(acquisition):
    directory, manifest, _ = acquisition()
    path = directory / manifest["records"][0]["file"]
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


def test_incomplete_acquisition_never_becomes_a_valid_snapshot(acquisition):
    directory, manifest, _ = acquisition()
    manifest["status"] = "incomplete"
    save_manifest(directory, manifest)
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


@pytest.mark.parametrize("change", ["missing", "duplicate"])
def test_exact_fixed_request_set_is_required(acquisition, change):
    directory, manifest, _ = acquisition()
    if change == "missing":
        manifest["records"].pop()
    else:
        manifest["records"].append(deepcopy(manifest["records"][0]))
    save_manifest(directory, manifest)
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


def test_relative_path_traversal_is_rejected_even_for_existing_raw_file(acquisition):
    directory, manifest, _ = acquisition()
    record = manifest["records"][0]
    outside = directory.parent / "outside.json"
    outside.write_bytes((directory / record["file"]).read_bytes())
    record["file"] = "../outside.json"
    save_manifest(directory, manifest)
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


@pytest.mark.parametrize("outside", [False, True])
def test_raw_symlinks_are_rejected(acquisition, outside):
    directory, manifest, _ = acquisition()
    path = directory / manifest["records"][0]["file"]
    target = (directory.parent if outside else directory) / "linked-original.json"
    path.rename(target)
    path.symlink_to(target)
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


@pytest.mark.parametrize("field,value", [
    ("rows", 999), ("fields", ["date", "wrong_field"]),
    ("first_date", "2025-01-03"), ("last_date", "2026-11-11"),
    ("url", "https://example.invalid/data"), ("retrieved_at", "2026-11-12T05:00:00"),
])
def test_provenance_metadata_must_match_raw_and_request_contract(acquisition, field, value):
    directory, manifest, _ = acquisition()
    manifest["records"][0][field] = value
    save_manifest(directory, manifest)
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


@pytest.mark.parametrize("change", ["symbol", "range", "duplicate"])
def test_rehashed_wrong_symbol_range_or_duplicate_rows_are_rejected(acquisition, change):
    directory, manifest, _ = acquisition()
    def mutate(payload):
        if change == "symbol":
            payload["data"][0]["stock_id"] = "WRONG"
        elif change == "range":
            payload["data"][0]["date"] = "2024-12-31"
        else:
            payload["data"].append(deepcopy(payload["data"][0]))
    rewrite_raw(directory, manifest, 0, mutate)
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


def test_zero_price_is_missing_data_and_blocks_market_instead_of_becoming_zero_result(acquisition):
    directory, manifest, dates = acquisition()
    rewrite_raw(directory, manifest, 0, lambda payload: payload["data"][-1].update(close=0))
    imported = build_research_snapshot(directory)
    snapshot = parse_snapshot(imported.snapshot)
    tw = next(market for market in snapshot.markets if market.market == "TW")
    assert date.fromisoformat(dates[-1]) not in tw.prices("2330")
    report = report_to_dict(screen(snapshot))
    tw_report = next(market for market in report["markets"] if market["market"] == "TW")
    us_report = next(market for market in report["markets"] if market["market"] == "US")
    assert tw_report["status"] == "incomplete"
    assert tw_report["matched_symbols"] is None
    assert all(security["rs"] is None for security in tw_report["securities"])
    assert us_report["status"] == "complete"


@pytest.mark.parametrize("close", [-1, True, "NaN", "Infinity"])
def test_negative_nonfinite_or_boolean_close_is_rejected(acquisition, close):
    directory, manifest, _ = acquisition()
    rewrite_raw(directory, manifest, 0, lambda payload: payload["data"][-1].update(close=close))
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


def test_unknown_ipo_with_252_sessions_is_not_a_short_history_stock(acquisition):
    directory, _, _ = acquisition(count=252)
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


def test_prices_on_dates_outside_declared_tw_calendar_are_rejected(acquisition):
    directory, manifest, _ = acquisition()
    rewrite_raw(directory, manifest, 10, lambda payload: payload["data"].pop(10))
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


def test_missing_qqq_final_row_blocks_only_us_market_instead_of_redefining_calendar(acquisition):
    directory, manifest, dates = acquisition()
    rewrite_raw(directory, manifest, 8, lambda payload: payload["data"].pop())
    imported = build_research_snapshot(directory)
    snapshot = parse_snapshot(imported.snapshot)
    us = next(market for market in snapshot.markets if market.market == "US")
    assert us.as_of.isoformat() == dates[-1]
    report = report_to_dict(screen(snapshot))
    tw_report = next(market for market in report["markets"] if market["market"] == "TW")
    us_report = next(market for market in report["markets"] if market["market"] == "US")
    assert tw_report["status"] == "complete"
    assert us_report["ranking_status"] == "blocked_incomplete"
    assert us_report["matched_symbols"] is None
    assert all(security["rs"] is None for security in us_report["securities"])


@pytest.mark.parametrize("field,value", [
    ("dataset", []), ("dataset", {}), ("symbol", []), ("symbol", {}),
])
def test_malformed_record_identifiers_return_safe_source_error(acquisition, field, value):
    directory, manifest, _ = acquisition()
    manifest["records"][0][field] = value
    save_manifest(directory, manifest)
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory)


@pytest.mark.parametrize("filters", [[], "abc"])
def test_nonobject_filters_return_safe_source_error(acquisition, filters):
    directory, _, _ = acquisition()
    with pytest.raises(DataSourceError):
        build_research_snapshot(directory, filters=filters)
