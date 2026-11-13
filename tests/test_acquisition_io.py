"""Synthetic checks for provider-bound private research acquisition IO."""

import base64
import hashlib
import json
import stat
import traceback
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest

from daily_stock_report.market_data.acquisition_io import (
    ProviderHTTPError,
    RawClient,
    cache_response,
    load_private,
    save_private_json,
    strict_json,
)


KEY = "fixture-provider-key"
PROVIDERS = [
    ("Massive", "https://api.massive.com", KEY, 12.5),
    ("Fugle", "https://api.fugle.tw", KEY, 1.1),
    ("FinMind", "https://api.finmindtrade.com", None, 12.5),
]


def client(destination, *, provider="Massive", key=KEY, transport=None, sleep=None):
    return RawClient(destination, key, transport or (lambda *_: b'{"rows": [1]}'),
                     sleep or (lambda _: None), lambda: 1000.0, provider=provider)


@pytest.mark.parametrize("provider,origin,key,interval", PROVIDERS)
def test_each_provider_uses_its_own_origin_auth_and_interval(tmp_path, provider, origin, key, interval):
    calls, pauses = [], []

    def transport(url, headers):
        calls.append((url, headers))
        return b'{"rows": [1]}'

    raw = client(tmp_path, provider=provider, key=key, transport=transport, sleep=pauses.append)
    assert raw.get(origin + "/resource") == b'{"rows": [1]}'
    raw.get(origin + "/resource?page=2")

    assert pauses == [interval]
    assert len(calls) == 2
    for url, headers in calls:
        assert KEY not in url
        assert headers.get("Authorization") == ("Bearer " + KEY if provider == "Massive" else None)
        assert headers.get("X-API-KEY") == (KEY if provider == "Fugle" else None)


@pytest.mark.parametrize("provider,origin,key,interval", PROVIDERS)
@pytest.mark.parametrize("replacement", [
    "http://{host}/resource", "https://{host}:443/resource", "https://user@{host}/resource",
    "https://user:pass@{host}/resource", "https://{host}.invalid/resource",
    "https://{host}/resource#fragment", "https://{host}/resource#", "/resource", "",
    "https://{host}/resource\n", "https://{host}/resource?bad=two words",
])
def test_invalid_urls_are_rejected_before_transport_rate_state_or_sleep(
    tmp_path, provider, origin, key, interval, replacement,
):
    raw = client(tmp_path, provider=provider, key=key,
                 transport=lambda *_: pytest.fail("untrusted URL reached transport"),
                 sleep=lambda _: pytest.fail("untrusted URL changed rate state"))
    url = replacement.format(host=origin.removeprefix("https://"))

    with pytest.raises(ValueError):
        raw.get(url)
    assert not (tmp_path / "rate.json").exists()


@pytest.mark.parametrize("provider,origin,key,interval", PROVIDERS)
def test_one_provider_cannot_send_requests_to_another_provider(tmp_path, provider, origin, key, interval):
    raw = client(tmp_path, provider=provider, key=key,
                 transport=lambda *_: pytest.fail("cross-provider URL reached transport"))

    for other_provider, other_origin, _, _ in PROVIDERS:
        if other_provider != provider:
            with pytest.raises(ValueError):
                raw.get(other_origin + "/resource")


@pytest.mark.parametrize("provider,origin,key,interval", PROVIDERS[:2])
def test_credentials_cannot_be_placed_in_request_urls(tmp_path, provider, origin, key, interval):
    raw = client(tmp_path, provider=provider, key=key,
                 transport=lambda *_: pytest.fail("credential appeared in request URL"))

    with pytest.raises(ValueError):
        raw.get(origin + "/resource?token=" + KEY)
    assert not (tmp_path / "rate.json").exists()


@pytest.mark.parametrize("provider,key", [
    ("Massive", None), ("Fugle", None), ("Massive", ""), ("Fugle", "bad\nkey"),
    ("Massive", True), ("Fugle", "x" * 1025), ("FinMind", KEY), ("FinMind", ""),
    ("unknown", KEY), (None, KEY),
])
def test_provider_and_credential_contract_is_checked_at_construction(tmp_path, provider, key):
    with pytest.raises(ValueError):
        client(tmp_path, provider=provider, key=key)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("provider,origin,key,interval", PROVIDERS)
def test_rate_resume_uses_only_the_matching_provider(tmp_path, provider, origin, key, interval):
    save_private_json(tmp_path / "rate.json", {"last_request": 1000.0, "provider": provider})
    pauses = []

    client(tmp_path, provider=provider, key=key, sleep=pauses.append).get(origin + "/resource")

    assert pauses == [interval]
    assert strict_json(load_private(tmp_path / "rate.json"))["provider"] == provider


@pytest.mark.parametrize("provider,key", [("Fugle", KEY), ("FinMind", None)])
def test_providerless_legacy_rate_state_is_not_reused_by_new_providers(tmp_path, provider, key):
    save_private_json(tmp_path / "rate.json", {"last_request": 1000.0})

    with pytest.raises(ValueError):
        client(tmp_path, provider=provider, key=key)


def test_massive_can_resume_providerless_legacy_rate_state(tmp_path):
    save_private_json(tmp_path / "rate.json", {"last_request": 1000.0})
    pauses = []

    client(tmp_path, sleep=pauses.append).get("https://api.massive.com/resource")

    assert pauses == [12.5]


@pytest.mark.parametrize("provider,key", [("Massive", KEY), ("FinMind", None)])
def test_rate_state_from_a_different_provider_is_rejected(tmp_path, provider, key):
    save_private_json(tmp_path / "rate.json", {"last_request": 1000.0, "provider": "Fugle"})

    with pytest.raises(ValueError):
        client(tmp_path, provider=provider, key=key)


@pytest.mark.parametrize("status", [301, 302, 307, 308, 400, 401, 403, 404, 422])
def test_nonretry_http_errors_expose_only_safe_status(tmp_path, status):
    calls = []

    def transport(url, headers):
        calls.append(url)
        raise HTTPError(url + "?upstream=private", status, "reason-" + KEY, None, None)

    with pytest.raises(ProviderHTTPError) as caught:
        client(tmp_path, transport=transport).get("https://api.massive.com/resource")

    assert isinstance(caught.value, ValueError)
    assert caught.value.status_code == status
    assert len(calls) == 1
    rendered = "".join(traceback.format_exception(caught.value))
    assert KEY not in rendered
    assert "upstream=private" not in rendered
    assert "reason-" not in rendered


def test_real_opener_rejects_redirects_without_forwarding_auth(tmp_path):
    raw = client(tmp_path)
    request = Request("https://api.massive.com/resource", headers={"Authorization": "Bearer " + KEY})
    redirect = next(handler for handler in raw.opener.handlers if hasattr(handler, "redirect_request"))

    assert redirect.redirect_request(request, None, 302, "Found", {}, "https://untrusted.invalid") is None


@pytest.mark.parametrize("provider,origin,key,interval", PROVIDERS[:2])
def test_reflected_provider_secret_is_not_cached(tmp_path, provider, origin, key, interval):
    raw = client(tmp_path, provider=provider, key=key,
                 transport=lambda *_: json.dumps({"echo": KEY}).encode())

    with pytest.raises(ValueError) as caught:
        cache_response(raw, "response.json", origin + "/resource", lambda _: None)

    assert KEY not in str(caught.value)
    assert not (tmp_path / "response.json").exists()


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_retryable_http_errors_are_bounded_and_keep_provider_spacing(tmp_path, status):
    calls, pauses = [], []

    def transport(url, headers):
        calls.append(url)
        raise HTTPError(url, status, KEY, None, None)

    with pytest.raises(ValueError) as caught:
        client(tmp_path, provider="Fugle", transport=transport, sleep=pauses.append).get(
            "https://api.fugle.tw/resource")

    assert len(calls) == 3
    assert pauses == ([60, 1.1, 60, 1.1, 60] if status == 429 else [1.1, 1.1])
    assert KEY not in str(caught.value)


def test_transport_failures_do_not_disclose_upstream_details(tmp_path):
    def transport(*_):
        raise URLError(KEY)

    with pytest.raises(ValueError) as caught:
        client(tmp_path, transport=transport).get("https://api.massive.com/resource")

    assert KEY not in "".join(traceback.format_exception(caught.value))


def test_public_cache_preserves_original_bytes_and_legacy_envelope(tmp_path):
    body = b'{ "rows": [1], "source": "fixture" }\n'
    raw = client(tmp_path, transport=lambda *_: body)
    url = "https://api.massive.com/resource"
    checked = []

    result = cache_response(raw, "response.json", url, lambda payload: checked.append(payload["rows"]))
    envelope = strict_json(load_private(tmp_path / "response.json"))

    assert result == {"rows": [1], "source": "fixture"}
    assert set(envelope) == {"request_url", "sha256", "retrieved_at", "raw_base64"}
    assert base64.b64decode(envelope["raw_base64"]) == body
    assert envelope["sha256"] == hashlib.sha256(body).hexdigest()
    assert envelope["request_url"] == url
    resumed = client(tmp_path, transport=lambda *_: pytest.fail("cache was not reused"))
    assert cache_response(resumed, "response.json", url, lambda payload: checked.append(payload["rows"])) == result
    assert checked == [[1], [1]]


def test_public_cache_rejects_tampering_without_overwriting(tmp_path):
    raw = client(tmp_path)
    url = "https://api.massive.com/resource"
    cache_response(raw, "response.json", url, lambda _: None)
    path = tmp_path / "response.json"
    envelope = strict_json(load_private(path))
    envelope["raw_base64"] = base64.b64encode(b'{"rows":[2]}').decode()
    save_private_json(path, envelope, replace=True)
    original = load_private(path)

    with pytest.raises(ValueError):
        cache_response(raw, "response.json", url, lambda _: None)
    assert load_private(path) == original


def test_public_private_file_helpers_are_private_and_do_not_overwrite(tmp_path):
    path = tmp_path / "evidence.json"
    save_private_json(path, {"b": 2, "a": 1})

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert load_private(path) == b'{"a": 1, "b": 2}\n'
    with pytest.raises(ValueError):
        save_private_json(path, {"a": 3})
    assert strict_json(load_private(path)) == {"a": 1, "b": 2}
    save_private_json(path, {"a": 3}, True)
    assert strict_json(load_private(path)) == {"a": 3}


@pytest.mark.parametrize("raw", [b'{"a": 1, "a": 2}', b'{"a": NaN}', b'{"a": Infinity}', b'not json'])
def test_strict_json_rejects_ambiguous_or_nonfinite_input(raw):
    with pytest.raises(ValueError):
        strict_json(raw)
