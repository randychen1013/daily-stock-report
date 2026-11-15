"""Tests for Gmail API OAuth 2.0 (gmail.send minimal scope) setup and delivery."""

import base64
from datetime import datetime, timezone
from email import message_from_bytes
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.notifications.gmail_delivery import (
    load_delivery_credentials,
    load_gmail_credentials,
    main as gmail_main,
    send_gmail_report,
)
from daily_stock_report.notifications.gmail_oauth import (
    GMAIL_API_SEND_URL,
    GMAIL_SEND_SCOPE,
    GOOGLE_TOKEN_URI,
    GmailOAuthCredentials,
    OAuthClientConfig,
    build_authorization_url,
    exchange_authorization_code,
    generate_pkce_pair,
    load_gmail_oauth_credentials,
    load_oauth_client_config,
    main as oauth_main,
    parse_authorization_response,
    refresh_access_token,
    run_oauth_setup,
    validate_gmail_send_scope,
)


def _write_oauth_client(path: Path, *, installed: bool = True, **overrides) -> Path:
    body = {
        "client_id": "123456.apps.googleusercontent.com",
        "client_secret": "client-secret-xyz",
        "token_uri": GOOGLE_TOKEN_URI,
        "redirect_uris": ["http://localhost"],
    }
    body.update(overrides)
    payload = {"installed": body} if installed else body
    save_private_json(path, payload, replace=True)
    return path


def _write_oauth_creds(path: Path, **overrides) -> Path:
    creds = {
        "auth_mode": "gmail_api_oauth2",
        "sender_email": "sender@example.com",
        "recipient_email": "recipient@example.com",
        "client_id": "123456.apps.googleusercontent.com",
        "client_secret": "client-secret-xyz",
        "refresh_token": "1//refresh-token-secret",
        "token_uri": GOOGLE_TOKEN_URI,
        "scope": GMAIL_SEND_SCOPE,
    }
    creds.update(overrides)
    save_private_json(path, creds, replace=True)
    return path


def test_load_oauth_client_config_enforces_0600_pinned_token_uri_and_redaction(tmp_path):
    client_path = _write_oauth_client(tmp_path / "client.json")
    cfg = load_oauth_client_config(client_path)
    assert isinstance(cfg, OAuthClientConfig)
    assert cfg.client_id == "123456.apps.googleusercontent.com"
    assert cfg.token_uri == GOOGLE_TOKEN_URI
    assert "client-secret-xyz" not in repr(cfg)

    os.chmod(client_path, 0o644)
    with pytest.raises(ValueError, match="private|unavailable"):
        load_oauth_client_config(client_path)

    bad_uri = _write_oauth_client(tmp_path / "bad_uri.json", token_uri="https://evil.example/token")
    with pytest.raises(ValueError, match="token_uri"):
        load_oauth_client_config(bad_uri)


def test_validate_gmail_send_scope_rejects_broader_permissions():
    assert validate_gmail_send_scope(GMAIL_SEND_SCOPE) == GMAIL_SEND_SCOPE
    for bad in (
        "",
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://mail.google.com/",
        f"{GMAIL_SEND_SCOPE} https://www.googleapis.com/auth/gmail.readonly",
    ):
        with pytest.raises(ValueError, match="scope"):
            validate_gmail_send_scope(bad)


def test_build_authorization_url_uses_pkce_state_and_minimal_scope(tmp_path):
    cfg = load_oauth_client_config(_write_oauth_client(tmp_path / "client.json"))
    verifier, challenge = generate_pkce_pair()
    expected_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert challenge == expected_challenge

    url = build_authorization_url(
        cfg,
        redirect_uri="http://127.0.0.1:41234/callback",
        state="state-token-12345",
        code_challenge=challenge,
        login_hint="sender@example.com",
    )
    parsed = urlsplit(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "accounts.google.com"
    qs = parse_qs(parsed.query)
    assert qs["scope"] == [GMAIL_SEND_SCOPE]
    assert qs["access_type"] == ["offline"]
    assert qs["prompt"] == ["consent"]
    assert qs["include_granted_scopes"] == ["false"]
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["state"] == ["state-token-12345"]

    with pytest.raises(ValueError, match="redirect_uri"):
        build_authorization_url(
            cfg,
            redirect_uri="http://evil.example/callback",
            state="state-token-12345",
            code_challenge=challenge,
        )


def test_parse_authorization_response_checks_state_and_error():
    code = parse_authorization_response(
        "http://127.0.0.1:41234/callback?state=good-state&code=4/0A-secret-code&scope=https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fgmail.send",
        expected_state="good-state",
    )
    assert code == "4/0A-secret-code"

    with pytest.raises(ValueError, match="state"):
        parse_authorization_response(
            "http://127.0.0.1:41234/callback?state=wrong&code=abc",
            expected_state="good-state",
        )

    with pytest.raises(ValueError, match="access_denied|authorization"):
        parse_authorization_response(
            "http://127.0.0.1:41234/callback?state=good-state&error=access_denied",
            expected_state="good-state",
        )


def test_exchange_and_refresh_enforce_scope_and_redact_secrets(tmp_path):
    cfg = load_oauth_client_config(_write_oauth_client(tmp_path / "client.json"))
    recorded: list[tuple[str, str, dict[str, str], bytes | None]] = []

    def _ok_exchange(url: str, method: str, headers: dict[str, str], body: bytes | None):
        recorded.append((url, method, dict(headers), body))
        payload = {
            "access_token": "ya29.short-lived",
            "expires_in": 3599,
            "refresh_token": "1//new-refresh-token",
            "scope": GMAIL_SEND_SCOPE,
            "token_type": "Bearer",
        }
        return 200, json.dumps(payload).encode("utf-8")

    token_bundle = exchange_authorization_code(
        cfg,
        code="4/0A-auth-code",
        redirect_uri="http://127.0.0.1:41234/callback",
        code_verifier="verifier-xyz",
        transport=_ok_exchange,
    )
    assert token_bundle["refresh_token"] == "1//new-refresh-token"
    assert recorded[0][0] == GOOGLE_TOKEN_URI
    form = parse_qs(recorded[0][3].decode("utf-8"))
    assert form["grant_type"] == ["authorization_code"]
    assert form["code_verifier"] == ["verifier-xyz"]

    # Over-broad returned scope must fail cleanly.
    def _broad_scope(url, method, headers, body):
        return 200, json.dumps(
            {
                "access_token": "ya29.bad",
                "refresh_token": "1//bad",
                "scope": f"{GMAIL_SEND_SCOPE} https://www.googleapis.com/auth/gmail.readonly",
            }
        ).encode("utf-8")

    with pytest.raises(ValueError, match="scope"):
        exchange_authorization_code(
            cfg,
            code="4/0A-auth-code",
            redirect_uri="http://127.0.0.1:41234/callback",
            code_verifier="verifier-xyz",
            transport=_broad_scope,
        )

    # Refresh token redacts secrets on upstream error.
    creds = load_gmail_oauth_credentials(_write_oauth_creds(tmp_path / "oauth.json"))
    assert isinstance(creds, GmailOAuthCredentials)
    assert "client-secret-xyz" not in repr(creds)
    assert "1//refresh-token-secret" not in repr(creds)

    def _failing_refresh(url, method, headers, body):
        return 401, json.dumps({"error": "invalid_grant", "detail": "1//refresh-token-secret"}).encode("utf-8")

    with pytest.raises(ValueError, match="OAuth") as exc:
        refresh_access_token(creds, transport=_failing_refresh)
    assert "refresh-token-secret" not in str(exc.value)
    assert "client-secret-xyz" not in str(exc.value)


def test_load_delivery_credentials_disambiguates_smtp_and_oauth_and_rejects_hybrid(tmp_path):
    oauth_path = _write_oauth_creds(tmp_path / "oauth.json")
    loaded = load_delivery_credentials(oauth_path)
    assert isinstance(loaded, GmailOAuthCredentials)
    with pytest.raises(ValueError, match="SMTP|app password"):
        load_gmail_credentials(oauth_path)

    hybrid_path = _write_oauth_creds(tmp_path / "hybrid.json", app_password="legacy-pw")
    with pytest.raises(ValueError, match="Ambiguous|auth_mode|hybrid"):
        load_delivery_credentials(hybrid_path)


def test_send_gmail_report_oauth2_sends_mime_updates_rotated_refresh_and_saves_receipt(tmp_path):
    creds_path = _write_oauth_creds(tmp_path / "oauth.json")
    xlsx_path = tmp_path / "daily-report.xlsx"
    xlsx_path.write_bytes(b"PK\x03\x04oauth-xlsx-bytes")
    receipt_path = tmp_path / "delivery-receipt.json"
    calls: list[tuple[str, str, dict[str, str], bytes | None]] = []

    def _mock_transport(url: str, method: str, headers: dict[str, str], body: bytes | None):
        calls.append((url, method, dict(headers), body))
        if url == GOOGLE_TOKEN_URI:
            return 200, json.dumps(
                {
                    "access_token": "ya29.access-token-ok",
                    "expires_in": 3599,
                    "scope": GMAIL_SEND_SCOPE,
                    "token_type": "Bearer",
                    "refresh_token": "1//rotated-refresh-token",
                }
            ).encode("utf-8")
        if url == GMAIL_API_SEND_URL:
            assert headers.get("Authorization") == "Bearer ya29.access-token-ok"
            return 200, json.dumps({"id": "msg-abc-123", "threadId": "thr-1"}).encode("utf-8")
        raise AssertionError(f"Unexpected URL {url}")

    receipt = send_gmail_report(
        credentials_path=creds_path,
        subject="每日台美股篩選日報 2026-11-15",
        body_text="方案一：研究樣本摘要\n散熱與熱管理",
        attachment_path=xlsx_path,
        receipt_path=receipt_path,
        is_full_market_complete=False,
        policy_status="research_partial_sample",
        http_transport=_mock_transport,
        now=datetime(2026, 11, 15, 0, 15, tzinfo=timezone.utc),
    )

    assert len(calls) == 2
    sent_payload = json.loads(calls[1][3].decode("utf-8"))
    raw_bytes = base64.urlsafe_b64decode(sent_payload["raw"] + "===")
    parsed = message_from_bytes(raw_bytes)
    assert parsed["From"] == "sender@example.com"
    assert parsed["To"] == "recipient@example.com"
    parts = parsed.get_payload()
    assert "方案一" in parts[0].get_payload(decode=True).decode("utf-8")
    assert parts[1].get_filename() == "daily-report.xlsx"
    assert parts[1].get_payload(decode=True) == b"PK\x03\x04oauth-xlsx-bytes"

    assert receipt["status"] == "provider_accepted"
    assert receipt["channel"] == "gmail"
    assert receipt["auth_mode"] == "gmail_api_oauth2"
    assert receipt["oauth_scope"] == GMAIL_SEND_SCOPE
    assert receipt["provider_message_id"] == "msg-abc-123"
    assert receipt["attachment_filename"] == "daily-report.xlsx"
    assert (receipt_path.stat().st_mode & 0o777) == 0o600
    receipt_text = receipt_path.read_text(encoding="utf-8")
    assert "ya29.access-token-ok" not in receipt_text
    assert "refresh-token" not in receipt_text
    assert "client-secret" not in receipt_text

    # Rotated refresh token is safely persisted back with 0600 permissions.
    reloaded = load_gmail_oauth_credentials(creds_path)
    assert reloaded.refresh_token == "1//rotated-refresh-token"
    assert (creds_path.stat().st_mode & 0o777) == 0o600


def test_oauth_setup_cli_manual_mode_writes_0600_credentials_without_echo(tmp_path, monkeypatch, capsys):
    client_path = _write_oauth_client(tmp_path / "client.json")
    out_path = tmp_path / "gmail-credentials.json"

    def _fake_exchange(cfg, *, code, redirect_uri, code_verifier, transport=None):
        assert code == "4/0A-manual-code"
        assert len(code_verifier) >= 43
        return {
            "access_token": "ya29.temp",
            "refresh_token": "1//saved-refresh",
            "scope": GMAIL_SEND_SCOPE,
        }

    printed_urls: list[str] = []
    monkeypatch.setattr("daily_stock_report.notifications.gmail_oauth.exchange_authorization_code", _fake_exchange)

    # Capture URL generated by deterministic secrets mock so test provides matching state cleanly.
    monkeypatch.setattr("secrets.token_urlsafe", lambda n=32: "fixed-secret-token" if n < 40 else "A" * 64)
    monkeypatch.setattr(
        "getpass.getpass",
        lambda _prompt: "http://127.0.0.1:1/callback?state=fixed-secret-token&code=4/0A-manual-code",
    )

    exit_code = oauth_main(
        [
            "--client-secrets",
            str(client_path),
            "--credentials-out",
            str(out_path),
            "--sender-email",
            "me@gmail.com",
            "--mode",
            "manual",
        ]
    )
    assert exit_code == 0
    out_text = capsys.readouterr().out
    assert "saved-refresh" not in out_text
    assert "client-secret-xyz" not in out_text
    assert (out_path.stat().st_mode & 0o777) == 0o600
    saved = load_gmail_oauth_credentials(out_path)
    assert saved.sender_email == "me@gmail.com"
    assert saved.recipient_email == "me@gmail.com"
    assert saved.refresh_token == "1//saved-refresh"
    assert saved.scope == GMAIL_SEND_SCOPE


def test_gmail_delivery_cli_supports_oauth2_and_redacts_api_errors(tmp_path, monkeypatch, capsys):
    creds_path = _write_oauth_creds(tmp_path / "oauth.json")
    body = tmp_path / "body.txt"
    body.write_text("OAuth2 daily summary", encoding="utf-8")
    xlsx = tmp_path / "report.xlsx"
    xlsx.write_bytes(b"PK\x03\x04oauthcli")
    receipt = tmp_path / "receipt.json"

    def _ok_transport(url, method, headers, body_bytes):
        if url == GOOGLE_TOKEN_URI:
            return 200, json.dumps(
                {"access_token": "ya29.cli-tok", "scope": GMAIL_SEND_SCOPE, "token_type": "Bearer"}
            ).encode("utf-8")
        return 200, json.dumps({"id": "msg-cli-99"}).encode("utf-8")

    monkeypatch.setattr("daily_stock_report.notifications.gmail_oauth._default_https_transport", _ok_transport)
    exit_code = gmail_main(
        [
            "--credentials-file",
            str(creds_path),
            "--subject",
            "OAuth CLI Test",
            "--body-file",
            str(body),
            "--attachment",
            str(xlsx),
            "--receipt",
            str(receipt),
        ]
    )
    assert exit_code == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["status"] == "provider_accepted"
    assert len(cli_out["attachment_sha256"]) == 64

    # HTTP 403 from Gmail API /send must raise sanitized ValueError without leaking secrets.
    def _forbidden_send(url, method, headers, body_bytes):
        if url == GOOGLE_TOKEN_URI:
            return 200, json.dumps(
                {"access_token": "ya29.top-secret-bearer", "scope": GMAIL_SEND_SCOPE, "token_type": "Bearer"}
            ).encode("utf-8")
        return 403, b"insufficient permission ya29.top-secret-bearer"

    with pytest.raises(ValueError, match="Gmail API delivery failed") as exc:
        send_gmail_report(
            credentials_path=creds_path,
            subject="Fail Test",
            body_text="body",
            http_transport=_forbidden_send,
        )
    assert "ya29.top-secret-bearer" not in str(exc.value)
    assert "refresh-token-secret" not in str(exc.value)


def test_oauth_loopback_mode_ignores_favicon_avoids_xss_and_saves_creds(tmp_path, monkeypatch):
    client_path = _write_oauth_client(tmp_path / "client.json")
    out_path = tmp_path / "loopback-creds.json"
    monkeypatch.setattr("secrets.token_urlsafe", lambda n=32: "loopback-state-ok" if n < 40 else "B" * 64)

    rendered_pages: list[bytes] = []
    seen_codes: list[int] = []

    class _FakeServer:
        def __init__(self, addr, handler_cls):
            self.server_address = ("127.0.0.1", 43210)
            self._handler_cls = handler_cls
            self.timeout = 1.0
            self._step = 0

        def handle_request(self):
            handler = self._handler_cls.__new__(self._handler_cls)
            buf = bytearray()

            class _WFile:
                def write(self, data: bytes) -> int:
                    buf.extend(data)
                    return len(data)

            handler.wfile = _WFile()
            handler.send_response = lambda code, msg=None: seen_codes.append(code)
            handler.send_header = lambda k, v: None
            handler.end_headers = lambda: None
            if self._step == 0:
                handler.path = "/favicon.ico"
            else:
                handler.path = "/callback?state=loopback-state-ok&code=4/0A-loop-code&extra=%3Cscript%3E"
            self._step += 1
            handler.do_GET()
            if buf:
                rendered_pages.append(bytes(buf))

        def server_close(self):
            pass

    monkeypatch.setattr("daily_stock_report.notifications.gmail_oauth.HTTPServer", _FakeServer)

    def _mock_transport(url, method, headers, body_bytes):
        assert url == GOOGLE_TOKEN_URI
        return 200, json.dumps(
            {
                "access_token": "ya29.loop-access",
                "refresh_token": "1//loop-refresh",
                "scope": GMAIL_SEND_SCOPE,
                "token_type": "Bearer",
            }
        ).encode("utf-8")

    creds = run_oauth_setup(
        client_secrets_path=client_path,
        credentials_out_path=out_path,
        sender_email="loop@gmail.com",
        mode="loopback",
        transport=_mock_transport,
    )
    assert creds.refresh_token == "1//loop-refresh"
    assert seen_codes == [404, 200]
    assert len(rendered_pages) == 1
    assert b"<script>" not in rendered_pages[0]
    assert (out_path.stat().st_mode & 0o777) == 0o600

