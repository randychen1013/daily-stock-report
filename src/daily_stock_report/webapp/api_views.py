"""Versioned same-origin member reads; no CORS or bearer tokens."""

from django.conf import settings
from django.middleware.csrf import get_token

from .api_common import api_response, member_get, paginate
from .api_serializers import run_data, strategy_data
from .context import application_context
from .report_services import report_for_run
from .run_services import get_run, list_runs
from .services import get_strategy, get_strategy_state, list_strategies


@member_get
def session(request):
    context = application_context(request)
    return api_response({'user': {'id': request.user.pk, 'username': request.user.username}, 'csrf_token': get_token(request),
                         'app': {'environment': settings.DEPLOYMENT_ENVIRONMENT, 'version': context['application_version'],
                                 'build_ref': context['build_ref'], 'source_label': context['source_label']}})


@member_get
def strategies(request):
    data, error = paginate(request, list_strategies(request.user), lambda strategy: strategy_data(strategy, request.user))
    return error if error is not None else api_response(data)


@member_get
def strategy_detail(request, strategy_id):
    state = get_strategy_state(request.user, strategy_id)
    return api_response({'strategy': strategy_data(state.strategy, request.user),
                         'result_kind': 'run' if state.run else 'confirmed_preview' if state.revision else 'none',
                         'run_id': str(state.run.pk) if state.run else None, 'result': state.result})


@member_get
def strategy_runs(request, strategy_id):
    strategy = get_strategy(request.user, strategy_id)
    data, error = paginate(request, list_runs(request.user, strategy_id), run_data)
    return error if error is not None else api_response({'strategy_id': str(strategy.pk), **data})


@member_get
def run_detail(request, run_id):
    run = get_run(request.user, run_id)
    return api_response({**run_data(run), 'settings': {'name': run.revision.name, 'revision': run.revision.revision,
                                                    'config': run.revision.config}, 'result': run.result})


@member_get
def run_report(request, run_id):
    run = get_run(request.user, run_id)
    report = report_for_run(run)
    return api_response({'run_id': str(run.pk), 'report_version': '1', 'subject': report.subject, 'text': report.text})
