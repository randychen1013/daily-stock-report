"""Use the actual peer IP; never trust client-supplied forwarding headers."""

from ipaddress import ip_address
from django.conf import settings
from django.http import HttpResponseForbidden


def client_ip(request):
    try:
        return str(ip_address(request.META.get("REMOTE_ADDR", "")))
    except ValueError:
        return None


class PrivateResponseMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            local_peer = ip_address(request.META.get("REMOTE_ADDR", "")).is_loopback
        except ValueError:
            local_peer = False
        if settings.DEBUG and not local_peer:
            response = HttpResponseForbidden("Development access is restricted to this computer.")
        else:
            response = self.get_response(request)
        response["Cache-Control"] = "private, no-store"
        response["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self'; "
            "form-action 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'"
        )
        return response
