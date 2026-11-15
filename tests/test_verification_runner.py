"""Tests for daily verification screening runner (TW + US workbook and report)."""

from datetime import date, datetime, timezone
from fractions import Fraction
import json
from pathlib import Path
from dataclasses import replace

import openpyxl
import pytest

from daily_stock_report.models import Bar, Filters, Instrument, Market, PriceSeries, Session, Snapshot
from daily_stock_report.verification_runner import main as runner_main, run_daily_verification


def _make_sessions(start_year: int, start_month: int, start_day: int, count: int, close_hour_utc: int) -> tuple[Session, ...]:
    from datetime import timedelta

    cur = date(start_year, start_month, start_day)
    out: list[Session] = []
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(Session(cur, datetime(cur.year, cur.month, cur.day, close_hour_utc, 0, tzinfo=timezone.utc)))
        cur += timedelta(days=1)
    return tuple(out)


def test_combined_identity_changes_for_same_date_corrected_prices():
    from daily_stock_report.verification_runner import _combine_snapshots
    sessions=_make_sessions(2025,7,1,260,5)
    tw=_make_market('TW','IX0001',['2330'],sessions)
    us=_make_market('US','QQQ',['ABC'],sessions)
    def snap(market):
        return Snapshot('4','source',False,'split-adjusted-price-v1','ibd-custom-rs-v1',sessions[-1].closed_at,(market,))
    before=_combine_snapshots(snap(tw),snap(us))
    first=us.series[0]
    corrected=replace(first,bars=(*first.bars[:-1],replace(first.bars[-1],close=first.bars[-1].close+1)))
    after=_combine_snapshots(snap(tw),snap(replace(us,series=(corrected,*us.series[1:]))))
    assert before.snapshot_id!=after.snapshot_id
    assert before.markets[1].as_of==after.markets[1].as_of


def _make_market(
    market_code: str,
    benchmark: str,
    symbols: list[str],
    sessions: tuple[Session, ...],
    *,
    drop_last_for: str | None = None,
) -> Market:
    universe = [Instrument(benchmark, "index", None)]
    series = []
    bench_bars = tuple(Bar(s.date, Fraction(1000 + i), s.closed_at) for i, s in enumerate(sessions))
    series.append(PriceSeries(benchmark, "split-adjusted-price-v1", bench_bars))

    for idx, sym in enumerate(symbols):
        universe.append(Instrument(sym, "stock", None, history_start=sessions[0].date))
        bars = []
        for s_i, sess in enumerate(sessions):
            if sym == drop_last_for and s_i == len(sessions) - 1:
                continue
            # First stock climbs fastest to become PR leader + RS new high + MA aligned.
            slope = (len(symbols) - idx) * Fraction(1, 2) + Fraction(1, 5)
            close = Fraction(100) + slope * s_i
            bars.append(Bar(sess.date, close, sess.closed_at))
        series.append(PriceSeries(sym, "split-adjusted-price-v1", tuple(bars)))

    return Market(
        market=market_code,
        as_of=sessions[-1].date,
        calendar_id=f"{market_code.lower()}-cal",
        calendar_version="1",
        universe_id=f"{market_code.lower()}-univ",
        universe_version="1",
        sessions=sessions,
        universe=tuple(universe),
        series=tuple(series),
        benchmark=benchmark,
        filters=Filters(rs_threshold=None, rs_operator=">=", sma_enabled=False, rs_line_mode=None),
        cutoff=sessions[-1].closed_at,
        price_basis="split-adjusted-price-v1",
        rule_version="ibd-custom-rs-v1",
    )


def _write_tw_taxonomy_fixtures(tw_source: Path, tw_events: Path, tw_symbols: list[str]) -> None:
    tw_source.mkdir(parents=True, exist_ok=True)
    ic_pages = tw_events / "ic_pages"
    ic_pages.mkdir(parents=True, exist_ok=True)

    links = "\n".join(f'<a href="company_basic.php?stk_code={sym}">{sym}</a>' for sym in tw_symbols[:6])
    (ic_pages / "D000.html").write_text(
        f"""
        <html><head><title>產業價值鏈資訊平台 > 半導體產業鏈簡介</title></head><body>
        <div id="sc_link_D150"><span>&#9658;</span>&nbsp;記憶體IC&nbsp;(6家)</div>
        <table id="sc_company_D150"><tr><td>{links}</td></tr></table>
        </body></html>
        """,
        encoding="utf-8",
    )
    twse_rows = [{"公司代號": sym, "產業別": "24"} for sym in tw_symbols]
    (tw_source / "twse-companies.json").write_text(json.dumps(twse_rows), encoding="utf-8")
    (tw_source / "twse-companies.json").chmod(0o600)
    (tw_source / "tpex-companies.json").write_text("[]", encoding="utf-8")
    (tw_source / "tpex-companies.json").chmod(0o600)


def _write_us_details_fixtures(us_dir: Path, as_of: date, us_symbols: list[str]) -> None:
    import base64
    import hashlib

    us_dir.mkdir(parents=True, exist_ok=True)
    for sym in us_symbols[:6]:
        payload = {
            "status": "OK",
            "results": {
                "ticker": sym,
                "sic_code": "3674",
                "sic_description": "Semiconductors & Related Devices",
                "description": f"{sym} builds thermal cooling heat sinks and liquid cooling modules for AI servers.",
            },
        }
        raw = json.dumps(payload).encode("utf-8")
        digest = hashlib.sha256(sym.encode("utf-8")).hexdigest()
        rec = {
            "raw_base64": base64.b64encode(raw).decode("ascii"),
            "request_url": f"https://api.massive.com/v3/reference/tickers/{sym}?date={as_of.isoformat()}",
            "retrieved_at": "2026-11-14T00:00:00+00:00",
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
        (us_dir / f"details-{digest}.json").write_text(json.dumps(rec), encoding="utf-8")
        (us_dir / f"details-{digest}.json").chmod(0o600)


def test_run_daily_verification_outputs_xlsx_body_top5_sectors_and_dual_rs(tmp_path, monkeypatch):
    tw_symbols = [f"23{i:02d}" for i in range(1, 8)]
    us_symbols = [f"US{i}" for i in range(1, 8)]
    sessions = _make_sessions(2025, 7, 1, 265, 5)
    tw_market = _make_market("TW", "IX0001", tw_symbols, sessions)
    us_market = _make_market("US", "QQQ", us_symbols, sessions, drop_last_for="US7")

    tw_snap = Snapshot("4", "tw-snap-1", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (tw_market,))
    us_snap = Snapshot("4", "us-snap-1", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (us_market,))

    tw_source = tmp_path / "tw-source"
    tw_prices = tmp_path / "tw-prices"
    tw_prices.mkdir()
    tw_events = tmp_path / "tw-events"
    us_dir = tmp_path / "us-dir"
    out_dir = tmp_path / "outputs"

    _write_tw_taxonomy_fixtures(tw_source, tw_events, tw_symbols)
    _write_us_details_fixtures(us_dir, us_market.as_of, us_symbols)

    tw_meta = {"TW": {s: {"name": f"台廠{s}", "venue": "TSE", "notes": []} for s in tw_symbols}}
    us_meta = {"US": {s: {"name": f"US Corp {s}", "venue": "XNAS", "notes": []} for s in us_symbols}}

    monkeypatch.setattr(
        "daily_stock_report.verification_runner.load_tw_verification_snapshot",
        lambda *args, **kwargs: {"snapshot": tw_snap, "metadata": tw_meta, "quality": {"candidate_count": len(tw_symbols)}},
    )
    monkeypatch.setattr(
        "daily_stock_report.verification_runner.load_us_verification_snapshot",
        lambda *args, **kwargs: {"snapshot": us_snap, "metadata": us_meta, "quality": {"candidate_count": len(us_symbols)}},
    )

    result = run_daily_verification(
        tw_source_dir=tw_source,
        tw_prices_dir=tw_prices,
        tw_events_dir=tw_events,
        us_dir=us_dir,
        output_dir=out_dir,
    )

    xlsx_path = Path(result["xlsx_path"])
    body_path = Path(result["body_path"])
    summary_path = Path(result["summary_path"])
    web_bundle_path = Path(result["web_bundle_path"])
    assert xlsx_path.is_file()
    assert body_path.is_file()
    assert summary_path.is_file()
    assert web_bundle_path.is_file()

    wb = openpyxl.load_workbook(xlsx_path, data_only=False)
    assert wb.sheetnames == ["每日總覽＆前5強族群", "台股", "美股"]
    assert wb["台股"].max_row == 1 + len(tw_symbols)
    assert wb["美股"].max_row == 1 + len(us_symbols)

    body = body_path.read_text(encoding="utf-8")
    assert "台股" in body and "IX0001" in body
    assert "美股" in body and "QQQ" in body
    assert "記憶體" in body
    assert "散熱與熱管理" in body
    assert "RS Line" in body
    assert "樣本PR" in body or "正式PR" in body
    assert result["is_full_market_complete"] is False  # US dropped last price for US7


@pytest.mark.parametrize('verified', [True, False])
def test_runner_cli_invokes_gmail_delivery_when_requested(tmp_path, monkeypatch, capsys, verified):
    tw_symbols = [f"23{i:02d}" for i in range(1, 6)]
    us_symbols = [f"US{i}" for i in range(1, 6)]
    sessions = _make_sessions(2025, 7, 1, 260, 5)
    tw_market = _make_market("TW", "IX0001", tw_symbols, sessions)
    us_market = _make_market("US", "QQQ", us_symbols, sessions)

    tw_snap = Snapshot("4", "tw-snap-2", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (tw_market,))
    us_snap = Snapshot("4", "us-snap-2", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (us_market,))

    tw_source = tmp_path / "tw-source"
    tw_prices = tmp_path / "tw-prices"
    tw_prices.mkdir()
    tw_events = tmp_path / "tw-events"
    us_dir = tmp_path / "us-dir"
    out_dir = tmp_path / "outputs"

    _write_tw_taxonomy_fixtures(tw_source, tw_events, tw_symbols)
    _write_us_details_fixtures(us_dir, us_market.as_of, us_symbols)

    creds = tmp_path / "gmail.json"
    creds.write_text('{"sender_email":"a@b.com","recipient_email":"r@b.com","app_password":"secret"}', encoding="utf-8")

    monkeypatch.setattr(
        "daily_stock_report.verification_runner.load_tw_verification_snapshot",
        lambda *args, **kwargs: {"snapshot": tw_snap, "metadata": {"TW": {}}, "quality": {"full_market_verified": verified}},
    )
    monkeypatch.setattr(
        "daily_stock_report.verification_runner.load_us_verification_snapshot",
        lambda *args, **kwargs: {"snapshot": us_snap, "metadata": {"US": {}}, "quality": {"full_market_verified": verified}},
    )

    sent_calls = []

    def _fake_send(**kwargs):
        sent_calls.append(kwargs)
        receipt = {"status": "provider_accepted", "attachment_sha256": "deadbeef" * 8}
        Path(kwargs["receipt_path"]).write_text(json.dumps(receipt), encoding="utf-8")
        return receipt

    monkeypatch.setattr("daily_stock_report.verification_runner.send_gmail_report", _fake_send)

    code = runner_main(
        [
            "--tw-source-dir", str(tw_source),
            "--tw-prices-dir", str(tw_prices),
            "--tw-events-dir", str(tw_events),
            "--us-dir", str(us_dir),
            "--output-dir", str(out_dir),
            "--gmail-credentials", str(creds),
            "--send-gmail",
        ]
    )
    assert code == 0
    assert len(sent_calls) == 1
    assert sent_calls[0]["is_full_market_complete"] is verified
    assert (out_dir / "delivery-receipt.json").is_file()
    out_json = json.loads(capsys.readouterr().out)
    assert "delivery_receipt_path" in out_json
    assert "secret" not in json.dumps(out_json)


def test_runner_cli_end_to_end_delivers_via_gmail_oauth2(tmp_path, monkeypatch, capsys):
    from daily_stock_report.market_data.acquisition_io import save_private_json
    from daily_stock_report.notifications.gmail_oauth import GMAIL_API_SEND_URL, GMAIL_SEND_SCOPE, GOOGLE_TOKEN_URI

    tw_symbols = [f"23{i:02d}" for i in range(1, 6)]
    us_symbols = [f"US{i}" for i in range(1, 6)]
    sessions = _make_sessions(2025, 7, 1, 260, 5)
    tw_market = _make_market("TW", "IX0001", tw_symbols, sessions)
    us_market = _make_market("US", "QQQ", us_symbols, sessions, drop_last_for="US5")

    tw_snap = Snapshot("4", "tw-snap-oa", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (tw_market,))
    us_snap = Snapshot("4", "us-snap-oa", False, "split-adjusted-price-v1", "ibd-custom-rs-v1", sessions[-1].closed_at, (us_market,))

    tw_source = tmp_path / "tw-source"
    tw_prices = tmp_path / "tw-prices"
    tw_prices.mkdir()
    tw_events = tmp_path / "tw-events"
    us_dir = tmp_path / "us-dir"
    out_dir = tmp_path / "outputs"

    _write_tw_taxonomy_fixtures(tw_source, tw_events, tw_symbols)
    _write_us_details_fixtures(us_dir, us_market.as_of, us_symbols)

    creds = tmp_path / "gmail-oauth.json"
    save_private_json(
        creds,
        {
            "auth_mode": "gmail_api_oauth2",
            "sender_email": "me@gmail.com",
            "recipient_email": "me@gmail.com",
            "client_id": "123.apps.googleusercontent.com",
            "client_secret": "top-secret-client",
            "refresh_token": "1//top-secret-refresh",
            "token_uri": GOOGLE_TOKEN_URI,
            "scope": GMAIL_SEND_SCOPE,
        },
    )

    monkeypatch.setattr(
        "daily_stock_report.verification_runner.load_tw_verification_snapshot",
        lambda *args, **kwargs: {"snapshot": tw_snap, "metadata": {"TW": {}}, "quality": {}},
    )
    monkeypatch.setattr(
        "daily_stock_report.verification_runner.load_us_verification_snapshot",
        lambda *args, **kwargs: {"snapshot": us_snap, "metadata": {"US": {}}, "quality": {}},
    )

    sent_urls: list[str] = []

    def _mock_transport(url, method, headers, body_bytes):
        sent_urls.append(url)
        if url == GOOGLE_TOKEN_URI:
            return 200, json.dumps(
                {"access_token": "ya29.runner-tok", "scope": GMAIL_SEND_SCOPE, "token_type": "Bearer"}
            ).encode("utf-8")
        assert url == GMAIL_API_SEND_URL
        assert headers["Authorization"] == "Bearer ya29.runner-tok"
        return 200, json.dumps({"id": "msg-runner-1"}).encode("utf-8")

    monkeypatch.setattr("daily_stock_report.notifications.gmail_oauth._default_https_transport", _mock_transport)

    code = runner_main(
        [
            "--tw-source-dir", str(tw_source),
            "--tw-prices-dir", str(tw_prices),
            "--tw-events-dir", str(tw_events),
            "--us-dir", str(us_dir),
            "--output-dir", str(out_dir),
            "--gmail-credentials", str(creds),
            "--send-gmail",
        ]
    )
    assert code == 0
    assert sent_urls == [GOOGLE_TOKEN_URI, GMAIL_API_SEND_URL]
    receipt_text = (out_dir / "delivery-receipt.json").read_text(encoding="utf-8")
    receipt_obj = json.loads(receipt_text)
    assert receipt_obj["auth_mode"] == "gmail_api_oauth2"
    assert receipt_obj["oauth_scope"] == GMAIL_SEND_SCOPE
    assert receipt_obj["policy_status"] == "research_partial_sample"
    assert receipt_obj["provider_message_id"] == "msg-runner-1"
    assert "top-secret" not in receipt_text
    assert "ya29.runner-tok" not in receipt_text
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["delivery_status"] == "provider_accepted"
    assert "top-secret" not in json.dumps(out_json)


def test_runner_cli_preflight_validates_dirs_and_oauth_credentials(tmp_path, capsys):
    from daily_stock_report.market_data.acquisition_io import save_private_json
    from daily_stock_report.notifications.gmail_oauth import GMAIL_SEND_SCOPE, GOOGLE_TOKEN_URI

    tw_source = tmp_path / "tw-source"
    tw_prices = tmp_path / "tw-prices"
    us_dir = tmp_path / "us-dir"
    out_dir = tmp_path / "outputs"
    tw_source.mkdir()
    tw_prices.mkdir()
    us_dir.mkdir()

    creds = tmp_path / "gmail-oauth.json"
    save_private_json(
        creds,
        {
            "auth_mode": "gmail_api_oauth2",
            "sender_email": "me@gmail.com",
            "recipient_email": "me@gmail.com",
            "client_id": "123.apps.googleusercontent.com",
            "client_secret": "top-secret-client",
            "refresh_token": "1//top-secret-refresh",
            "token_uri": GOOGLE_TOKEN_URI,
            "scope": GMAIL_SEND_SCOPE,
        },
    )

    code = runner_main(
        [
            "--tw-source-dir", str(tw_source),
            "--tw-prices-dir", str(tw_prices),
            "--us-dir", str(us_dir),
            "--output-dir", str(out_dir),
            "--gmail-credentials", str(creds),
            "--send-gmail",
            "--preflight",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ready"
    assert payload["auth_mode"] == "gmail_api_oauth2"
    assert "top-secret" not in json.dumps(payload)

    # Missing directory or over-permissive credential file must fail preflight immediately.
    import os
    import pytest

    os.chmod(creds, 0o644)
    with pytest.raises(ValueError, match="private|unavailable"):
        runner_main(
            [
                "--tw-source-dir", str(tw_source),
                "--tw-prices-dir", str(tw_prices),
                "--us-dir", str(us_dir),
                "--output-dir", str(out_dir),
                "--gmail-credentials", str(creds),
                "--send-gmail",
                "--preflight",
            ]
        )
