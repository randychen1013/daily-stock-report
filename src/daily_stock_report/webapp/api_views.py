"""Versioned same-origin member reads; no writes, CORS or bearer tokens."""

from functools import wraps

from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import EmptyPage, Paginator
from django.http import Http404, JsonResponse
from django.middleware.csrf import get_token

from daily_stock_report.notifications import ReportError
from .report_services import report_for_run
from .run_services import get_run, list_runs
from .services import get_strategy, get_strategy_state, list_strategies, require_member


def _json(value, *, status=200):
    return JsonResponse({**value, 'api_version': '1'}, status=status, json_dumps_params={'ensure_ascii': False})


def _error(code, status):
    return _json({'error': {'code': code}}, status=status)


def member_get(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return _error('authentication_required', 401)
        try:
            require_member(request.user)
            if request.method != 'GET':
                response = _error('method_not_allowed', 405)
                response['Allow'] = 'GET'
                return response
            return view(request, *args, **kwargs)
        except PermissionDenied:
            return _error('permission_denied', 403)
        except Http404:
            return _error('not_found', 404)
        except ReportError:
            return _error('report_unavailable', 409)
    # Skip the HTML redirect only: wrapped still authenticates every request.
    return login_not_required(wrapped)


def _strategy(strategy, user):
    return {'id': str(strategy.pk), 'name': strategy.name,
            'owner': {'id': strategy.owner_id, 'username': strategy.owner.username},
            'revision': strategy.revision, 'config': strategy.config,
            'can_edit': strategy.owner_id == user.pk, 'updated_at': strategy.updated_at.isoformat()}


def _run(run):
    return {'id': str(run.pk), 'strategy_id': str(run.revision.strategy_id), 'status': run.status,
            'execution_day': run.run_day.isoformat(), 'created_at': run.created_at.isoformat(),
            'settings_revision': run.revision.revision, 'trigger': run.trigger,
            'source_snapshot_id': run.source_snapshot_id, 'build_ref': run.build_ref,
            'result_digest': run.result_digest}


def _page(request, query, serialize):
    values = request.GET.getlist('page')
    raw = values[0] if values else '1'
    if len(values) > 1 or not raw.isascii() or not raw.isdigit() or len(raw) > 9 or int(raw) < 1:
        return None, _error('invalid_page', 400)
    paginator = Paginator(query, 25)
    try:
        page = paginator.page(int(raw))
    except EmptyPage:
        return None, _error('not_found', 404)
    return {'page': page.number, 'count': paginator.count, 'page_size': 25,
            'total_pages': paginator.num_pages, 'has_next': page.has_next(),
            'has_previous': page.has_previous(), 'results': [serialize(row) for row in page]}, None


@member_get
def session(request):
    return _json({'user': {'id': request.user.pk, 'username': request.user.username}, 'csrf_token': get_token(request)})


@member_get
def strategies(request):
    data, error = _page(request, list_strategies(request.user), lambda strategy: _strategy(strategy, request.user))
    return error if error is not None else _json(data)


@member_get
def strategy_detail(request, strategy_id):
    state = get_strategy_state(request.user, strategy_id)
    return _json({'strategy': _strategy(state.strategy, request.user),
                  'result_kind': 'run' if state.run else 'confirmed_preview' if state.revision else 'none',
                  'run_id': str(state.run.pk) if state.run else None, 'result': state.result})


@member_get
def strategy_runs(request, strategy_id):
    strategy = get_strategy(request.user, strategy_id)
    data, error = _page(request, list_runs(request.user, strategy_id), _run)
    return error if error is not None else _json({'strategy_id': str(strategy.pk), **data})


@member_get
def run_detail(request, run_id):
    run = get_run(request.user, run_id)
    return _json({**_run(run), 'settings': {'name': run.revision.name, 'revision': run.revision.revision,
                                          'config': run.revision.config}, 'result': run.result})


@member_get
def run_report(request, run_id):
    run = get_run(request.user, run_id)
    report = report_for_run(run)
    return _json({'run_id': str(run.pk), 'report_version': '1', 'subject': report.subject, 'text': report.text})
