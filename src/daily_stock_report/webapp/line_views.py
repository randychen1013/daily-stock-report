"""Private server-rendered LINE management over the existing services."""

from django.conf import settings
from django.core.exceptions import SuspiciousOperation
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_POST

from daily_stock_report.integrations.line import LineWebhookError, validate_line_configuration
from .line_connection_services import confirm_line_link_intent, get_line_connection, list_line_connections, revoke_line_connection
from .line_services import cancel_line_link_intent, create_line_link_intent, get_line_link_intent
from .services import ServiceConflict


_ERRORS = {
    'invalid_request': '表單格式不正確，請回上一頁重新操作。',
    'line_not_configured': 'LINE 尚未設定完成，請由網站管理者完成頻道設定。',
    'personal_link_required': '請先完成個人 LINE 綁定，再設定群組。',
    'line_request_limited': '建立指令太頻繁，請稍後再試。',
    'line_intent_confirmed': '這份綁定請求已經確認，請回 LINE 連結頁查看。',
    'line_intent_not_claimed': '目前還沒有可確認的 LINE 回傳，請檢查請求狀態。',
    'line_intent_expired': '綁定請求已過期，請建立新的指令。',
    'line_proof_invalid': '綁定證據已失效，請重新建立綁定請求。',
    'line_identity_unavailable': '這個 LINE 身分目前無法綁定。',
    'line_already_connected': '已有同類連結。若要更換，請先撤銷原連結。',
    'line_password_invalid': '密碼不正確，請重新輸入目前的登入密碼。',
    'line_reauth_limited': '密碼嘗試次數過多，請稍後再試；鎖定最長 15 分鐘。',
    'line_concurrent_update': '連結正在更新，請重新檢查狀態後再試。',
}


class _InvalidForm(ValueError):
    pass


@sensitive_variables()
def _form(request, required):
    if request.content_type != 'application/x-www-form-urlencoded':
        raise _InvalidForm
    try:
        data = request.POST
        if set(data) - {'csrfmiddlewaretoken'} != set(required) or any(len(data.getlist(key)) != 1 for key in data):
            raise _InvalidForm
        return {key: data[key] for key in required}
    except SuspiciousOperation:
        raise _InvalidForm from None


@sensitive_variables()
def _password(request):
    value = _form(request, ('password',))['password']
    if not value or len(value) > 1024:
        raise _InvalidForm
    return value


def _error(request, code, *, status=409, back=None):
    return render(request, 'webapp/line_error.html', {
        'error_message': _ERRORS.get(code, '目前無法完成這項操作，請檢查狀態後再試。'),
        'back_url': back or reverse('line-connections'),
    }, status=status)


def _configured():
    try:
        validate_line_configuration(channel_secret=settings.LINE_CHANNEL_SECRET, destination=settings.LINE_BOT_USER_ID)
        return True
    except LineWebhookError:
        return False


@require_GET
def connections(request):
    values = list_line_connections(request.user)
    active = tuple(value for value in values if value.state == 'active')
    revoked = sorted((value for value in values if value.state == 'revoked'),
                     key=lambda value: (value.revoked_at, value.connection_id), reverse=True)[:10]
    return render(request, 'webapp/line_connections.html', {
        'connections': active,
        'revoked': revoked,
        'line_configured': _configured(),
        'personal_connected': any(value.kind == 'user' for value in active),
        'group_connected': any(value.kind == 'group' for value in active),
    })


@require_POST
def intent_create(request):
    try:
        kind = _form(request, ('kind',))['kind']
        if kind not in ('user', 'group'):
            raise _InvalidForm
        ticket = create_line_link_intent(request.user, kind=kind)
        return render(request, 'webapp/line_ticket.html', {'ticket': ticket, 'kind': kind})
    except _InvalidForm:
        return _error(request, 'invalid_request', status=400)
    except ServiceConflict as error:
        return _error(request, error.code)


@require_GET
def intent_detail(request, intent_id):
    return render(request, 'webapp/line_intent.html', {'intent': get_line_link_intent(request.user, intent_id)})


@require_POST
def intent_cancel(request, intent_id):
    get_line_link_intent(request.user, intent_id)
    try:
        _form(request, ())
        cancel_line_link_intent(request.user, intent_id)
        return redirect('line-intent-detail', intent_id=intent_id)
    except _InvalidForm:
        return _error(request, 'invalid_request', status=400)
    except ServiceConflict as error:
        return _error(request, error.code)


@sensitive_post_parameters('password')
@sensitive_variables()
@require_POST
def intent_confirm(request, intent_id):
    get_line_link_intent(request.user, intent_id)
    try:
        confirm_line_link_intent(request.user, intent_id, password=_password(request))
        return redirect('line-connections')
    except _InvalidForm:
        return _error(request, 'invalid_request', status=400)
    except ServiceConflict as error:
        return _error(request, error.code, back=reverse('line-intent-detail', kwargs={'intent_id': intent_id}))


@sensitive_post_parameters('password')
@sensitive_variables()
@require_POST
def connection_revoke(request, connection_id):
    get_line_connection(request.user, connection_id)
    try:
        revoke_line_connection(request.user, connection_id, password=_password(request))
        return redirect('line-connections')
    except _InvalidForm:
        return _error(request, 'invalid_request', status=400)
    except ServiceConflict as error:
        return _error(request, error.code)
