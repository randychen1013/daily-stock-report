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

    # Upsert note returns 200 and updates note without duplicate row
    r_upd = c.post(
        f"/api/v1/watchlists/{us_id}/items/",
        data=json.dumps({"symbol": "BRK.B", "note": "長期觀察名單"}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_upd.status_code == 200 and r_upd.json()["created"] is False
    assert r_upd.json()["item"]["note"] == "長期觀察名單"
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
