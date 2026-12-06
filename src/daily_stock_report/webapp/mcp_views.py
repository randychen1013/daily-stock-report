"""Fail-closed, Bearer-authenticated Stateless Streamable HTTP endpoint for read-only MCP."""

from __future__ import annotations

import atexit
from collections import deque
import hmac
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, HttpResponse, JsonResponse, UnreadablePostError
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables

from daily_stock_report.mcp_server import ReadOnlyStockMcpServer, _build_demo_bundle_in_dir

from .chart_source import bundle_mode_enabled

MIN_MCP_TOKEN_LENGTH = 32
MAX_MCP_PAYLOAD_BYTES = 65536
MCP_RATE_WINDOW_SECONDS = 60.0
MCP_MAX_REQUESTS_PER_MINUTE = 60
MCP_MAX_FULL_RS_PER_MINUTE = 30

_RATE_LOCK = threading.Lock()
_GENERAL_TIMESTAMPS: deque[float] = deque()
_FULL_RS_TIMESTAMPS: deque[float] = deque()

_DEMO_DIR_LOCK = threading.Lock()
_DEMO_BUNDLE_DIR: Path | None = None


def reset_mcp_rate_limits_for_test() -> None:
    with _RATE_LOCK:
        _GENERAL_TIMESTAMPS.clear()
        _FULL_RS_TIMESTAMPS.clear()


def _get_or_create_demo_bundle_dir() -> Path:
    global _DEMO_BUNDLE_DIR
    with _DEMO_DIR_LOCK:
        if _DEMO_BUNDLE_DIR is not None and (_DEMO_BUNDLE_DIR / "daily-web-bundle.sqlite3").is_file():
            return _DEMO_BUNDLE_DIR
        tmp_dir = Path(tempfile.mkdtemp(prefix="stock-web-mcp-demo-"))
        atexit.register(shutil.rmtree, tmp_dir, True)
        _build_demo_bundle_in_dir(tmp_dir)
        _DEMO_BUNDLE_DIR = tmp_dir
        return tmp_dir


def _strict_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_nonfinite(_value):
    raise ValueError("Non-finite JSON constant")


def _check_rate_limit(is_heavy_rs: bool) -> int | None:
    now = time.monotonic()
    cutoff = now - MCP_RATE_WINDOW_SECONDS
    with _RATE_LOCK:
        while _GENERAL_TIMESTAMPS and _GENERAL_TIMESTAMPS[0] <= cutoff:
            _GENERAL_TIMESTAMPS.popleft()
        while _FULL_RS_TIMESTAMPS and _FULL_RS_TIMESTAMPS[0] <= cutoff:
            _FULL_RS_TIMESTAMPS.popleft()

        if len(_GENERAL_TIMESTAMPS) >= MCP_MAX_REQUESTS_PER_MINUTE:
            retry = max(1, math.ceil(MCP_RATE_WINDOW_SECONDS - (now - _GENERAL_TIMESTAMPS[0])))
            return retry
        if is_heavy_rs and len(_FULL_RS_TIMESTAMPS) >= MCP_MAX_FULL_RS_PER_MINUTE:
            retry = max(1, math.ceil(MCP_RATE_WINDOW_SECONDS - (now - _FULL_RS_TIMESTAMPS[0])))
            return retry

        _GENERAL_TIMESTAMPS.append(now)
        if is_heavy_rs:
            _FULL_RS_TIMESTAMPS.append(now)
    return None


@sensitive_variables("expected_token", "auth_header", "provided_token")
def _verify_bearer_token(request) -> bool:
    expected_token = os.environ.get("STOCK_REPORT_MCP_TOKEN", "").strip()
    if len(expected_token) < MIN_MCP_TOKEN_LENGTH:
        raise Http404

    auth_header = request.META.get("HTTP_AUTHORIZATION", "")
    if not isinstance(auth_header, str) or " " not in auth_header:
        return False
    scheme, provided = auth_header.split(" ", 1)
    provided_token = provided.strip()
    if scheme.lower() != "bearer" or not provided_token:
        return False
    return hmac.compare_digest(provided_token.encode("utf-8"), expected_token.encode("utf-8"))


def _resolve_mcp_server_for_request(request) -> ReadOnlyStockMcpServer:
    configured_base = os.environ.get("STOCK_REPORT_PUBLIC_BASE_URL", "").strip()
    if configured_base:
        base_url = configured_base
    else:
        try:
            base_url = f"{request.scheme}://{request.get_host()}"
        except Exception:
            base_url = "http://127.0.0.1:8000"

    if bundle_mode_enabled():
        output_dir = Path(settings.STOCK_REPORT_OUTPUT_DIR)
    elif getattr(settings, "STOCK_REPORT_SOURCE", "") == "demo":
        output_dir = _get_or_create_demo_bundle_dir()
    else:
        # Unconfigured verification source: resolve_bundle_path will raise a clean DataSourceError on tool calls
        output_dir = Path(tempfile.gettempdir()) / "unconfigured-stock-report-mcp-source"
    return ReadOnlyStockMcpServer(output_dir=output_dir, base_url=base_url)


@login_not_required
@csrf_exempt
def mcp_endpoint(request):
    """MCP Stateless Streamable HTTP JSON-RPC 2.0 endpoint (100% read-only)."""
    if not _verify_bearer_token(request):
        resp = JsonResponse(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "Unauthorized Bearer token."}},
            status=401,
        )
        resp["WWW-Authenticate"] = 'Bearer realm="daily-stock-report-mcp"'
        return resp

    if request.method != "POST":
        resp = HttpResponse(status=405)
        resp["Allow"] = "POST"
        return resp

    charset = request.content_params.get("charset", "utf-8").lower()
    if request.content_type != "application/json" or charset not in ("utf-8", "utf8"):
        return JsonResponse(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Content-Type must be application/json; charset=utf-8."}},
            status=415,
        )

    configured_limit = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
    limit = min(MAX_MCP_PAYLOAD_BYTES, configured_limit) if configured_limit is not None else MAX_MCP_PAYLOAD_BYTES
    try:
        raw = request.read(limit + 1)
    except (OSError, UnreadablePostError):
        return JsonResponse(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Unreadable request body."}},
            status=400,
        )
    if len(raw) > limit:
        return JsonResponse(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Payload too large."}},
            status=413,
        )

    try:
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_strict_pairs, parse_constant=_reject_nonfinite)
    except (UnicodeDecodeError, ValueError):
        return JsonResponse(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error."}},
            status=400,
        )

    server = _resolve_mcp_server_for_request(request)
    is_heavy = isinstance(payload, dict) and server.is_uncached_full_rs_call(payload)
    retry_after = _check_rate_limit(is_heavy)
    if retry_after is not None:
        resp = JsonResponse(
            {"jsonrpc": "2.0", "id": payload.get("id") if isinstance(payload, dict) else None, "error": {"code": -32005, "message": "Rate limit exceeded."}},
            status=429,
        )
        resp["Retry-After"] = str(retry_after)
        return resp

    rpc_response = server.handle_message(payload)
    if rpc_response is None:
        return HttpResponse(status=202)

    return JsonResponse(rpc_response, status=200, json_dumps_params={"ensure_ascii": False})
