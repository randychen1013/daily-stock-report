"""Gmail API OAuth 2.0 (minimal gmail.send scope) setup, PKCE exchange, and delivery."""

from argparse import ArgumentParser
import base64
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import getpass
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
import secrets
import ssl
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
import webbrowser

from ..market_data.acquisition_io import load_private, save_private_json, strict_json

GMAIL_OAUTH_AUTH_MODE = "gmail_api_oauth2"
GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"
_ALLOWED_TOKEN_URIS = frozenset(
    {
        "https://oauth2.googleapis.com/token",
        "https://accounts.google.com/o/oauth2/token",
    }
)
GMAIL_API_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
_ALLOWED_API_URLS = frozenset({GMAIL_API_SEND_URL}) | _ALLOWED_TOKEN_URIS

_MAX_OAUTH_RESPONSE_BYTES = 1024 * 1024
_MAX_GMAIL_API_JSON_BYTES = 34 * 1024 * 1024
_EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
_SAFE_MSG_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")

HttpTransport = Callable[[str, str, dict[str, str], bytes | None], tuple[int, bytes]]

_CALLBACK_HTML = b"""<!DOCTYPE html>
<html lang="zh-Hant">
<head><meta charset="utf-8"><title>Gmail OAuth Authorization</title></head>
<body style="font-family: -apple-system, sans-serif; padding: 2rem;">
  <h2>Authorization response received</h2>
  <p>You can close this browser tab and return to your terminal.</p>
</body>
</html>
"""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_header_str(value: object, name: str, *, max_len: int = 200) -> str:
    """Validate single-line safe header text free of CR/LF and control characters."""
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > max_len
        or any(ord(ch) < 32 or 127 <= ord(ch) <= 159 for ch in value)
    ):
        raise ValueError(f"Unsafe email header field: {name}")
    return value.strip()


def validate_email_addr(value: object, name: str) -> str:
    """Validate basic single email address format without control characters."""
    cleaned = validate_header_str(value, name, max_len=254)
    if not _EMAIL_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid email address for {name}")
    return cleaned


def _validate_secret_token(value: object, name: str, *, max_len: int = 4096) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > max_len
        or any(ord(ch) <= 32 or ord(ch) >= 127 for ch in value)
    ):
        raise ValueError(f"Invalid OAuth credential field: {name}")
    return value


def _validate_token_uri(value: object) -> str:
    if not isinstance(value, str) or value not in _ALLOWED_TOKEN_URIS:
        raise ValueError("Unsupported OAuth token_uri; must match pinned Google endpoint")
    return value


def validate_gmail_send_scope(value: object) -> str:
    """Enforce strictly minimal gmail.send scope (no inbox read/modify/Drive scopes)."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing OAuth scope; expected gmail.send only")
    tokens = value.split()
    if set(tokens) != {GMAIL_SEND_SCOPE}:
        raise ValueError("Refusing OAuth scope broader than gmail.send")
    return GMAIL_SEND_SCOPE


def _validate_redirect_uri(value: object, client: "OAuthClientConfig") -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 512
        or any(ord(ch) <= 32 or ord(ch) >= 127 for ch in value)
    ):
        raise ValueError("Invalid OAuth redirect_uri")
    parsed = urlsplit(value)
    if parsed.fragment or "@" in parsed.netloc:
        raise ValueError("Unsafe OAuth redirect_uri")
    if parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"}:
        return value
    if parsed.scheme == "https" and value in client.redirect_uris:
        return value
    raise ValueError("Unsupported OAuth redirect_uri; use loopback 127.0.0.1/localhost or configured HTTPS")


@dataclass(frozen=True)
class OAuthClientConfig:
    """Google Cloud OAuth client configuration; client_secret is redacted in repr."""

    client_id: str
    client_secret: str = field(repr=False)
    token_uri: str = GOOGLE_TOKEN_URI
    redirect_uris: tuple[str, ...] = ()


@dataclass(frozen=True)
class GmailOAuthCredentials:
    """Private 0600 OAuth 2.0 refresh credentials scoped strictly to gmail.send."""

    sender_email: str
    recipient_email: str | None
    client_id: str
    client_secret: str = field(repr=False)
    refresh_token: str = field(repr=False)
    token_uri: str = GOOGLE_TOKEN_URI
    scope: str = GMAIL_SEND_SCOPE

    def with_refresh_token(self, new_refresh_token: str) -> "GmailOAuthCredentials":
        cleaned = _validate_secret_token(new_refresh_token, "refresh_token")
        return GmailOAuthCredentials(
            sender_email=self.sender_email,
            recipient_email=self.recipient_email,
            client_id=self.client_id,
            client_secret=self.client_secret,
            refresh_token=cleaned,
            token_uri=self.token_uri,
            scope=self.scope,
        )

    def to_json_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "auth_mode": GMAIL_OAUTH_AUTH_MODE,
            "sender_email": self.sender_email,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": self.refresh_token,
            "token_uri": self.token_uri,
            "scope": self.scope,
        }
        if self.recipient_email is not None:
            payload["recipient_email"] = self.recipient_email
        return payload


def load_oauth_client_config(path: str | Path) -> OAuthClientConfig:
    """Load 0600 Google Cloud Desktop/Web OAuth client JSON without leaking secrets."""
    raw = strict_json(load_private(Path(path)))
    if not isinstance(raw, Mapping):
        raise ValueError("OAuth client JSON must be an object")
    section: Mapping[str, object] = raw
    for wrapper in ("installed", "web"):
        if wrapper in raw:
            inner = raw[wrapper]
            if not isinstance(inner, Mapping):
                raise ValueError("Invalid OAuth client wrapper object")
            section = inner
            break
    client_id = _validate_secret_token(section.get("client_id"), "client_id", max_len=512)
    client_secret = _validate_secret_token(section.get("client_secret"), "client_secret", max_len=512)
    token_uri = _validate_token_uri(section.get("token_uri", GOOGLE_TOKEN_URI))
    raw_redirects = section.get("redirect_uris", ())
    if not isinstance(raw_redirects, (list, tuple)) or any(not isinstance(u, str) for u in raw_redirects):
        raise ValueError("Invalid OAuth redirect_uris list")
    return OAuthClientConfig(
        client_id=client_id,
        client_secret=client_secret,
        token_uri=token_uri,
        redirect_uris=tuple(raw_redirects),
    )


def parse_gmail_oauth_credentials(raw: Mapping[str, object]) -> GmailOAuthCredentials:
    """Validate parsed JSON object as strict gmail.send OAuth 2.0 credentials."""
    if "app_password" in raw:
        raise ValueError("Ambiguous hybrid Gmail credentials file")
    auth_mode = raw.get("auth_mode", GMAIL_OAUTH_AUTH_MODE)
    if auth_mode != GMAIL_OAUTH_AUTH_MODE:
        raise ValueError("Invalid auth_mode for Gmail OAuth credentials")
    sender_email = validate_email_addr(raw.get("sender_email"), "sender_email")
    recipient_raw = raw.get("recipient_email")
    recipient_email = validate_email_addr(recipient_raw, "recipient_email") if recipient_raw else None
    client_id = _validate_secret_token(raw.get("client_id"), "client_id", max_len=512)
    client_secret = _validate_secret_token(raw.get("client_secret"), "client_secret", max_len=512)
    refresh_token = _validate_secret_token(raw.get("refresh_token"), "refresh_token", max_len=4096)
    token_uri = _validate_token_uri(raw.get("token_uri", GOOGLE_TOKEN_URI))
    scope = validate_gmail_send_scope(raw.get("scope", GMAIL_SEND_SCOPE))
    return GmailOAuthCredentials(
        sender_email=sender_email,
        recipient_email=recipient_email,
        client_id=client_id,
        client_secret=client_secret,
        refresh_token=refresh_token,
        token_uri=token_uri,
        scope=scope,
    )


def load_gmail_oauth_credentials(path: str | Path) -> GmailOAuthCredentials:
    """Read 0600 non-symlink Gmail OAuth 2.0 credentials."""
    raw = strict_json(load_private(Path(path)))
    if not isinstance(raw, Mapping):
        raise ValueError("Credentials JSON must be an object")
    return parse_gmail_oauth_credentials(raw)


def generate_pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 PKCE verifier and S256 challenge."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_authorization_url(
    client: OAuthClientConfig,
    *,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    login_hint: str | None = None,
) -> str:
    """Build pinned Google OAuth 2.0 consent URL strictly limited to gmail.send."""
    safe_redirect = _validate_redirect_uri(redirect_uri, client)
    safe_state = _validate_secret_token(state, "state", max_len=256)
    safe_challenge = _validate_secret_token(code_challenge, "code_challenge", max_len=256)
    params: dict[str, str] = {
        "client_id": client.client_id,
        "redirect_uri": safe_redirect,
        "response_type": "code",
        "scope": GMAIL_SEND_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "false",
        "state": safe_state,
        "code_challenge": safe_challenge,
        "code_challenge_method": "S256",
    }
    if login_hint is not None:
        params["login_hint"] = validate_email_addr(login_hint, "login_hint")
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def parse_authorization_response(raw_input: str, *, expected_state: str) -> str:
    """Verify OAuth callback state and return authorization code without exposing secrets."""
    if not isinstance(raw_input, str) or not raw_input.strip():
        raise ValueError("Missing OAuth authorization callback URL")
    trimmed = raw_input.strip()
    if any(ord(ch) < 32 or ord(ch) >= 127 for ch in trimmed):
        raise ValueError("Invalid characters in OAuth authorization callback")
    query_str = urlsplit(trimmed).query if "://" in trimmed else trimmed.lstrip("?")
    params = parse_qs(query_str, keep_blank_values=False)

    states = params.get("state")
    if not states or len(states) != 1 or not hmac.compare_digest(states[0], expected_state):
        raise ValueError("OAuth callback state mismatch")
    errors = params.get("error")
    if errors:
        safe_err = re.sub(r"[^A-Za-z0-9_.-]", "_", errors[0])[:64]
        raise ValueError(f"OAuth authorization rejected ({safe_err})")
    if "scope" in params and params["scope"]:
        validate_gmail_send_scope(params["scope"][0])
    codes = params.get("code")
    if not codes or len(codes) != 1:
        raise ValueError("OAuth callback did not contain an authorization code")
    return _validate_secret_token(codes[0], "code", max_len=2048)


def _default_https_transport(
    url: str,
    method: str,
    headers: dict[str, str],
    body: bytes | None,
) -> tuple[int, bytes]:
    if url not in _ALLOWED_API_URLS:
        raise ValueError("Blocked request to non-pinned Google endpoint")
    req = Request(url=url, data=body, headers=headers, method=method)
    opener = build_opener(_NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(req, timeout=30) as resp:
            status = int(resp.status)
            raw = resp.read(_MAX_OAUTH_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        status = int(exc.code)
        exc.close()
        return status, b""
    except (URLError, OSError, TimeoutError) as exc:
        raise ValueError(f"Google HTTPS transport error ({type(exc).__name__})") from None
    if len(raw) > _MAX_OAUTH_RESPONSE_BYTES:
        raise ValueError("Google API response exceeded maximum size")
    return status, raw


def _post_oauth_form(
    token_uri: str,
    form_fields: dict[str, str],
    *,
    transport: HttpTransport | None = None,
) -> dict[str, object]:
    safe_uri = _validate_token_uri(token_uri)
    caller = _default_https_transport if transport is None else transport
    encoded = urlencode(form_fields).encode("utf-8")
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }
    status, raw = caller(safe_uri, "POST", headers, encoded)
    if status != 200:
        raise ValueError(f"OAuth token request failed (HTTP {status})")
    try:
        parsed = strict_json(raw.decode("utf-8"))
    except UnicodeDecodeError:
        raise ValueError("OAuth token response was not valid UTF-8") from None
    if not isinstance(parsed, Mapping):
        raise ValueError("OAuth token response must be a JSON object")
    return dict(parsed)


def exchange_authorization_code(
    client: OAuthClientConfig,
    *,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    transport: HttpTransport | None = None,
) -> dict[str, object]:
    """Exchange PKCE authorization code for gmail.send-scoped OAuth tokens."""
    safe_code = _validate_secret_token(code, "code", max_len=2048)
    safe_verifier = _validate_secret_token(code_verifier, "code_verifier", max_len=256)
    safe_redirect = _validate_redirect_uri(redirect_uri, client)
    payload = _post_oauth_form(
        client.token_uri,
        {
            "code": safe_code,
            "client_id": client.client_id,
            "client_secret": client.client_secret,
            "redirect_uri": safe_redirect,
            "grant_type": "authorization_code",
            "code_verifier": safe_verifier,
        },
        transport=transport,
    )
    if "scope" in payload:
        validate_gmail_send_scope(payload["scope"])
    access_token = _validate_secret_token(payload.get("access_token"), "access_token")
    refresh_token = _validate_secret_token(payload.get("refresh_token"), "refresh_token")
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "scope": validate_gmail_send_scope(payload.get("scope", GMAIL_SEND_SCOPE)),
    }


def refresh_access_token(
    creds: GmailOAuthCredentials,
    *,
    transport: HttpTransport | None = None,
) -> tuple[str, str | None]:
    """Refresh a short-lived Gmail API access token without leaking credentials."""
    validate_gmail_send_scope(creds.scope)
    payload = _post_oauth_form(
        creds.token_uri,
        {
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "refresh_token": creds.refresh_token,
            "grant_type": "refresh_token",
        },
        transport=transport,
    )
    if "scope" in payload:
        validate_gmail_send_scope(payload["scope"])
    token_type = payload.get("token_type", "Bearer")
    if not isinstance(token_type, str) or token_type.lower() != "bearer":
        raise ValueError("Unexpected OAuth token_type")
    access_token = _validate_secret_token(payload.get("access_token"), "access_token")
    rotated_raw = payload.get("refresh_token")
    rotated = _validate_secret_token(rotated_raw, "refresh_token") if rotated_raw is not None else None
    if rotated == creds.refresh_token:
        rotated = None
    return access_token, rotated


def send_raw_message_gmail_api(
    raw_mime_bytes: bytes,
    *,
    access_token: str,
    transport: HttpTransport | None = None,
) -> str | None:
    """Send RFC 2822 bytes via Gmail API users.messages.send using OAuth Bearer token."""
    safe_token = _validate_secret_token(access_token, "access_token")
    encoded_raw = base64.urlsafe_b64encode(raw_mime_bytes).decode("ascii")
    payload_bytes = json.dumps({"raw": encoded_raw}, ensure_ascii=True).encode("utf-8")
    if len(payload_bytes) > _MAX_GMAIL_API_JSON_BYTES:
        raise ValueError("Encoded email exceeds Gmail API payload threshold")

    caller = _default_https_transport if transport is None else transport
    headers = {
        "Authorization": f"Bearer {safe_token}",
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
    }
    status, raw_resp = caller(GMAIL_API_SEND_URL, "POST", headers, payload_bytes)
    if not 200 <= status < 300:
        raise ValueError(f"Gmail API delivery failed (HTTP {status})")
    if not raw_resp:
        return None
    try:
        parsed = strict_json(raw_resp.decode("utf-8"))
    except UnicodeDecodeError:
        return None
    if not isinstance(parsed, Mapping):
        return None
    msg_id = parsed.get("id")
    if isinstance(msg_id, str) and _SAFE_MSG_ID_RE.fullmatch(msg_id):
        return msg_id
    return None


def _capture_loopback_callback(
    auth_url_builder: Callable[[str], str],
    *,
    port: int,
    timeout_seconds: int,
    open_browser: bool,
) -> tuple[str, str]:
    captured: dict[str, str] = {}

    class _CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urlsplit(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            captured["path"] = self.path
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(_CALLBACK_HTML)))
            self.end_headers()
            self.wfile.write(_CALLBACK_HTML)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", port), _CallbackHandler)
    actual_port = int(server.server_address[1])
    redirect_uri = f"http://127.0.0.1:{actual_port}/callback"
    consent_url = auth_url_builder(redirect_uri)
    print("請在瀏覽器開啟下列 Google 授權網址（僅限 gmail.send 最小權限）：")
    print(consent_url)
    if open_browser:
        webbrowser.open(consent_url)

    server.timeout = 1.0
    deadline = time.monotonic() + max(5, timeout_seconds)
    try:
        while "path" not in captured:
            if time.monotonic() >= deadline:
                raise ValueError("Timed out waiting for OAuth loopback callback")
            server.handle_request()
    finally:
        server.server_close()

    return redirect_uri, f"http://127.0.0.1:{actual_port}{captured['path']}"


def run_oauth_setup(
    *,
    client_secrets_path: str | Path,
    credentials_out_path: str | Path,
    sender_email: str,
    recipient_email: str | None = None,
    mode: str = "loopback",
    redirect_uri: str | None = None,
    port: int = 0,
    timeout_seconds: int = 180,
    open_browser: bool = False,
    transport: HttpTransport | None = None,
) -> GmailOAuthCredentials:
    """Authorize gmail.send OAuth 2.0 flow and save 0600 credentials JSON atomically."""
    client = load_oauth_client_config(client_secrets_path)
    sender = validate_email_addr(sender_email, "sender_email")
    recipient = validate_email_addr(recipient_email or sender, "recipient_email")
    verifier, challenge = generate_pkce_pair()
    state = secrets.token_urlsafe(32)

    if mode == "loopback":
        chosen_redirect, callback_url = _capture_loopback_callback(
            lambda uri: build_authorization_url(
                client,
                redirect_uri=uri,
                state=state,
                code_challenge=challenge,
                login_hint=sender,
            ),
            port=port,
            timeout_seconds=timeout_seconds,
            open_browser=open_browser,
        )
    elif mode == "manual":
        chosen_redirect = redirect_uri or "http://127.0.0.1:1/callback"
        consent_url = build_authorization_url(
            client,
            redirect_uri=chosen_redirect,
            state=state,
            code_challenge=challenge,
            login_hint=sender,
        )
        print("請在瀏覽器開啟下列 Google 授權網址（僅限 gmail.send 最小權限）：")
        print(consent_url)
        print("完成授權後，即使瀏覽器顯示無法連線 127.0.0.1，請複製網址列完整網址並貼上（輸入時會隱藏）：")
        callback_url = getpass.getpass("Redirect URL: ")
    else:
        raise ValueError("Unsupported setup mode; expected loopback or manual")

    code = parse_authorization_response(callback_url, expected_state=state)
    tokens = exchange_authorization_code(
        client,
        code=code,
        redirect_uri=chosen_redirect,
        code_verifier=verifier,
        transport=transport,
    )
    creds = GmailOAuthCredentials(
        sender_email=sender,
        recipient_email=recipient,
        client_id=client.client_id,
        client_secret=client.client_secret,
        refresh_token=str(tokens["refresh_token"]),
        token_uri=client.token_uri,
        scope=str(tokens["scope"]),
    )
    out_path = Path(credentials_out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    save_private_json(out_path, creds.to_json_dict(), replace=True)
    return creds


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(
        description="Authorize minimal-scope Gmail API OAuth 2.0 (gmail.send) credentials."
    )
    parser.add_argument("--client-secrets", required=True, type=Path)
    parser.add_argument("--credentials-out", required=True, type=Path)
    parser.add_argument("--sender-email", required=True)
    parser.add_argument("--recipient-email")
    parser.add_argument("--mode", choices=("loopback", "manual"), default="loopback")
    parser.add_argument("--redirect-uri")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args(argv)

    creds = run_oauth_setup(
        client_secrets_path=args.client_secrets,
        credentials_out_path=args.credentials_out,
        sender_email=args.sender_email,
        recipient_email=args.recipient_email,
        mode=args.mode,
        redirect_uri=args.redirect_uri,
        port=args.port,
        timeout_seconds=args.timeout,
        open_browser=args.open_browser,
    )
    print(
        json.dumps(
            {
                "status": "oauth_credentials_saved",
                "auth_mode": GMAIL_OAUTH_AUTH_MODE,
                "scope": creds.scope,
                "sender_email": creds.sender_email,
                "recipient_email": creds.recipient_email,
                "credentials_path": str(args.credentials_out),
            },
            ensure_ascii=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
