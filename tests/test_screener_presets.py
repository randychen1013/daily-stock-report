"""TDD tests for owner-private ScreenerPreset persistence, CSRF, and validation."""

from __future__ import annotations

import json
import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from daily_stock_report.webapp.models import ScreenerPreset


def _valid_config(market: str = "TW") -> dict:
    return {
        "kind": "stock",
        "mode": "all",
        "sector_id": "",
        "sort_by": "rs_gain_desc",
        "pr_scope": "",
        "exchange": "",
        "pr_min_operator": "gte",
        "dual": True,
        "lock_lower": True,
        "lower_symbol": "0050" if market == "TW" else "SPY",
        "scale_mode": "log",
        "show_volume": True,
        "bars": 126,
        "sub_mode": "benchmark",
        "filters": [
            {"key": "sma200_rising_1m", "op": "true"},
            {"key": "pct_above_52w_low", "op": "gte", "value": 25},
        ],
        "rs_compare": {
            "benchmark": "IX0001" if market == "TW" else "QQQ",
            "first": "2026-10-01",
            "second": "2026-11-16",
            "min_gain_pct": 5,
            "require_non_decline": True,
        },
    }


def _csrf_token(client: Client) -> str:
    from django.conf import settings as dj_settings

    resp = client.get("/screener/")
    assert resp.status_code == 200
    return client.cookies[dj_settings.CSRF_COOKIE_NAME].value


@pytest.mark.django_db
def test_screener_presets_api_requires_auth_csrf_and_enforces_owner_isolation():
    owner = get_user_model().objects.create_user("preset-owner", password="StrongPassword!123")
    other = get_user_model().objects.create_user("preset-other", password="StrongPassword!123")

    anon = Client()
    r_anon = anon.get("/api/v1/screener/presets/?market=TW")
    assert r_anon.status_code == 401 and r_anon.json()["error"]["code"] == "authentication_required"

    c_owner = Client(enforce_csrf_checks=True)
    c_owner.force_login(owner, backend="django.contrib.auth.backends.ModelBackend")
    token = _csrf_token(c_owner)

    payload = {"market": "TW", "name": "Minervini 趨勢模板", "config": _valid_config("TW"), "is_default": True}

    # Missing CSRF must reject 403
    r_nocsrf = c_owner.post("/api/v1/screener/presets/", data=json.dumps(payload), content_type="application/json")
    assert r_nocsrf.status_code == 403 and r_nocsrf.json()["error"]["code"] == "csrf_failed"

    # Non-JSON must reject 415
    r_ct = c_owner.post(
        "/api/v1/screener/presets/",
        data=json.dumps(payload),
        content_type="text/plain",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_ct.status_code == 415

    # Valid create succeeds
    r_create = c_owner.post(
        "/api/v1/screener/presets/",
        data=json.dumps(payload),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_create.status_code == 201, r_create.content
    preset = r_create.json()["preset"]
    preset_id = preset["id"]
    assert preset["name"] == "Minervini 趨勢模板"
    assert preset["market"] == "TW"
    assert preset["is_default"] is True
    assert preset["config"]["lock_lower"] is True

    # Another user cannot list, read, patch, or delete owner's preset
    c_other = Client(enforce_csrf_checks=True)
    c_other.force_login(other, backend="django.contrib.auth.backends.ModelBackend")
    other_token = _csrf_token(c_other)

    assert c_other.get("/api/v1/screener/presets/?market=TW").json()["presets"] == []
    assert c_other.get(f"/api/v1/screener/presets/{preset_id}/").status_code == 403
    assert (
        c_other.patch(
            f"/api/v1/screener/presets/{preset_id}/",
            data=json.dumps({"name": "hijack", "config": _valid_config("TW"), "is_default": False}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=other_token,
        ).status_code
        == 403
    )
    assert c_other.delete(f"/api/v1/screener/presets/{preset_id}/", HTTP_X_CSRFTOKEN=other_token).status_code == 403


@pytest.mark.django_db
def test_screener_presets_default_switching_validation_and_crud_lifecycle():
    owner = get_user_model().objects.create_user("preset-lifecycle", password="StrongPassword!123")
    c = Client(enforce_csrf_checks=True)
    c.force_login(owner, backend="django.contrib.auth.backends.ModelBackend")
    token = _csrf_token(c)

    # Create TW preset 1 (default) and TW preset 2 (later becomes default) + US preset (independent default)
    r1 = c.post(
        "/api/v1/screener/presets/",
        data=json.dumps({"market": "TW", "name": "組合A", "config": _valid_config("TW"), "is_default": True}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r1.status_code == 201
    p1_id = r1.json()["preset"]["id"]

    # Duplicate name in same market returns 409
    r_dup = c.post(
        "/api/v1/screener/presets/",
        data=json.dumps({"market": "TW", "name": "組合A", "config": _valid_config("TW"), "is_default": False}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_dup.status_code == 409

    r2 = c.post(
        "/api/v1/screener/presets/",
        data=json.dumps({"market": "TW", "name": "組合B", "config": _valid_config("TW"), "is_default": True}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r2.status_code == 201
    p2_id = r2.json()["preset"]["id"]

    r_us = c.post(
        "/api/v1/screener/presets/",
        data=json.dumps({"market": "US", "name": "組合A", "config": _valid_config("US"), "is_default": True}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_us.status_code == 201

    # TW default switched atomically to 組合B; US default unaffected
    tw_presets = c.get("/api/v1/screener/presets/?market=TW").json()["presets"]
    assert [p["name"] for p in tw_presets] == ["組合B", "組合A"]
    assert tw_presets[0]["is_default"] is True
    assert tw_presets[1]["is_default"] is False
    us_presets = c.get("/api/v1/screener/presets/?market=US").json()["presets"]
    assert len(us_presets) == 1 and us_presets[0]["is_default"] is True

    # Invalid configs rejected cleanly (400)
    bad_cases = [
        {"market": "JP", "name": "Bad", "config": _valid_config("TW"), "is_default": False},
        {"market": "TW", "name": "   ", "config": _valid_config("TW"), "is_default": False},
        {"market": "TW", "name": "Bad\nName", "config": _valid_config("TW"), "is_default": False},
        {"market": "TW", "name": "BadKey", "config": {**_valid_config("TW"), "evil": 1}, "is_default": False},
        {
            "market": "TW",
            "name": "BadOp",
            "config": {**_valid_config("TW"), "filters": [{"key": "eff_pr", "op": "exec", "value": 80}]},
            "is_default": False,
        },
        {
            "market": "TW",
            "name": "BadRS",
            "config": {
                **_valid_config("TW"),
                "rs_compare": {"benchmark": "IX0001", "first": "2026-11-16", "second": "2026-11-01"},
            },
            "is_default": False,
        },
    ]
    for bad in bad_cases:
        resp = c.post(
            "/api/v1/screener/presets/",
            data=json.dumps(bad),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        )
        assert resp.status_code == 400, (bad["name"], resp.content)

    # Update 組合A cleanly
    updated_cfg = _valid_config("TW")
    updated_cfg["scale_mode"] = "linear"
    r_patch = c.patch(
        f"/api/v1/screener/presets/{p1_id}/",
        data=json.dumps({"name": "組合A-線性", "config": updated_cfg, "is_default": True}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["preset"]["name"] == "組合A-線性"
    assert r_patch.json()["preset"]["config"]["scale_mode"] == "linear"
    assert ScreenerPreset.objects.get(pk=p2_id).is_default is False

    # Delete 組合B cleanly
    r_del = c.delete(f"/api/v1/screener/presets/{p2_id}/", HTTP_X_CSRFTOKEN=token)
    assert r_del.status_code == 200 and r_del.json()["deleted"] is True
    assert c.get(f"/api/v1/screener/presets/{p2_id}/").status_code == 404


@pytest.mark.django_db
def test_screener_presets_cross_market_shared_all_and_include_shared():
    owner = get_user_model().objects.create_user("shared-preset-owner", password="StrongPassword!123")
    c = Client(enforce_csrf_checks=True)
    c.force_login(owner, backend="django.contrib.auth.backends.ModelBackend")
    token = _csrf_token(c)

    r_tw = c.post(
        "/api/v1/screener/presets/",
        data=json.dumps({"market": "TW", "name": "台股專用", "config": _valid_config("TW"), "is_default": False}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_tw.status_code == 201

    r_all = c.post(
        "/api/v1/screener/presets/",
        data=json.dumps({"market": "ALL", "name": "台美共用精選", "config": _valid_config("TW"), "is_default": True}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_all.status_code == 201
    assert r_all.json()["preset"]["market"] == "ALL"

    # Without include_shared=1, TW listing preserves strict market=TW compatibility.
    strict_tw = c.get("/api/v1/screener/presets/?market=TW").json()["presets"]
    assert [p["name"] for p in strict_tw] == ["台股專用"]

    # With include_shared=1, both TW and US see the shared ALL preset cleanly.
    shared_tw = c.get("/api/v1/screener/presets/?market=TW&include_shared=1").json()["presets"]
    assert [p["name"] for p in shared_tw] == ["台美共用精選", "台股專用"]

    shared_us = c.get("/api/v1/screener/presets/?market=US&include_shared=1").json()["presets"]
    assert [p["name"] for p in shared_us] == ["台美共用精選"]

    # Creating a second ALL default clears the previous ALL default atomically.
    r_all2 = c.post(
        "/api/v1/screener/presets/",
        data=json.dumps({"market": "ALL", "name": "第二組共用", "config": _valid_config("US"), "is_default": True}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r_all2.status_code == 201
    only_all = c.get("/api/v1/screener/presets/?market=ALL").json()["presets"]
    assert [(p["name"], p["is_default"]) for p in only_all] == [("第二組共用", True), ("台美共用精選", False)]
