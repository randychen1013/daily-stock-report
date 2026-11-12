"""Strict JSON inputs call the same owner/version/confirmation services."""

import json
import math

from django.conf import settings
from django.core.exceptions import PermissionDenied

from .api_common import ApiInputError, api_response, member_get, member_methods
from .api_serializers import preview_data, run_data, strategy_data
from .evaluation import evaluate_settings
from .run_services import run_strategy
from .services import confirm_preview, create_preview, get_preview, get_strategy


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ApiInputError()
        result[key] = value
    return result


def _constant(value):
    raise ApiInputError()


def _body(request, keys):
    if request.content_type != 'application/json' or request.content_params.get('charset', 'utf-8').lower() not in ('utf-8', 'utf8'):
        raise ApiInputError('unsupported_media_type', 415)
    configured = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
    limit = min(65536, configured) if configured is not None else 65536
    raw = request.read(limit + 1)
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


def _revision(body):
    value = body['expected_revision']
    if type(value) is not int or value < 1:
        raise ApiInputError()
    return value


def _own_strategy(request, strategy_id):
    strategy = get_strategy(request.user, strategy_id)
    if strategy.owner_id != request.user.pk:
        raise PermissionDenied
    return strategy


@member_methods('POST')
def preview_create(request):
    body = _body(request, ('name', 'config'))
    preview = create_preview(request.user, name=body['name'], config=body['config'], evaluator=evaluate_settings)
    return api_response({'preview': preview_data(preview)}, status=201)


@member_methods('POST')
def strategy_preview(request, strategy_id):
    _own_strategy(request, strategy_id)
    body = _body(request, ('name', 'config', 'expected_revision'))
    preview = create_preview(request.user, strategy_id=strategy_id, expected_revision=_revision(body),
                             name=body['name'], config=body['config'], evaluator=evaluate_settings)
    return api_response({'preview': preview_data(preview)}, status=201)


@member_get
def preview_detail(request, preview_id):
    return api_response({'preview': preview_data(get_preview(request.user, preview_id))})


@member_methods('POST')
def preview_confirm(request, preview_id):
    get_preview(request.user, preview_id)
    _body(request, ())
    strategy = confirm_preview(request.user, preview_id)
    return api_response({'strategy': strategy_data(strategy, request.user)})


@member_methods('POST')
def strategy_run(request, strategy_id):
    _own_strategy(request, strategy_id)
    body = _body(request, ('expected_revision',))
    receipt = run_strategy(request.user, strategy_id, expected_revision=_revision(body))
    return api_response({'run': run_data(receipt.run), 'created': receipt.created}, status=201 if receipt.created else 200)
