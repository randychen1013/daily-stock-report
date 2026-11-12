"""Session-authenticated JSON adapters; CSRF remains middleware-enforced."""

from functools import wraps

from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import EmptyPage, Paginator
from django.http import Http404, JsonResponse

from daily_stock_report.notifications import ReportError
from daily_stock_report.strategy_config import SettingsValidationError
from .services import ServiceConflict, require_member


class ApiInputError(ValueError):
    def __init__(self, code='invalid_request', status=400):
        self.code, self.status = code, status
        super().__init__(code)


def api_response(value, *, status=200):
    return JsonResponse({**value, 'api_version': '1'}, status=status, json_dumps_params={'ensure_ascii': False})


def api_error(code, status, **details):
    return api_response({'error': {'code': code, **details}}, status=status)


def paginate(request, query, serialize):
    values = request.GET.getlist('page')
    raw = values[0] if values else '1'
    if len(values) > 1 or not raw.isascii() or not raw.isdigit() or len(raw) > 9 or int(raw) < 1:
        return None, api_error('invalid_page', 400)
    paginator = Paginator(query, 25)
    try:
        page = paginator.page(int(raw))
    except EmptyPage:
        return None, api_error('not_found', 404)
    return {'page': page.number, 'count': paginator.count, 'page_size': 25,
            'total_pages': paginator.num_pages, 'has_next': page.has_next(),
            'has_previous': page.has_previous(), 'results': [serialize(row) for row in page]}, None


def member_methods(*methods):
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return api_error('authentication_required', 401)
            try:
                require_member(request.user)
                if request.method not in methods:
                    response = api_error('method_not_allowed', 405)
                    response['Allow'] = ', '.join(methods)
                    return response
                return view(request, *args, **kwargs)
            except PermissionDenied:
                return api_error('permission_denied', 403)
            except Http404:
                return api_error('not_found', 404)
            except ApiInputError as error:
                return api_error(error.code, error.status)
            except SettingsValidationError as error:
                return api_error('invalid_settings', 400, issues=[{'code': issue.code, 'path': issue.path} for issue in error.issues])
            except ServiceConflict as error:
                return api_error(error.code, 409)
            except ReportError:
                return api_error('report_unavailable', 409)
        # Avoid HTML redirect only; wrapped authenticates every request.
        return login_not_required(wrapped)
    return decorate


member_get = member_methods('GET')
