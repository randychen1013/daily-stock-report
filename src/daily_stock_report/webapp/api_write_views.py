"""Strict JSON inputs call the same owner/version/confirmation services."""

from django.core.exceptions import PermissionDenied

from .api_common import ApiInputError, api_response, member_get, member_methods
from .api_serializers import preview_data, run_data, strategy_data
from .api_input import read_json_object
from .evaluation import evaluate_settings
from .run_services import run_strategy
from .services import confirm_preview, create_preview, get_preview, get_strategy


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
    body = read_json_object(request, ('name', 'config'))
    preview = create_preview(request.user, name=body['name'], config=body['config'], evaluator=evaluate_settings)
    return api_response({'preview': preview_data(preview)}, status=201)


@member_methods('POST')
def strategy_preview(request, strategy_id):
    _own_strategy(request, strategy_id)
    body = read_json_object(request, ('name', 'config', 'expected_revision'))
    preview = create_preview(request.user, strategy_id=strategy_id, expected_revision=_revision(body),
                             name=body['name'], config=body['config'], evaluator=evaluate_settings)
    return api_response({'preview': preview_data(preview)}, status=201)


@member_get
def preview_detail(request, preview_id):
    return api_response({'preview': preview_data(get_preview(request.user, preview_id))})


@member_methods('POST')
def preview_confirm(request, preview_id):
    get_preview(request.user, preview_id)
    read_json_object(request, ())
    strategy = confirm_preview(request.user, preview_id)
    return api_response({'strategy': strategy_data(strategy, request.user)})


@member_methods('POST')
def strategy_run(request, strategy_id):
    _own_strategy(request, strategy_id)
    body = read_json_object(request, ('expected_revision',))
    receipt = run_strategy(request.user, strategy_id, expected_revision=_revision(body))
    return api_response({'run': run_data(receipt.run), 'created': receipt.created}, status=201 if receipt.created else 200)
