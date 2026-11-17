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
from uuid import uuid4


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(); self.forms = []; self.current = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "form":
            self.current = {"action": values.get("action", ""), "fields": {}}
            self.forms.append(self.current)
        elif tag == "input" and self.current is not None and values.get("name"):
            self.current["fields"][values["name"]] = values.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form": self.current = None

    def token(self, action=None):
        return next(form["fields"]["csrfmiddlewaretoken"] for form in self.forms
                    if "csrfmiddlewaretoken" in form["fields"] and (action is None or form["action"] == action))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535: parser.error("Use a valid loopback port")
    base = f"http://127.0.0.1:{args.port}"
    state = Path(os.environ.get("STOCK_REPORT_STATE_DIR", "data/local/web-development"))
    credentials = state / "local-test-accounts.json"
    if credentials.is_symlink() or not credentials.is_file() or stat.S_IMODE(credentials.stat().st_mode) & 0o077:
        raise RuntimeError("The local test credential file must be private and regular.")
    accounts = list(json.loads(credentials.read_text()).items())
    if len(accounts) != 2: raise RuntimeError("Two local test accounts are required.")

    class LocalRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if urlsplit(newurl).netloc != urlsplit(base).netloc or urlsplit(newurl).scheme != "http":
                raise RuntimeError("A nonlocal redirect was refused.")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    def session(): return build_opener(LocalRedirect(), HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(client, path, fields=None, *, json_value=None, csrf_token=None, method=None):
        url = urljoin(base, path)
        if urlsplit(url).netloc != urlsplit(base).netloc or urlsplit(url).scheme != "http": raise RuntimeError("Nonlocal request refused.")
        headers = {"Referer": base + "/"}
        data = None if fields is None else urlencode(fields).encode()
        if json_value is not None:
            if fields is not None: raise RuntimeError("Choose form or JSON body.")
            headers['Content-Type'] = 'application/json; charset=utf-8'
            data = json.dumps(json_value, ensure_ascii=False).encode('utf-8')
        if csrf_token is not None:
            headers['X-CSRFToken'] = csrf_token
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with client.open(req, timeout=15) as response:
                return response.status, response.geturl(), response.read().decode()
        except HTTPError as error:
            return error.code, url, error.read().decode()

    def login(client, account):
        code, _, text = request(client, "/login/")
        assert code == 200 and "本機開發" in text and "合成示範資料" in text
        if os.environ.get("APP_BUILD_REF"):
            assert os.environ["APP_BUILD_REF"] in text
        code, _, text = request(client, "/login/", {"csrfmiddlewaretoken": Page(text).token(),
                                                    "username": account[0], "password": account[1]})
        assert code == 200 and "建立我的設定" in text

    for _ in range(50):
        try:
            code, _, text = request(session(), "/login/")
        except URLError:
            time.sleep(0.2)
        else:
            if code != 200 or "本機開發" not in text or "合成示範資料" not in text:
                raise RuntimeError("The endpoint is not the expected development demo.")
            break
    else:
        raise RuntimeError("The local smoke server did not become ready.")

    owner, friend = session(), session()
    login(owner, accounts[0])
    code, _, text = request(owner, "/strategies/new/")
    assert code == 200
    name = "本機HTTP驗證-" + uuid4().hex[:8]
    fields = {"csrfmiddlewaretoken": Page(text).token(""), "name": name, "expected_revision": "0"}
    for p, benchmark in (("tw_", "TW_INDEX"), ("us_", "US_INDEX")):
        fields.update({p + "benchmark": benchmark, p + "rs_threshold": "80", p + "rs_operator": ">",
                       p + "sma_enabled": "on", p + "rs_line_mode": ""})
    code, preview_url, text = request(owner, "/strategies/new/", fields)
    assert code == 200 and "/previews/" in preview_url and "RS評分" in text
    page = Page(text); action = next(form["action"] for form in page.forms if form["action"].endswith("/confirm/"))
    token = page.token(action)
    code, saved_url, text = request(owner, action, {"csrfmiddlewaretoken": token})
    assert code == 200 and name in text and "/strategies/" in saved_url
    assert request(owner, action, {"csrfmiddlewaretoken": token})[0] == 409
    login(friend, accounts[1])
    assert request(friend, saved_url)[0] == 200
    assert request(friend, saved_url + "edit/")[0] == 403
    assert request(friend, preview_url)[0] == 403
    code, _, detail = request(owner, saved_url)
    assert code == 200
    run_action = saved_url + "run/"
    run_fields = {"csrfmiddlewaretoken": Page(detail).token(urlsplit(run_action).path), "expected_revision": "1"}
    assert request(owner, run_action, {"expected_revision": "1"})[0] == 403
    code, run_url, run_text = request(owner, run_action, run_fields)
    assert code == 200 and "/runs/" in run_url and "執行日不是行情日期" in run_text
    code, repeated_url, _ = request(owner, run_action, run_fields)
    assert code == 200 and repeated_url == run_url
    assert request(owner, run_action, {**run_fields, "expected_revision": "2"})[0] == 409
    assert request(friend, run_url)[0] == 200
    assert request(friend, saved_url + "runs/")[0] == 200
    for client in (owner, friend):
        code, _, report_text = request(client, run_url + "notifications/")
        assert code == 200 and all(label in report_text for label in ("Gmail", "LINE", "Notion", "尚未投遞"))
        assert "每日頁面" in report_text and "篩選狀態" in report_text and report_text.count('<table>') == 2
    assert "/login/" in request(session(), run_url + "notifications/")[1]
    strategy_id = urlsplit(saved_url).path.strip('/').split('/')[-1]
    run_id = urlsplit(run_url).path.strip('/').split('/')[-1]
    for client in (owner, friend):
        code, _, identity = request(client, '/api/v1/session/')
        assert code == 200 and json.loads(identity)['api_version'] == '1'
        identity_value = json.loads(identity)
        assert identity_value['app']['environment'] == 'development' and identity_value['app']['source_label']
        if client is owner: owner_csrf = identity_value['csrf_token']
        else: friend_csrf = identity_value['csrf_token']
        code, _, api_strategy = request(client, f'/api/v1/strategies/{strategy_id}/')
        value = json.loads(api_strategy)
        assert code == 200 and value['strategy']['id'] == strategy_id and value['run_id'] == run_id
        assert value['strategy']['can_edit'] is (client is owner)
        assert request(client, '/api/v1/strategies/')[0] == 200
        assert request(client, f'/api/v1/strategies/{strategy_id}/runs/')[0] == 200
        code, _, api_run = request(client, f'/api/v1/runs/{run_id}/')
        assert code == 200 and json.loads(api_run)['settings_revision'] == 1
        code, _, api_report = request(client, f'/api/v1/runs/{run_id}/report/')
        assert code == 200 and name in json.loads(api_report)['text']
    json_body = {'name': name + '-JSON', 'config': value['strategy']['config']}
    code, _, csrf_error = request(owner, '/api/v1/strategy-previews/', json_value=json_body)
    assert code == 403 and json.loads(csrf_error)['error']['code'] == 'csrf_failed'
    code, _, preview_json = request(owner, '/api/v1/strategy-previews/', json_value=json_body, csrf_token=owner_csrf)
    assert code == 201
    json_preview_path = '/api/v1/previews/' + json.loads(preview_json)['preview']['id'] + '/'
    assert request(owner, json_preview_path)[0] == 200
    assert request(friend, json_preview_path)[0] == 403
    code, _, confirmation = request(owner, json_preview_path + 'confirm/', json_value={}, csrf_token=owner_csrf)
    assert code == 200
    json_strategy_id = json.loads(confirmation)['strategy']['id']
    assert request(owner, json_preview_path + 'confirm/', json_value={}, csrf_token=owner_csrf)[0] == 409
    edited_config = json.loads(json.dumps(json_body['config']))
    edited_config['markets']['US']['filters']['rs_threshold'] = 90
    code, _, edited_preview = request(owner, f'/api/v1/strategies/{json_strategy_id}/previews/',
        json_value={'name': json_body['name'], 'config': edited_config, 'expected_revision': 1}, csrf_token=owner_csrf)
    assert code == 201
    edited_path = '/api/v1/previews/' + json.loads(edited_preview)['preview']['id'] + '/confirm/'
    code, _, edited = request(owner, edited_path, json_value={}, csrf_token=owner_csrf)
    assert code == 200 and json.loads(edited)['strategy']['revision'] == 2
    json_run_path = f'/api/v1/strategies/{json_strategy_id}/run/'
    for expected_status, created in ((201, True), (200, False)):
        code, _, json_run = request(owner, json_run_path, json_value={'expected_revision': 2}, csrf_token=owner_csrf)
        assert code == expected_status and json.loads(json_run)['created'] is created
    assert request(friend, json_run_path, json_value={'expected_revision': 2}, csrf_token=friend_csrf)[0] == 403
    assert request(owner, json_run_path, json_value={'expected_revision': 1}, csrf_token=owner_csrf)[0] == 409
    code, _, unauthorized = request(session(), '/api/v1/session/')
    assert code == 401 and json.loads(unauthorized)['error']['code'] == 'authentication_required'
    _, _, friend_detail = request(friend, saved_url)
    assert request(friend, run_action, {"csrfmiddlewaretoken": Page(friend_detail).token("/logout/"),
                                      "expected_revision": "1"})[0] == 403
    assert "/login/" in request(session(), run_url)[1]
    assert request(owner, "/static/webapp/app.css")[0] == 200
    code, _, chart = request(owner, "/charts/US/?symbol=US_S3")
    assert code == 200 and chart.count('<canvas') == 2
    code, _, chart_json = request(owner, "/charts/US/data/?symbol=US_S3")
    chart_data = json.loads(chart_json)
    assert code == 200 and chart_data["chart_version"] == "1" and chart_data["is_demo"] is True
    assert len(chart_data["sessions"]) == 253
    assert request(friend, "/charts/US/data/?symbol=US_S3")[0] == 200
    assert "/login/" in request(session(), "/charts/US/data/")[1]
    for module in ("chart.mjs", "chart-model.mjs", "chart-renderer.mjs", "screener.mjs", "watchlists.mjs"):
        with owner.open(base + "/static/webapp/" + module, timeout=15) as asset:
            assert asset.status == 200 and "javascript" in asset.headers["Content-Type"]
    for client in (owner, friend):
        code, _, screener_html = request(client, "/screener/?market=TW")
        assert code == 200 and "screener-app" in screener_html and "upper-symbol" in screener_html
        assert "mobile-quick-nav" in screener_html and "rs-compare-first" in screener_html and "preset-select" in screener_html
        code, _, screener_json = request(client, "/screener/data/?market=TW")
        screener_payload = json.loads(screener_json)
        assert code == 200 and screener_payload["market"] == "TW" and screener_payload["stock_count"] > 0
        assert {s["level"] for s in screener_payload["sectors"]} == {"major", "middle", "small"}
        _, _, tw_chart_json = request(client, f"/charts/TW/data/?symbol={screener_payload['stocks'][0]['symbol']}&benchmark={screener_payload['benchmark']}")
        tw_sessions = json.loads(tw_chart_json)["sessions"]
        rs_qs = urlencode({
            "market": "TW",
            "benchmark": screener_payload["benchmark"],
            "first": tw_sessions[-30],
            "second": tw_sessions[-1],
            "source_id": screener_payload["source_id"],
        })
        code, _, rs_json = request(client, f"/screener/rs-compare/?{rs_qs}")
        rs_payload = json.loads(rs_json)
        assert code == 503 and rs_payload["error"] == "data_unavailable"
        for level in ("major", "middle", "small"):
            code, _, stats_html = request(client, f"/sectors/?market=TW&level={level}")
            assert code == 200 and "強勢族群觀察" in stats_html
    for protected in ("/screener/", "/screener/data/", "/screener/lows/", "/screener/rs-compare/", "/sectors/", "/watchlists/"):
        assert "/login/" in request(session(), protected)[1]
    assert request(session(), "/api/v1/screener/presets/?market=TW")[0] == 401
    assert request(session(), "/api/v1/watchlists/?market=TW")[0] == 401
    _, _, owner_screener = request(owner, "/screener/?market=TW")
    preset_token = Page(owner_screener).token("/logout/")
    preset_cfg = {"kind": "stock", "mode": "all", "lock_lower": True, "lower_symbol": screener_payload["benchmark"], "sort_by": "rs_gain_desc"}
    assert request(owner, "/api/v1/screener/presets/", json_value={"market": "TW", "name": "Smoke RS", "config": preset_cfg})[0] == 403
    code, _, created_preset_json = request(owner, "/api/v1/screener/presets/", json_value={"market": "ALL", "name": "Smoke RS", "config": preset_cfg, "is_default": True}, csrf_token=preset_token)
    assert code == 201
    preset_id = json.loads(created_preset_json)["preset"]["id"]
    assert len(json.loads(request(owner, "/api/v1/screener/presets/?market=US&include_shared=1")[2])["presets"]) == 1
    assert json.loads(request(friend, "/api/v1/screener/presets/?market=TW")[2])["presets"] == []
    assert request(friend, f"/api/v1/screener/presets/{preset_id}/")[0] == 403
    assert request(owner, "/api/v1/screener/presets/", json_value={"market": "TW", "name": "Missing Default", "config": preset_cfg}, csrf_token=preset_token)[0] == 400
    assert request(owner, f"/api/v1/screener/presets/{preset_id}/", json_value={"name": "Smoke RS Updated", "config": preset_cfg, "is_default": True}, csrf_token=preset_token, method="PATCH")[0] == 200
    assert request(owner, f"/api/v1/screener/presets/{preset_id}/", csrf_token=preset_token, method="DELETE")[0] == 200
    assert request(owner, "/watchlists/?market=TW")[0] == 200
    assert request(owner, "/api/v1/watchlists/", json_value={"market": "TW", "name": "Smoke WL", "is_default": True})[0] == 403
    code, _, wl_json = request(owner, "/api/v1/watchlists/", json_value={"market": "TW", "name": "Smoke WL", "is_default": True}, csrf_token=preset_token)
    assert code == 201
    wl_id = json.loads(wl_json)["watchlist"]["id"]
    assert request(friend, f"/api/v1/watchlists/{wl_id}/")[0] == 403
    assert request(owner, f"/api/v1/watchlists/{wl_id}/items/", json_value={"symbol": "2330", "note": "smoke"}, csrf_token=preset_token)[0] == 201
    assert request(owner, f"/api/v1/watchlists/{wl_id}/items/2330/", csrf_token=preset_token, method="DELETE")[0] == 200
    assert request(owner, f"/api/v1/watchlists/{wl_id}/", csrf_token=preset_token, method="DELETE")[0] == 200
    for client in (owner, friend):
        code, _, line_page = request(client, '/connections/line/')
        assert code == 200 and '我的 LINE 連結' in line_page and 'LINE 尚未設定' in line_page
        assert request(client, '/connections/line/requests/', {'kind': 'user'})[0] == 403
        fields = {'csrfmiddlewaretoken': Page(line_page).token('/logout/'), 'kind': 'user'}
        code, _, unavailable = request(client, '/connections/line/requests/', fields)
        assert code == 409 and 'LINE 尚未設定' in unavailable
        code, _, private_links = request(client, '/api/v1/line/connections/')
        link_data = json.loads(private_links)
        assert code == 200 and link_data['api_version'] == '1' and link_data['page_size'] == 25
        assert all(set(row) == {'id', 'kind', 'state', 'target_suffix', 'created_at', 'revoked_at'} for row in link_data['results'])
        code, _, no_token = request(client, '/api/v1/line/requests/', json_value={'kind': 'user'})
        assert code == 403 and json.loads(no_token)['error']['code'] == 'csrf_failed'
        code, _, disabled = request(client, '/api/v1/line/requests/', json_value={'kind': 'user'},
                                    csrf_token=fields['csrfmiddlewaretoken'])
        assert code == 409 and json.loads(disabled)['error']['code'] == 'line_not_configured'
    assert '/login/' in request(session(), '/connections/line/')[1]
    assert request(session(), '/api/v1/line/connections/')[0] == 401
    assert request(session(), '/integrations/line/webhook/')[0] == 405
    assert request(session(), '/integrations/line/webhook/', json_value={'events': []})[0] == 503
    for client in (owner, friend):
        _, _, page_text = request(client, "/")
        assert request(client, "/logout/", {"csrfmiddlewaretoken": Page(page_text).token("/logout/")})[0] == 200
    result = {"status": "passed", "base_url": base, "strategy_path": urlsplit(saved_url).path,
              "source": "synthetic_demo", "checks": ["login", "csrf", "preview", "confirm", "replay_409",
              "cross_member_read_200", "cross_member_write_403", "private_draft_403", "static_asset",
              "paired_chart_page", "authenticated_chart_data", "javascript_modules", "logout"]}
    result["checks"].extend(["owner_refresh", "refresh_csrf", "same_day_reuse", "stale_run_409",
                             "member_history_read", "foreign_refresh_403", "anonymous_run_redirect",
                             "three_channel_report_preview", "member_report_read", "anonymous_report_redirect",
                             "member_read_api_v1", "api_owner_flags", "api_json_401",
                             "api_json_csrf", "api_preview_confirm_update", "api_private_preview",
                             "api_run_reuse", "api_foreign_run_403", "api_build_metadata",
                             "private_line_page", "line_form_csrf", "line_channel_disabled",
                             "anonymous_line_redirect", "line_callback_disabled_503",
                             "private_line_api_v1", "line_api_csrf", "line_api_disabled_409",
                             "screener_and_sectors_pages", "screener_rs_compare_and_presets", "watchlists_page_and_api"])
    (state / "http-smoke.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
