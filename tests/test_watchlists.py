"""TDD tests for owner-private Watchlist & WatchlistItem persistence, CSRF, isolation, and page."""

from __future__ import annotations

import json
import pytest
from django.contrib.auth import get_user_model
from django.test import Client


def _csrf_token(client: Client) -> str:
    from django.conf import settings as dj_settings

    resp = client.get("/watchlists/")
    assert resp.status_code == 200
    return client.cookies[dj_settings.CSRF_COOKIE_NAME].value


@pytest.mark.django_db
def test_watchlists_api_requires_auth_csrf_and_enforces_owner_isolation():
    owner = get_user_model().objects.create_user("wl-owner", password="StrongPassword!123")
    other = get_user_model().objects.create_user("wl-other", password="StrongPassword!123")

    anon = Client()
    assert anon.get("/watchlists/").status_code == 302
    r_anon = anon.get("/api/v1/watchlists/?market=TW")
    assert r_anon.status_code == 401 and r_anon.json()["error"]["code"] == "authentication_required"

    c_owner = Client(enforce_csrf_checks=True)
    c_owner.force_login(owner, backend="django.contrib.auth.backends.ModelBackend")
    token = _csrf_token(c_owner)

    payload = {"market": "TW", "name": "我的自選", "is_default": True}
    r_nocsrf = c_owner.post("/api/v1/watchlists/", data=json.dumps(payload), content_type="application/json")
    assert r_nocsrf.status_code == 403 and r_nocsrf.json()["error"]["code"] == "csrf_failed"

    r_ct = c_owner.post(
        "/api/v1/watchlists/",
        data=json.dumps(payload),
        content_type="text/plain",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_ct.status_code == 415

    r_create = c_owner.post(
        "/api/v1/watchlists/",
        data=json.dumps(payload),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_create.status_code == 201, r_create.content
    wl = r_create.json()["watchlist"]
    wl_id = wl["id"]
    assert wl["name"] == "我的自選" and wl["is_default"] is True and wl["items"] == []

    # Add item to owner's watchlist
    r_item = c_owner.post(
        f"/api/v1/watchlists/{wl_id}/items/",
        data=json.dumps({"symbol": "2330", "note": "突破前高"}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_item.status_code == 201 and r_item.json()["created"] is True

    # Other user sees empty lists and receives 403 on all operations targeting owner's watchlist
    c_other = Client(enforce_csrf_checks=True)
    c_other.force_login(other, backend="django.contrib.auth.backends.ModelBackend")
    other_token = _csrf_token(c_other)

    assert c_other.get("/api/v1/watchlists/?market=TW").json()["watchlists"] == []
    assert c_other.get(f"/api/v1/watchlists/{wl_id}/").status_code == 403
    assert (
        c_other.patch(
            f"/api/v1/watchlists/{wl_id}/",
            data=json.dumps({"name": "Hijack", "is_default": False}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=other_token,
        ).status_code
        == 403
    )
    assert (
        c_other.post(
            f"/api/v1/watchlists/{wl_id}/items/",
            data=json.dumps({"symbol": "2454", "note": ""}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=other_token,
        ).status_code
        == 403
    )
    assert c_other.delete(f"/api/v1/watchlists/{wl_id}/items/2330/", HTTP_X_CSRFTOKEN=other_token).status_code == 403
    assert c_other.delete(f"/api/v1/watchlists/{wl_id}/", HTTP_X_CSRFTOKEN=other_token).status_code == 403


@pytest.mark.django_db
def test_watchlist_crud_upsert_dot_symbol_validation_and_cascade_delete():
    from daily_stock_report.webapp.models import Watchlist, WatchlistItem

    user = get_user_model().objects.create_user("wl-crud", password="StrongPassword!123")
    c = Client(enforce_csrf_checks=True)
    c.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    token = _csrf_token(c)

    r_tw1 = c.post(
        "/api/v1/watchlists/",
        data=json.dumps({"market": "TW", "name": "精選一", "is_default": True}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_tw1.status_code == 201
    tw1_id = r_tw1.json()["watchlist"]["id"]

    # Duplicate name rejected 409 with human-readable error message
    r_dup = c.post(
        "/api/v1/watchlists/",
        data=json.dumps({"market": "TW", "name": "精選一", "is_default": False}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["error"]["code"] == "duplicate_watchlist_name"
    assert r_dup.json()["error"].get("message")

    r_tw2 = c.post(
        "/api/v1/watchlists/",
        data=json.dumps({"market": "TW", "name": "觀察二", "is_default": True}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_tw2.status_code == 201
    tw2_id = r_tw2.json()["watchlist"]["id"]
    assert Watchlist.objects.get(pk=tw1_id).is_default is False
    assert Watchlist.objects.get(pk=tw2_id).is_default is True

    # US watchlist with BRK.B (lowercase normalized, dot handled in URL DELETE)
    r_us = c.post(
        "/api/v1/watchlists/",
        data=json.dumps({"market": "US", "name": "美股精選", "is_default": True}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_us.status_code == 201
    us_id = r_us.json()["watchlist"]["id"]

    r_add = c.post(
        f"/api/v1/watchlists/{us_id}/items/",
        data=json.dumps({"symbol": " brk.b ", "note": "保險防禦"}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_add.status_code == 201 and r_add.json()["item"]["symbol"] == "BRK.B"

    dup = c.post(
        f"/api/v1/watchlists/{us_id}/items/",
        data={"symbol": "BRK.B", "note": ""}, content_type="application/json", HTTP_X_CSRFTOKEN=token,
    )
    assert dup.status_code == 200 and dup.json()["item"]["note"] == "保險防禦"
    r_upd = c.patch(
        f"/api/v1/watchlists/{us_id}/items/BRK.B/",
        data=json.dumps({"note": ""}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["item"]["note"] == ""
    assert WatchlistItem.objects.filter(watchlist_id=us_id).count() == 1

    # Validation checks reject dangerous / malformed inputs
    for bad_sym in ("", "   ", "=SUM(A1)", "../etc", "2330;drop", "x" * 40):
        resp = c.post(
            f"/api/v1/watchlists/{tw2_id}/items/",
            data=json.dumps({"symbol": bad_sym, "note": ""}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        )
        assert resp.status_code == 400, (bad_sym, resp.content)

    assert (
        c.post(
            f"/api/v1/watchlists/{tw2_id}/items/",
            data=json.dumps({"symbol": "2330", "note": "\x00bad"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        ).status_code
        == 400
    )

    # Delete dot-containing symbol cleanly; second delete yields 404
    assert c.delete(f"/api/v1/watchlists/{us_id}/items/BRK.B/", HTTP_X_CSRFTOKEN=token).status_code == 200
    assert c.delete(f"/api/v1/watchlists/{us_id}/items/BRK.B/", HTTP_X_CSRFTOKEN=token).status_code == 404

    # Deleting default TW2 promotes TW1 to default atomically
    assert (
        c.post(
            f"/api/v1/watchlists/{tw2_id}/items/",
            data=json.dumps({"symbol": "2454", "note": ""}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        ).status_code
        == 201
    )
    assert c.delete(f"/api/v1/watchlists/{tw2_id}/", HTTP_X_CSRFTOKEN=token).status_code == 200
    assert WatchlistItem.objects.filter(watchlist_id=tw2_id).count() == 0
    assert Watchlist.objects.get(pk=tw1_id).is_default is True


@pytest.mark.django_db
def test_watchlist_csv_export_enforces_auth_isolation_and_renders_utf8_bom_with_formula_guard(monkeypatch):
    import csv
    import io
    from uuid import uuid4
    from daily_stock_report.market_data import DataSourceError

    owner = get_user_model().objects.create_user("wl-csv-owner", password="StrongPassword!123")
    other = get_user_model().objects.create_user("wl-csv-other", password="StrongPassword!123")

    c_owner = Client(enforce_csrf_checks=True)
    c_owner.force_login(owner, backend="django.contrib.auth.backends.ModelBackend")
    token = _csrf_token(c_owner)

    r_wl = c_owner.post(
        "/api/v1/watchlists/",
        data=json.dumps({"market": "TW", "name": "AI 強勢追蹤", "is_default": True}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_wl.status_code == 201
    wl_id = r_wl.json()["watchlist"]["id"]

    # Add known demo stock (TW_S3) with formula-like note and an unlisted/unknown symbol (9999)
    assert (
        c_owner.post(
            f"/api/v1/watchlists/{wl_id}/items/",
            data=json.dumps({"symbol": "TW_S3", "note": "=CMD|' /C calc'!A0 突破前高"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        ).status_code
        == 201
    )
    assert (
        c_owner.post(
            f"/api/v1/watchlists/{wl_id}/items/",
            data=json.dumps({"symbol": "9999", "note": "  +待上市觀察"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        ).status_code
        == 201
    )

    # 1. Anonymous requests rejected with 401
    anon = Client()
    assert anon.get(f"/api/v1/watchlists/{wl_id}/csv/").status_code == 401
    assert anon.get("/api/v1/watchlists/csv/?market=TW").status_code == 401

    # 2. Other authenticated user receives 403 on detail CSV and empty rows on collection CSV
    c_other = Client(enforce_csrf_checks=True)
    c_other.force_login(other, backend="django.contrib.auth.backends.ModelBackend")
    assert c_other.get(f"/api/v1/watchlists/{wl_id}/csv/").status_code == 403
    r_other_all = c_other.get("/api/v1/watchlists/csv/?market=TW")
    assert r_other_all.status_code == 200
    other_rows = list(csv.reader(io.StringIO(r_other_all.content.decode("utf-8-sig"))))
    assert len(other_rows) == 1  # Header row only

    # 3. Unknown watchlist UUID returns 404; non-GET returns 405; invalid market returns 400
    assert c_owner.get(f"/api/v1/watchlists/{uuid4()}/csv/").status_code == 404
    assert c_owner.post(f"/api/v1/watchlists/{wl_id}/csv/", HTTP_X_CSRFTOKEN=token).status_code == 405
    assert c_owner.get("/api/v1/watchlists/csv/?market=JP").status_code == 400

    # 4. Detail CSV export includes UTF-8 BOM, snapshot metrics for TW_S3, blank snapshot cols for 9999, and formula guard
    r_csv = c_owner.get(f"/api/v1/watchlists/{wl_id}/csv/")
    assert r_csv.status_code == 200
    assert r_csv["Content-Type"].startswith("text/csv")
    assert "charset=utf-8" in r_csv["Content-Type"].lower()
    assert r_csv["Cache-Control"] == "private, no-store"
    assert "attachment;" in r_csv["Content-Disposition"]
    assert "filename*=UTF-8''" in r_csv["Content-Disposition"]
    assert r_csv.content.startswith(b"\xef\xbb\xbf")

    rows = list(csv.reader(io.StringIO(r_csv.content.decode("utf-8-sig"))))
    headers = rows[0]
    assert headers[:8] == ["市場", "自選清單", "股票代碼", "名稱", "交易所", "類型", "細粒度族群", "行情日期"]
    assert "收盤價" in headers and "當日漲跌幅(%)" in headers and "有效PR" in headers and "備註" in headers
    assert len(rows) == 3

    by_symbol = {row[2]: dict(zip(headers, row, strict=True)) for row in rows[1:]}
    assert set(by_symbol) == {"TW_S3", "9999"}
    row_known = by_symbol["TW_S3"]
    assert row_known["市場"] == "TW"
    assert row_known["自選清單"] == "AI 強勢追蹤"
    assert row_known["名稱"] == "TW_S3"
    assert row_known["收盤價"] != ""
    assert row_known["行情日期"] == "2026-11-11"
    assert row_known["均線多頭排列"] in ("是", "否")
    # Formula injection must be neutralized with leading single quote
    assert row_known["備註"].startswith("'=CMD|")

    row_9999 = by_symbol["9999"]
    assert row_9999["名稱"] == ""
    assert row_9999["收盤價"] == ""
    assert row_9999["有效PR"] == ""
    assert row_9999["備註"].startswith("'+待上市觀察")

    from daily_stock_report.webapp.watchlists import sanitize_csv_text_cell

    assert sanitize_csv_text_cell("  =1+1") == "'  =1+1"
    assert sanitize_csv_text_cell("-cmd") == "'-cmd"
    assert sanitize_csv_text_cell("@SUM(A1)") == "'@SUM(A1)"
    assert sanitize_csv_text_cell("正常備註") == "正常備註"

    # 5. Collection CSV endpoint exports all watchlists for the market
    r_mkt_csv = c_owner.get("/api/v1/watchlists/csv/?market=TW")
    assert r_mkt_csv.status_code == 200
    mkt_rows = list(csv.reader(io.StringIO(r_mkt_csv.content.decode("utf-8-sig"))))
    assert len(mkt_rows) == 3

    # 6. Graceful fallback when snapshot data source raises DataSourceError
    def _broken_overview(_market: str):
        raise DataSourceError("data_unavailable", "Bundle unavailable")

    monkeypatch.setattr("daily_stock_report.webapp.watchlists.load_screener_overview_for_web", _broken_overview)
    r_degraded = c_owner.get(f"/api/v1/watchlists/{wl_id}/csv/")
    assert r_degraded.status_code == 200
    deg_rows = list(csv.reader(io.StringIO(r_degraded.content.decode("utf-8-sig"))))
    assert len(deg_rows) == 3
    deg_known = {row[2]: dict(zip(deg_rows[0], row, strict=True)) for row in deg_rows[1:]}["TW_S3"]
    assert deg_known["股票代碼"] == "TW_S3"
    assert deg_known["收盤價"] == ""
    assert deg_known["備註"].startswith("'=CMD|")

    # 7. UI pages render CSV export buttons in both /watchlists/ and /screener/
    html_wl = c_owner.get("/watchlists/?market=TW").content.decode("utf-8")
    assert 'id="wl-page-export-btn"' in html_wl
    html_sc = c_owner.get("/screener/?market=TW").content.decode("utf-8")
    assert 'id="screener-wl-export"' in html_sc
