"""Validation, serialization, and owner-scoped persistence for Watchlist & WatchlistItem."""

from __future__ import annotations

import re

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404

from .api_common import ApiInputError
from .models import Watchlist, WatchlistItem
from .services import ServiceConflict, require_member

ALLOWED_MARKETS = ("TW", "US")
MAX_WATCHLISTS_PER_MARKET = 20
MAX_ITEMS_PER_WATCHLIST = 300
SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")


def validate_watchlist_market(raw: object) -> str:
    if raw not in ALLOWED_MARKETS:
        raise ApiInputError("invalid_market", 400)
    return str(raw)


def validate_watchlist_name(raw: object) -> str:
    if not isinstance(raw, str):
        raise ApiInputError("invalid_name", 400)
    name = raw.strip()
    if not name or len(name) > 80 or any(ord(ch) < 32 for ch in name):
        raise ApiInputError("invalid_name", 400)
    return name


def validate_watchlist_symbol(raw: object) -> str:
    if not isinstance(raw, str):
        raise ApiInputError("invalid_symbol", 400)
    sym = raw.strip().upper()
    if not SYMBOL_RE.fullmatch(sym) or ".." in sym:
        raise ApiInputError("invalid_symbol", 400)
    return sym


def validate_watchlist_note(raw: object) -> str:
    if not isinstance(raw, str):
        raise ApiInputError("invalid_note", 400)
    note = raw.strip()
    if len(note) > 240 or any(ord(ch) < 32 for ch in note):
        raise ApiInputError("invalid_note", 400)
    return note


def _strict_bool(raw: object) -> bool:
    if type(raw) is not bool:
        raise ApiInputError("invalid_default_flag", 400)
    return raw


def watchlist_item_data(item: WatchlistItem) -> dict[str, object]:
    return {
        "symbol": item.symbol,
        "note": item.note,
        "added_at": item.added_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


def watchlist_data(watchlist: Watchlist) -> dict[str, object]:
    items = [watchlist_item_data(item) for item in watchlist.items.all()]
    return {
        "id": str(watchlist.id),
        "market": watchlist.market,
        "name": watchlist.name,
        "is_default": watchlist.is_default,
        "item_count": len(items),
        "items": items,
        "updated_at": watchlist.updated_at.isoformat(),
    }


def list_owner_watchlists(user, *, market: str | None = None) -> list[Watchlist]:
    member = require_member(user)
    qs = Watchlist.objects.filter(owner=member).prefetch_related("items")
    if market is not None:
        qs = qs.filter(market=validate_watchlist_market(market))
    return list(qs)


def get_owner_watchlist(user, watchlist_id, *, lock: bool = False) -> Watchlist:
    member = require_member(user, lock=lock)
    qs = Watchlist.objects.select_for_update() if lock else Watchlist.objects.prefetch_related("items")
    watchlist = qs.filter(pk=watchlist_id).first()
    if watchlist is None:
        raise Http404
    if watchlist.owner_id != member.pk:
        raise PermissionDenied
    return watchlist


def create_owner_watchlist(user, *, market: object, name: object, is_default: object) -> Watchlist:
    m = validate_watchlist_market(market)
    n = validate_watchlist_name(name)
    default_flag = _strict_bool(is_default)
    with transaction.atomic():
        member = require_member(user, lock=True)
        if Watchlist.objects.filter(owner=member, market=m).count() >= MAX_WATCHLISTS_PER_MARKET:
            raise ServiceConflict("watchlist_limit_reached", "已達本市場自選清單數量上限。")
        if default_flag:
            Watchlist.objects.filter(owner=member, market=m, is_default=True).update(is_default=False)
        try:
            created = Watchlist.objects.create(owner=member, market=m, name=n, is_default=default_flag)
        except IntegrityError:
            raise ServiceConflict("duplicate_watchlist_name", "此自選清單名稱已存在。") from None
        return Watchlist.objects.prefetch_related("items").get(pk=created.pk)


def update_owner_watchlist(user, watchlist_id, *, name: object, is_default: object) -> Watchlist:
    n = validate_watchlist_name(name)
    default_flag = _strict_bool(is_default)
    with transaction.atomic():
        watchlist = get_owner_watchlist(user, watchlist_id, lock=True)
        if default_flag:
            Watchlist.objects.filter(owner=watchlist.owner, market=watchlist.market, is_default=True).exclude(
                pk=watchlist.pk
            ).update(is_default=False)
        watchlist.name = n
        watchlist.is_default = default_flag
        try:
            watchlist.save(update_fields=["name", "is_default", "updated_at"])
        except IntegrityError:
            raise ServiceConflict("duplicate_watchlist_name", "此自選清單名稱已存在。") from None
        return Watchlist.objects.prefetch_related("items").get(pk=watchlist.pk)


def delete_owner_watchlist(user, watchlist_id) -> str:
    with transaction.atomic():
        watchlist = get_owner_watchlist(user, watchlist_id, lock=True)
        deleted_id = str(watchlist.id)
        was_default = watchlist.is_default
        owner = watchlist.owner
        market = watchlist.market
        watchlist.delete()
        if was_default:
            fallback = Watchlist.objects.filter(owner=owner, market=market).order_by("-updated_at", "id").first()
            if fallback is not None:
                fallback.is_default = True
                fallback.save(update_fields=["is_default", "updated_at"])
        return deleted_id


def upsert_watchlist_item(user, watchlist_id, *, symbol: object, note: object) -> tuple[WatchlistItem, bool]:
    sym = validate_watchlist_symbol(symbol)
    clean_note = validate_watchlist_note(note)
    with transaction.atomic():
        watchlist = get_owner_watchlist(user, watchlist_id, lock=True)
        existing = WatchlistItem.objects.filter(watchlist=watchlist, symbol=sym).first()
        if existing is not None:
            existing.note = clean_note
            existing.save(update_fields=["note", "updated_at"])
            return existing, False
        if WatchlistItem.objects.filter(watchlist=watchlist).count() >= MAX_ITEMS_PER_WATCHLIST:
            raise ServiceConflict("watchlist_item_limit_reached", "單一自選清單最多可收錄 300 檔標的。")
        created = WatchlistItem.objects.create(watchlist=watchlist, symbol=sym, note=clean_note)
        return created, True


def remove_watchlist_item(user, watchlist_id, *, symbol: object) -> str:
    sym = validate_watchlist_symbol(symbol)
    with transaction.atomic():
        watchlist = get_owner_watchlist(user, watchlist_id, lock=True)
        deleted_count, _ = WatchlistItem.objects.filter(watchlist=watchlist, symbol=sym).delete()
        if deleted_count == 0:
            raise Http404
        return sym
