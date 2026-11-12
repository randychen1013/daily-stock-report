"""Single public signed LINE ingress; never a member confirmation endpoint."""

from django.contrib.auth.decorators import login_not_required
from django.http import JsonResponse, UnreadablePostError
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables

from daily_stock_report.integrations.line import LineWebhookError
from .line_services import receive_line_binding_webhook
from .services import ServiceConflict


@csrf_exempt
@login_not_required
@sensitive_variables()
def webhook(request):
    if request.method != 'POST':
        response = JsonResponse({'ok': False}, status=405)
        response['Allow'] = 'POST'
        return response
    try:
        # Do not access request.body/POST, which use the ordinary 64KiB form
        # limit. Bound the raw stream independently before signature checking.
        body = request.read(262145)
    except (OSError, UnreadablePostError):
        return JsonResponse({'ok': False}, status=400)
    if len(body) > 262144:
        return JsonResponse({'ok': False}, status=413)
    try:
        receive_line_binding_webhook(body, request.headers.get('X-Line-Signature', ''))
    except LineWebhookError as error:
        return JsonResponse({'ok': False}, status=403 if error.code == 'invalid_signature' else 400)
    except ServiceConflict as error:
        status = 503 if error.code in ('line_not_configured', 'line_concurrent_update') else 409
        return JsonResponse({'ok': False}, status=status)
    return JsonResponse({'ok': True})
