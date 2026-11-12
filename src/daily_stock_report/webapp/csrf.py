"""API clients get a stable code; ordinary pages retain Django's error page."""

from django.views.csrf import csrf_failure
from .api_common import api_error


def failure(request, reason=''):
    if request.path.startswith('/api/v1/'):
        return api_error('csrf_failed', 403)
    return csrf_failure(request, reason=reason)
