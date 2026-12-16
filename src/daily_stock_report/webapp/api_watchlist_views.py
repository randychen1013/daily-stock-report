"""Owner-private JSON and CSV endpoints for Watchlist and WatchlistItem maintenance."""

from django.http import HttpResponse

from .api_common import api_response, member_get, member_methods, read_json_object
from .watchlists import (
    build_csv_content_disposition,
    build_watchlists_csv_bytes,
    create_owner_watchlist,
    delete_owner_watchlist,
    get_owner_watchlist,
    list_owner_watchlists,
    remove_watchlist_item,
    update_owner_watchlist,
    add_watchlist_item,
    edit_watchlist_note,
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
    item, created = add_watchlist_item(
        request.user,
        watchlist_id,
        symbol=body["symbol"],
        note=body["note"],
    )
    return api_response(
        {"item": watchlist_item_data(item), "created": created},
        status=201 if created else 200,
    )


@member_methods("PATCH", "DELETE")
def watchlist_item_detail(request, watchlist_id, symbol):
    if request.method == "PATCH":
        body = read_json_object(request, ("note",))
        item = edit_watchlist_note(request.user, watchlist_id, symbol=symbol, note=body["note"])
        return api_response({"item": watchlist_item_data(item)})
    removed_symbol = remove_watchlist_item(request.user, watchlist_id, symbol=symbol)
    return api_response({"deleted": True, "symbol": removed_symbol})


@member_get
def watchlists_csv(request):
    market = request.GET.get("market")
    rows = list_owner_watchlists(request.user, market=market)
    csv_bytes, as_of = build_watchlists_csv_bytes(rows)
    response = HttpResponse(csv_bytes, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = build_csv_content_disposition(
        market=market if market in ("TW", "US") else "ALL",
        as_of=as_of,
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


@member_get
def watchlist_detail_csv(request, watchlist_id):
    watchlist = get_owner_watchlist(request.user, watchlist_id)
    csv_bytes, as_of = build_watchlists_csv_bytes([watchlist])
    response = HttpResponse(csv_bytes, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = build_csv_content_disposition(
        market=watchlist.market,
        watchlist_name=watchlist.name,
        as_of=as_of,
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response
