"""Owner-private JSON endpoints for ScreenerPreset persistence."""

from .api_common import api_response, member_methods
from .api_input import read_json_object
from .screener_presets import (
    create_owner_preset,
    delete_owner_preset,
    get_owner_preset,
    list_owner_presets,
    preset_data,
    update_owner_preset,
)


@member_methods("GET", "POST")
def screener_presets(request):
    if request.method == "GET":
        market = request.GET.get("market")
        include_shared = request.GET.get("include_shared") in ("1", "true")
        presets = list_owner_presets(request.user, market=market, include_shared=include_shared)
        return api_response({"presets": [preset_data(p) for p in presets]})
    body = read_json_object(request, ("market", "name", "config", "is_default"))
    preset = create_owner_preset(
        request.user,
        market=body["market"],
        name=body["name"],
        config=body["config"],
        is_default=body["is_default"],
    )
    return api_response({"preset": preset_data(preset)}, status=201)


@member_methods("GET", "PATCH", "DELETE")
def screener_preset_detail(request, preset_id):
    if request.method == "GET":
        preset = get_owner_preset(request.user, preset_id)
        return api_response({"preset": preset_data(preset)})
    if request.method == "PATCH":
        body = read_json_object(request, ("name", "config", "is_default"))
        preset = update_owner_preset(
            request.user,
            preset_id,
            name=body["name"],
            config=body["config"],
            is_default=body["is_default"],
        )
        return api_response({"preset": preset_data(preset)})
    deleted_id = delete_owner_preset(request.user, preset_id)
    return api_response({"deleted": True, "id": deleted_id})
