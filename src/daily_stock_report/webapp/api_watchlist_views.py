"""Owner-private JSON endpoints for Watchlist and WatchlistItem maintenance."""

from .api_common import api_response, member_methods
from .api_input import read_json_object
from .watchlists import (
    create_owner_watchlist,
    delete_owner_watchlist,
    get_owner_watchlist,
    list_owner_watchlists,
    remove_watchlist_item,
    update_owner_watchlist,
    upsert_watchlist_item,
    watchlist_data,
    watchlist_item_data,
)


@member_methods("GET", "POST")
def watchlists(request):
    if request.method == "GET":
        market = request.GET.get("market")
        rows = list_owner_watchlists(request.user, market=market)
        return api_response({"watchlists": [watchlist_data(w) for w in rows]})
    body = read_json_object(request, ("market", "name", "is_default"))
    watchlist = create_owner_watchlist(
        request.user,
        market=body["market"],
        name=body["name"],
        is_default=body["is_default"],
    )
    return api_response({"watchlist": watchlist_data(watchlist)}, status=201)


@member_methods("GET", "PATCH", "DELETE")
def watchlist_detail(request, watchlist_id):
    if request.method == "GET":
        watchlist = get_owner_watchlist(request.user, watchlist_id)
        return api_response({"watchlist": watchlist_data(watchlist)})
    if request.method == "PATCH":
        body = read_json_object(request, ("name", "is_default"))
        watchlist = update_owner_watchlist(
            request.user,
            watchlist_id,
            name=body["name"],
            is_default=body["is_default"],
        )
        return api_response({"watchlist": watchlist_data(watchlist)})
    deleted_id = delete_owner_watchlist(request.user, watchlist_id)
    return api_response({"deleted": True, "id": deleted_id})


@member_methods("POST")
def watchlist_items(request, watchlist_id):
    body = read_json_object(request, ("symbol", "note"))
    item, created = upsert_watchlist_item(
        request.user,
        watchlist_id,
        symbol=body["symbol"],
        note=body["note"],
    )
    return api_response(
        {"item": watchlist_item_data(item), "created": created},
        status=201 if created else 200,
    )


@member_methods("DELETE")
def watchlist_item_detail(request, watchlist_id, symbol):
    removed_symbol = remove_watchlist_item(request.user, watchlist_id, symbol=symbol)
    return api_response({"deleted": True, "symbol": removed_symbol})
