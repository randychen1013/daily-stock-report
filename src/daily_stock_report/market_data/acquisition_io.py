"""Private, resumable raw acquisition IO bound to explicit provider origins."""

import base64
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


MAX_BYTES = 20 * 1024 * 1024
_PROVIDERS = {
    "Massive": ("https://api.massive.com", "Authorization", 12.5),
    "Fugle": ("https://api.fugle.tw", "X-API-KEY", 1.1),
    "FinMind": ("https://api.finmindtrade.com", None, 12.5),
}


class DataSourceError(Exception):
    """Safe public error without upstream diagnostics or local filesystem paths."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except (ValueError, OverflowError):
        return False


def _pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON field")
        obj[key] = value
    return obj


def strict_json(raw):
    """Decode JSON without duplicate object keys or nonfinite number constants."""
    def invalid(_):
        raise ValueError("Nonfinite JSON value")
    try:
        return json.loads(raw, object_pairs_hook=_pairs, parse_constant=invalid)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise ValueError("Invalid acquisition JSON") from None


def load_private(path):
    """Read bounded bytes from an owned, private regular file without symlinks."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as handle:
            info = os.fstat(handle.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) & 0o077):
                raise ValueError("Acquisition file is not private")
            raw = handle.read(40 * 1024 * 1024 + 1)
        if len(raw) > 40 * 1024 * 1024:
            raise ValueError("Acquisition file exceeds size limit")
        return raw
    except OSError:
        raise ValueError("Acquisition file is unavailable") from None


def save_private_json(path, obj, replace=False):
    """Publish 0600 JSON atomically, preserving an existing file by default."""
    path = Path(path)
    raw = (json.dumps(obj, ensure_ascii=True, sort_keys=True) + "\n").encode()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".acquisition-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        if replace:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
    except OSError:
        raise ValueError("Acquisition evidence could not be saved") from None
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ProviderHTTPError(ValueError):
    """Safe nonretry provider status, without upstream URL, reason or body."""

    def __init__(self, status_code):
        self.status_code = status_code
        super().__init__("Provider request was rejected")


class ProviderRequestError(ValueError):
    """Transient provider attempts exhausted; no upstream diagnostics retained."""


class RawClient:
    """Bounded GET client; callers create and lock their private job directory.

    Injected transports receive ``(trusted_url, headers) -> bytes``. FinMind is
    anonymous only. Provider credentials are accepted only for request headers.
    """

    def __init__(self, destination, key, transport=None, sleep=time.sleep, clock=time.time,
                 *, provider="Massive"):
        if not isinstance(provider, str) or provider not in _PROVIDERS:
            raise ValueError("Unsupported acquisition provider")
        origin, auth_header, interval = _PROVIDERS[provider]
        if auth_header is None:
            if key is not None:
                raise ValueError("Anonymous provider does not accept credentials")
        elif (not isinstance(key, str) or not key or len(key) > 1024
              or any(not 33 <= ord(c) <= 126 for c in key)):
            raise ValueError("Invalid provider credential format")
        self.destination, self.key = Path(destination), key
        if self.destination.is_symlink():
            raise ValueError("Acquisition directory must not be a symlink")
        try:
            info = self.destination.stat()
        except OSError:
            raise ValueError("Acquisition directory is unavailable") from None
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError("Acquisition directory must be private")
        self.provider, self.origin = provider, origin
        self.auth_header, self.interval = auth_header, interval
        self.transport, self.sleep, self.clock = transport, sleep, clock
        self.last_request = None
        rate = self.destination / "rate.json"
        if rate.exists() or rate.is_symlink():
            obj = strict_json(load_private(rate))
            if (not isinstance(obj, dict) or not _number(obj.get("last_request"))
                    or obj["last_request"] < 0
                    or obj.get("provider", "Massive") != provider):
                raise ValueError("Invalid saved provider request clock")
            self.last_request = obj["last_request"]
        self.opener = build_opener(_NoRedirect())

    def _check_url(self, value):
        try:
            if (not isinstance(value, str) or not value or "#" in value
                    or any(ord(c) < 33 or ord(c) == 127 for c in value)):
                raise ValueError
            parsed = urlsplit(value)
            if (parsed.scheme != "https" or parsed.netloc != self.origin.removeprefix("https://")
                    or self.key is not None and self.key in value):
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError("Invalid provider request URL") from None

    def _check_body(self, raw):
        if (not isinstance(raw, bytes) or len(raw) > MAX_BYTES
                or self.key is not None and self.key.encode() in raw):
            raise ValueError("Unsafe or oversized provider response")

    def get(self, url):
        """Fetch bytes only from this provider, rejecting redirects and secrets."""
        self._check_url(url)
        for attempt in range(3):
            now = self.clock()
            if not _number(now) or now < 0:
                raise ValueError("Invalid request clock")
            if self.last_request is not None:
                if self.last_request > now + 60:
                    raise ValueError("Request clock moved backwards")
                pause = max(0, self.interval - (now - self.last_request))
                if pause:
                    self.sleep(pause)
            self.last_request = self.clock()
            if not _number(self.last_request) or self.last_request < 0:
                raise ValueError("Invalid request clock")
            save_private_json(self.destination / "rate.json",
                              {"last_request": self.last_request, "provider": self.provider}, replace=True)
            headers = {"User-Agent": "daily-stock-report-private-verification/0.1"}
            if self.auth_header is not None:
                headers[self.auth_header] = "Bearer " + self.key if self.provider == "Massive" else self.key
            try:
                if self.transport is None:
                    with self.opener.open(Request(url, headers=headers), timeout=30) as response:
                        raw = response.read(MAX_BYTES + 1)
                else:
                    raw = self.transport(url, headers)
            except HTTPError as error:
                code = error.code
                error.close()
                if code not in (429, 500, 502, 503, 504):
                    raise ProviderHTTPError(code) from None
                if code == 429:
                    self.sleep(60)
            except Exception:
                pass  # upstream diagnostics can contain credentials
            else:
                self._check_body(raw)
                return raw
            if attempt == 2:
                raise ProviderRequestError("Provider request failed after bounded attempts") from None
        raise ProviderRequestError("Provider request failed")


def _cached_bytes(path, expected_url):
    envelope = strict_json(load_private(path))
    try:
        if not isinstance(envelope, dict) or envelope["request_url"] != expected_url:
            raise ValueError
        raw = base64.b64decode(envelope["raw_base64"], validate=True)
        if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != envelope["sha256"]:
            raise ValueError
        parsed = datetime.fromisoformat(envelope["retrieved_at"])
        if parsed.utcoffset() is None:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ValueError("Cached response identity or fingerprint is invalid") from None
    return raw, {key: envelope[key] for key in ("request_url", "sha256", "retrieved_at")}


def read_cached_response(path, expected_url, validator):
    """Read and validate cached evidence without credentials, network or writes.

    The caller supplies the independently expected request URL and validates the
    provider payload. Returned provenance refers to the original response bytes;
    a valid cache is not proof of market coverage or price adjustment correctness.
    """
    raw, provenance = _cached_bytes(path, expected_url)
    payload = strict_json(raw)
    validator(payload)
    return payload, provenance


def cache_response(client, name, url, validator):
    """Reuse verified original bytes or atomically save one validated response."""
    client._check_url(url)
    if not isinstance(name, str) or not name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Invalid acquisition cache name")
    path = client.destination / name
    if path.exists() or path.is_symlink():
        raw, _ = _cached_bytes(path, url)
        client._check_body(raw)
        payload = strict_json(raw)
        validator(payload)
        return payload
    raw = client.get(url)
    payload = strict_json(raw)
    validator(payload)
    save_private_json(path, {"request_url": url, "sha256": hashlib.sha256(raw).hexdigest(),
                            "retrieved_at": datetime.fromtimestamp(client.clock(), timezone.utc).isoformat(),
                            "raw_base64": base64.b64encode(raw).decode("ascii")})
    return payload
