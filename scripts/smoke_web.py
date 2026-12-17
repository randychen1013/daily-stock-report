"""Exercise only the loopback demo app using private local test accounts."""

import argparse
from html.parser import HTMLParser
import http.cookiejar
import json
import os
from pathlib import Path
import stat
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPCookieProcessor, Request, build_opener


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.forms = []
        self.current = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "form":
            self.current = {"action": values.get("action", ""), "fields": {}}
            self.forms.append(self.current)
        elif tag == "input" and self.current is not None and values.get("name"):
            self.current["fields"][values["name"]] = values.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None

    def token(self, action=None):
        return next(
            form["fields"]["csrfmiddlewaretoken"]
            for form in self.forms
            if "csrfmiddlewaretoken" in form["fields"] and (action is None or form["action"] == action)
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--mode", choices=("demo", "bundle"), default="demo")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Use a valid loopback port")
    base = f"http://127.0.0.1:{args.port}"
    state = Path(os.environ.get("STOCK_REPORT_STATE_DIR", "data/local/web-development"))
    credentials = state / "local-test-accounts.json"
    if credentials.is_symlink() or not credentials.is_file() or stat.S_IMODE(credentials.stat().st_mode) & 0o077:
        raise RuntimeError("The local test credential file must be private and regular.")
    accounts = list(json.loads(credentials.read_text()).items())
    if len(accounts) != 2:
        raise RuntimeError("Two local test accounts are required.")

    class LocalRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if urlsplit(newurl).netloc != urlsplit(base).netloc or urlsplit(newurl).scheme != "http":
                raise RuntimeError("A nonlocal redirect was refused.")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    def session():
        return build_opener(LocalRedirect(), HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(client, path, fields=None, *, json_value=None, csrf_token=None, method=None):
        url = urljoin(base, path)
        if urlsplit(url).netloc != urlsplit(base).netloc or urlsplit(url).scheme != "http":
            raise RuntimeError("Nonlocal request refused.")
        headers = {"Referer": base + "/"}
        data = None if fields is None else urlencode(fields).encode()
        if json_value is not None:
            if fields is not None:
                raise RuntimeError("Choose form or JSON body.")
            headers["Content-Type"] = "application/json; charset=utf-8"
            data = json.dumps(json_value, ensure_ascii=False).encode("utf-8")
        if csrf_token is not None:
            headers["X-CSRFToken"] = csrf_token
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with client.open(req, timeout=15) as response:
                return response.status, response.geturl(), response.read().decode()
        except HTTPError as error:
            return error.code, url, error.read().decode()

    def login(client, account):
        code, _, text = request(client, "/login/")
        assert code == 200
        if os.environ.get("APP_BUILD_REF"):
            assert os.environ["APP_BUILD_REF"] in text
        code, landed_url, _ = request(
            client,
            "/login/",
            {"csrfmiddlewaretoken": Page(text).token(), "username": account[0], "password": account[1]},
        )
        assert code == 200 and "/screener/" in landed_url

    for _ in range(50):
        try:
            code, _, body = request(session(), "/healthz/")
        except URLError:
            time.sleep(0.2)
        else:
            if code != 200 or json.loads(body) != {"status": "ok"}:
                raise RuntimeError("The endpoint is not the expected smoke server.")
            break
    else:
        raise RuntimeError("The local smoke server did not become ready.")

    owner, friend = session(), session()
    login(owner, accounts[0])
    login(friend, accounts[1])

    assert request(owner, "/static/webapp/app.css")[0] == 200
    for module in ("chart.mjs", "chart-model.mjs", "chart-renderer.mjs", "screener.mjs", "watchlists.mjs"):
        with owner.open(base + "/static/webapp/" + module, timeout=15) as asset:
            assert asset.status == 200 and "javascript" in asset.headers["Content-Type"]

    code, _, chart = request(owner, "/charts/US/?symbol=US_S3")
    assert code == 200 and chart.count("<canvas") == 2
    code, _, chart_json = request(owner, "/charts/US/data/?symbol=US_S3")
    chart_data = json.loads(chart_json)
    assert code == 200 and chart_data["chart_version"] == "1" and chart_data["is_demo"] is True
    assert len(chart_data["sessions"]) == 253
    assert request(friend, "/charts/US/data/?symbol=US_S3")[0] == 200
    assert "/login/" in request(session(), "/charts/US/data/")[1]

    for client in (owner, friend):
        code, _, _ = request(client, "/screener/?market=TW")
        assert code == 200
        code, _, ver_json = request(client, "/screener/version/?market=TW")
        ver_payload = json.loads(ver_json)
        assert code == 200 and ver_payload["market"] == "TW" and ver_payload["source_id"]
        code, _, screener_json = request(client, "/screener/data/?market=TW")
        screener_payload = json.loads(screener_json)
        assert request(client, "/momentum/?market=TW")[0] == 200
        assert code == 200 and screener_payload["market"] == "TW" and screener_payload["stock_count"] > 0
        assert screener_payload["source_id"] == ver_payload["source_id"]
        assert {s["level"] for s in screener_payload["sectors"]} == {"major", "middle", "small"}
        assert "close_high_span" in screener_payload["stocks"][0]["indicators"]
        contraction = {"metric": "log_std", "recent": 5, "prior": 20, "gap": 0, "offset": 1, "min_pct": 30}
        query = urlencode(dict(contraction, market="TW", source_id=screener_payload["source_id"]))
        code, _, volatility_json = request(client, f"/screener/contraction/?{query}")
        volatility = json.loads(volatility_json)
        assert code == 200 and volatility["source_id"] == screener_payload["source_id"]
        assert volatility["prior_dates"][1] < volatility["recent_dates"][0]
        assert volatility["recent_dates"][1] < screener_payload["as_of"]
        for selection in (dict(contraction, metric="true_range"), dict(metric="width", days=5, offset=1, max_pct=5)):
            query = urlencode(dict(selection, market="TW", source_id=screener_payload["source_id"]))
            code, _, body = request(client, f"/screener/contraction/?{query}")
            evidence = json.loads(body)
            assert code == 200 and evidence["known_count"] > 0
            assert evidence["recent_dates"] == volatility["recent_dates"]
            assert evidence["source_id"] == screener_payload["source_id"]
        _, _, tw_chart_json = request(
            client,
            f"/charts/TW/data/?symbol={screener_payload['stocks'][0]['symbol']}&benchmark={screener_payload['benchmark']}",
        )
        tw_sessions = json.loads(tw_chart_json)["sessions"]
        rs_qs = urlencode({
            "market": "TW",
            "benchmark": screener_payload["benchmark"],
            "first": tw_sessions[-30],
            "second": tw_sessions[-1],
            "source_id": screener_payload["source_id"],
        })
        code, _, rs_json = request(client, f"/screener/rs-compare/?{rs_qs}")
        if args.mode == "bundle":
            assert code == 200 and json.loads(rs_json)["source_id"] == screener_payload["source_id"]
            stale_code, _, _ = request(
                client,
                f"/charts/TW/data/?symbol={screener_payload['stocks'][0]['symbol']}&source_id=stale-source-id",
            )
            assert stale_code == 409
        else:
            assert code == 503 and json.loads(rs_json)["error"] == "data_unavailable"
        for level in ("major", "middle", "small"):
            assert request(client, f"/sectors/?market=TW&level={level}")[0] == 200

    for protected in ("/", "/screener/", "/screener/version/", "/screener/data/", "/screener/lows/", "/screener/contraction/", "/screener/rs-compare/", "/momentum/", "/sectors/", "/watchlists/"):
        assert "/login/" in request(session(), protected)[1]
    assert request(session(), "/api/v1/screener/presets/?market=TW")[0] == 401
    assert request(session(), "/api/v1/watchlists/?market=TW")[0] == 401

    _, _, owner_screener = request(owner, "/screener/?market=TW")
    csrf_token = Page(owner_screener).token("/logout/")
    preset_cfg = {"high_days": 37, "contraction": contraction, "kind": "stock", "mode": "all", "lock_lower": True, "lower_symbol": screener_payload["benchmark"], "sort_by": "rs_gain_desc"}
    assert request(owner, "/api/v1/screener/presets/", json_value={"market": "TW", "name": "Smoke RS", "config": preset_cfg})[0] == 403
    code, _, created_preset_json = request(
        owner,
        "/api/v1/screener/presets/",
        json_value={"market": "ALL", "name": "Smoke RS", "config": preset_cfg, "is_default": True},
        csrf_token=csrf_token,
    )
    assert code == 201
    preset_id = json.loads(created_preset_json)["preset"]["id"]
    saved = json.loads(created_preset_json)["preset"]["config"]
    assert saved["high_days"] == 37 and saved["contraction"] == contraction
    assert len(json.loads(request(owner, "/api/v1/screener/presets/?market=US&include_shared=1")[2])["presets"]) == 1
    assert json.loads(request(friend, "/api/v1/screener/presets/?market=TW")[2])["presets"] == []
    assert request(friend, f"/api/v1/screener/presets/{preset_id}/")[0] == 403
    assert request(owner, "/api/v1/screener/presets/", json_value={"market": "TW", "name": "Missing Default", "config": preset_cfg}, csrf_token=csrf_token)[0] == 400
    assert request(owner, f"/api/v1/screener/presets/{preset_id}/", json_value={"name": "Smoke RS Updated", "config": preset_cfg, "is_default": True}, csrf_token=csrf_token, method="PATCH")[0] == 200
    assert request(owner, f"/api/v1/screener/presets/{preset_id}/", csrf_token=csrf_token, method="DELETE")[0] == 200

    assert request(owner, "/watchlists/?market=TW")[0] == 200
    assert request(owner, "/api/v1/watchlists/", json_value={"market": "TW", "name": "Smoke WL", "is_default": True})[0] == 403
    code, _, wl_json = request(owner, "/api/v1/watchlists/", json_value={"market": "TW", "name": "Smoke WL", "is_default": True}, csrf_token=csrf_token)
    assert code == 201
    wl_id = json.loads(wl_json)["watchlist"]["id"]
    assert request(friend, f"/api/v1/watchlists/{wl_id}/")[0] == 403
    assert request(owner, f"/api/v1/watchlists/{wl_id}/items/", json_value={"symbol": "2330", "note": "smoke"}, csrf_token=csrf_token)[0] == 201
    assert request(owner, f"/api/v1/watchlists/{wl_id}/items/2330/", csrf_token=csrf_token, method="DELETE")[0] == 200
    assert request(owner, f"/api/v1/watchlists/{wl_id}/", csrf_token=csrf_token, method="DELETE")[0] == 200

    for client in (owner, friend):
        _, _, page_text = request(client, "/screener/")
        assert request(client, "/logout/", {"csrfmiddlewaretoken": Page(page_text).token("/logout/")})[0] == 200

    result = {
        "status": "passed",
        "base_url": base,
        "source": "synthetic_bundle" if args.mode == "bundle" else "synthetic_demo",
        "checks": [
            "healthz", "login", "static_assets", "javascript_modules",
            "paired_chart_page", "authenticated_chart_data",
            "screener_version_and_sectors_pages", "screener_rs_compare_and_presets", "momentum_filters",
            "watchlists_page_and_api", "anonymous_access_denied", "logout",
        ],
    }
    (state / "http-smoke.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
