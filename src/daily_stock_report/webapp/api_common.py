"""Session-authenticated JSON adapters, strict UTF-8 JSON reader, CSRF handler, and member auth."""

from functools import wraps
import json
import math
import sqlite3

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse, UnreadablePostError
from django.views.csrf import csrf_failure
from django.views.decorators.debug import sensitive_variables


class ServiceConflict(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


class ApiInputError(ValueError):
    def __init__(self, code="invalid_request", status=400):
        self.code, self.status = code, status
        super().__init__(code)


def require_member(user, *, lock=False):
    if not getattr(user, "is_authenticated", False) or getattr(user, "pk", None) is None:
        raise PermissionDenied
    query = get_user_model().objects
    if lock:
        query = query.select_for_update()
    fresh = query.filter(pk=user.pk, is_active=True).first()
    if fresh is None:
        raise PermissionDenied
    return fresh


def retryable_database_error(error):
    cause = error.__cause__
    sqlite_code = getattr(cause, "sqlite_errorcode", None)
    return (
        (isinstance(sqlite_code, int) and (sqlite_code & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED))
        or getattr(cause, "sqlstate", None) in ("40001", "40P01")
    )


def api_response(value, *, status=200):
    return JsonResponse({**value, "api_version": "1"}, status=status, json_dumps_params={"ensure_ascii": False})


def api_error(code, status, **details):
    return api_response({"error": {"code": code, **details}}, status=status)


def csrf_failure_view(request, reason=""):
    if request.path.startswith("/api/v1/"):
        return api_error("csrf_failed", 403)
    return csrf_failure(request, reason=reason)


def validate_market(raw: object, allowed: tuple[str, ...]) -> str:
    if raw not in allowed:
        raise ApiInputError("invalid_market", 400)
    return str(raw)


def validate_display_name(raw: object, *, max_len: int = 80) -> str:
    if not isinstance(raw, str):
        raise ApiInputError("invalid_name", 400)
    name = raw.strip()
    if not name or len(name) > max_len or any(ord(ch) < 32 for ch in name):
        raise ApiInputError("invalid_name", 400)
    return name


def strict_bool(raw: object, error_code: str) -> bool:
    if type(raw) is not bool:
        raise ApiInputError(error_code, 400)
    return raw


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ApiInputError()
        result[key] = value
    return result


def _constant(_value):
    raise ApiInputError()


@sensitive_variables()
def read_json_object(request, keys):
    if (
        request.content_type != "application/json"
        or request.content_params.get("charset", "utf-8").lower() not in ("utf-8", "utf8")
    ):
        raise ApiInputError("unsupported_media_type", 415)
    configured = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
    limit = min(65536, configured) if configured is not None else 65536
    try:
        raw = request.read(limit + 1)
    except (OSError, UnreadablePostError):
        raise ApiInputError() from None
    if len(raw) > limit:
        raise ApiInputError("payload_too_large", 413)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
        if not isinstance(body, dict) or set(body) != set(keys):
            raise ApiInputError()
        pending = [body]
        while pending:
            item = pending.pop()
            if isinstance(item, str):
                item.encode("utf-8")  # Reject escaped unpaired surrogates too.
            elif isinstance(item, float) and not math.isfinite(item):
                raise ApiInputError()
            elif isinstance(item, dict):
                pending.extend(item.keys())
                pending.extend(item.values())
            elif isinstance(item, list):
                pending.extend(item)
        return body
    except (ValueError, UnicodeError, RecursionError):
        raise ApiInputError() from None


def member_methods(*methods):
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return api_error("authentication_required", 401)
            try:
                require_member(request.user)
                if request.method not in methods:
                    response = api_error("method_not_allowed", 405)
                    response["Allow"] = ", ".join(methods)
                    return response
                return view(request, *args, **kwargs)
            except PermissionDenied:
                return api_error("permission_denied", 403)
            except Http404:
                return api_error("not_found", 404)
            except ApiInputError as error:
                return api_error(error.code, error.status)
            except ServiceConflict as error:
                message = str(error).strip()
                details = {"message": message} if message and message != error.code else {}
                return api_error(error.code, 409, **details)

        # Avoid HTML redirect only; wrapped authenticates every request.
        return login_not_required(wrapped)

    return decorate


member_get = member_methods("GET")
