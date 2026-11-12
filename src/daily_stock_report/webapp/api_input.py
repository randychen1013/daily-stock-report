"""Bounded strict UTF8 JSON reader shared by member API adapters."""

import json
import math

from django.conf import settings
from django.http import UnreadablePostError
from django.views.decorators.debug import sensitive_variables

from .api_common import ApiInputError


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ApiInputError()
        result[key] = value
    return result


def _constant(value):
    raise ApiInputError()


@sensitive_variables()
def read_json_object(request, keys):
    if request.content_type != 'application/json' or request.content_params.get('charset', 'utf-8').lower() not in ('utf-8', 'utf8'):
        raise ApiInputError('unsupported_media_type', 415)
    configured = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
    limit = min(65536, configured) if configured is not None else 65536
    try:
        raw = request.read(limit + 1)
    except (OSError, UnreadablePostError):
        raise ApiInputError() from None
    if len(raw) > limit:
        raise ApiInputError('payload_too_large', 413)
    try:
        body = json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs, parse_constant=_constant)
        if not isinstance(body, dict) or set(body) != set(keys):
            raise ApiInputError()
        pending = [body]
        while pending:
            item = pending.pop()
            if isinstance(item, str):
                item.encode('utf-8')  # Reject escaped unpaired surrogates too.
            elif isinstance(item, float) and not math.isfinite(item):
                raise ApiInputError()
            elif isinstance(item, dict):
                pending.extend(item.keys()); pending.extend(item.values())
            elif isinstance(item, list):
                pending.extend(item)
        return body
    except (ValueError, UnicodeError, RecursionError):
        raise ApiInputError() from None


