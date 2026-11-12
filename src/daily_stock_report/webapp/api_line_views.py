"""Private same-origin LINE API; callbacks remain a separate signed boundary."""

from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables

from .api_common import ApiInputError, api_response, member_get, member_methods, paginate
from .api_input import read_json_object
from .line_api_serializers import connection_data, intent_data, ticket_data
from .line_connection_services import confirm_line_link_intent, get_line_connection, list_line_connections, revoke_line_connection
from .line_services import cancel_line_link_intent, create_line_link_intent, get_line_link_intent


@sensitive_variables()
def _password(request):
    value = read_json_object(request, ('password',))['password']
    if type(value) is not str or not value or len(value) > 1024:
        raise ApiInputError()
    return value


@member_get
def connections(request):
    values = sorted(list_line_connections(request.user), key=lambda value: (value.created_at, value.connection_id), reverse=True)
    data, error = paginate(request, values, connection_data)
    return error if error is not None else api_response(data)


@member_get
def connection_detail(request, connection_id):
    return api_response({'connection': connection_data(get_line_connection(request.user, connection_id))})


@member_methods('POST')
def request_create(request):
    kind = read_json_object(request, ('kind',))['kind']
    if type(kind) is not str or kind not in ('user', 'group'):
        raise ApiInputError()
    ticket = create_line_link_intent(request.user, kind=kind)
    return api_response({'ticket': ticket_data(ticket, kind)}, status=201)


@member_get
def request_detail(request, intent_id):
    return api_response({'intent': intent_data(get_line_link_intent(request.user, intent_id))})


@member_methods('POST')
def request_cancel(request, intent_id):
    get_line_link_intent(request.user, intent_id)
    read_json_object(request, ())
    return api_response({'intent': intent_data(cancel_line_link_intent(request.user, intent_id))})


@member_methods('POST')
@sensitive_post_parameters('password')
@sensitive_variables()
def request_confirm(request, intent_id):
    get_line_link_intent(request.user, intent_id)
    value = confirm_line_link_intent(request.user, intent_id, password=_password(request))
    return api_response({'connection': connection_data(value)})


@member_methods('POST')
@sensitive_post_parameters('password')
@sensitive_variables()
def connection_revoke(request, connection_id):
    get_line_connection(request.user, connection_id)
    value = revoke_line_connection(request.user, connection_id, password=_password(request))
    return api_response({'connection': connection_data(value)})
