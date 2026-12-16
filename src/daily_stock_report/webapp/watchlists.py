"""Validation, serialization, and owner-scoped persistence for Watchlist & WatchlistItem."""

from __future__ import annotations

from collections.abc import Sequence
import csv
import io
import math
import re
from urllib.parse import quote

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404

from daily_stock_report.market_data import DataSourceError

from .api_common import ApiInputError, ServiceConflict, require_member, strict_bool, validate_display_name, validate_market
from .chart_source import ChartSelectionError, load_screener_overview_for_web
from .models import Watchlist, WatchlistItem

ALLOWED_MARKETS = ("TW", "US")
MAX_WATCHLISTS_PER_MARKET = 20
MAX_ITEMS_PER_WATCHLIST = 300
SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_UNSAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]+')
WATCHLIST_CSV_HEADERS: tuple[str, ...] = (
    "市場",
    "自選清單",
    "股票代碼",
    "名稱",
    "交易所",
    "類型",
    "細粒度族群",
    "行情日期",
    "收盤價",
    "當日漲跌幅(%)",
    "有效PR",
    "正式PR",
    "樣本PR",
    "純個股PR",
    "均線多頭排列",
    "近3月RS創年高",
    "SMA50",
    "SMA150",
    "SMA200",
    "20日量比",
    "ATR14(%)",
    "備註",
    "加入時間",
    "更新時間",
)


def validate_watchlist_market(raw: object) -> str:
    return validate_market(raw, ALLOWED_MARKETS)


def validate_watchlist_name(raw: object) -> str:
    return validate_display_name(raw)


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
    return strict_bool(raw, "invalid_default_flag")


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


def add_watchlist_item(user, watchlist_id, *, symbol: object, note: object) -> tuple[WatchlistItem, bool]:
    sym = validate_watchlist_symbol(symbol)
    clean_note = validate_watchlist_note(note)
    with transaction.atomic():
        watchlist = get_owner_watchlist(user, watchlist_id, lock=True)
        existing = WatchlistItem.objects.filter(watchlist=watchlist, symbol=sym).first()
        if existing is not None:
            return existing, False
        if WatchlistItem.objects.filter(watchlist=watchlist).count() >= MAX_ITEMS_PER_WATCHLIST:
            raise ServiceConflict("watchlist_item_limit_reached", "單一自選清單最多可收錄 300 檔標的。")
        created = WatchlistItem.objects.create(watchlist=watchlist, symbol=sym, note=clean_note)
        return created, True


def edit_watchlist_note(user, watchlist_id, *, symbol, note):
    sym = validate_watchlist_symbol(symbol)
    clean_note = validate_watchlist_note(note)
    with transaction.atomic():
        watchlist = get_owner_watchlist(user, watchlist_id, lock=True)
        item = WatchlistItem.objects.filter(watchlist=watchlist, symbol=sym).first()
        if item is None:
            raise Http404
        item.note = clean_note
        item.save(update_fields=["note", "updated_at"])
        return item


def remove_watchlist_item(user, watchlist_id, *, symbol: object) -> str:
    sym = validate_watchlist_symbol(symbol)
    with transaction.atomic():
        watchlist = get_owner_watchlist(user, watchlist_id, lock=True)
        deleted_count, _ = WatchlistItem.objects.filter(watchlist=watchlist, symbol=sym).delete()
        if deleted_count == 0:
            raise Http404
        return sym


def sanitize_csv_text_cell(value: object) -> str:
    """Neutralize control chars and leading spreadsheet formula characters (=, +, -, @, TAB, CR)."""
    if value is None:
        return ""
    text = str(value)
    cleaned = "".join(ch if (ch >= " " or ch == "\t") and ch != "\x7f" else " " for ch in text)
    stripped = cleaned.lstrip(" ")
    if cleaned.startswith(_FORMULA_PREFIXES) or stripped.startswith(_FORMULA_PREFIXES):
        return "'" + cleaned
    return cleaned


def _csv_num_cell(value: object, *, digits: int | None = None) -> str:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return ""
    num = float(value)
    if not math.isfinite(num):
        return ""
    if digits is not None:
        num = round(num, digits)
        if num == 0.0:
            num = 0.0
        return f"{num:.{digits}f}".rstrip("0").rstrip(".")
    return str(value)


def _csv_int_cell(value: object) -> str:
    if value is None or isinstance(value, bool) or not isinstance(value, int):
        return ""
    return str(value)


def _csv_bool_cell(value: object) -> str:
    if value is True:
        return "是"
    if value is False:
        return "否"
    return ""


def _load_market_snapshot_lookup(market: str) -> tuple[str, dict[str, dict[str, object]]]:
    try:
        overview = load_screener_overview_for_web(market)
    except (DataSourceError, ChartSelectionError):
        return "", {}
    as_of = str(overview.get("as_of") or "")
    by_sym: dict[str, dict[str, object]] = {}
    for row in overview.get("stocks") or []:
        if isinstance(row, dict) and isinstance(row.get("symbol"), str):
            by_sym[row["symbol"]] = row
    return as_of, by_sym


def build_watchlists_csv_bytes(watchlists: Sequence[Watchlist]) -> tuple[bytes, str]:
    """Serialize one or more owner Watchlists into UTF-8-BOM CSV bytes and return (content, as_of)."""
    market_cache: dict[str, tuple[str, dict[str, dict[str, object]]]] = {}
    latest_as_of = ""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(WATCHLIST_CSV_HEADERS)

    for wl in watchlists:
        if wl.market not in market_cache:
            market_cache[wl.market] = _load_market_snapshot_lookup(wl.market)
        as_of, lookup = market_cache[wl.market]
        if as_of and not latest_as_of:
            latest_as_of = as_of
        for item in wl.items.all():
            stock_row = lookup.get(item.symbol)
            indicators = (stock_row.get("indicators") if isinstance(stock_row, dict) else None) or {}
            if not isinstance(indicators, dict):
                indicators = {}
            sector_names = (stock_row.get("sector_names") if isinstance(stock_row, dict) else None) or []
            sector_text = "、".join(str(x) for x in sector_names if x) if isinstance(sector_names, list) else ""
            writer.writerow(
                [
                    sanitize_csv_text_cell(wl.market),
                    sanitize_csv_text_cell(wl.name),
                    sanitize_csv_text_cell(item.symbol),
                    sanitize_csv_text_cell(stock_row.get("name") or "") if stock_row else "",
                    sanitize_csv_text_cell(stock_row.get("exchange") or "") if stock_row else "",
                    sanitize_csv_text_cell(stock_row.get("kind") or "") if stock_row else "",
                    sanitize_csv_text_cell(sector_text) if stock_row else "",
                    sanitize_csv_text_cell(as_of) if (stock_row and as_of) else "",
                    _csv_num_cell(stock_row.get("close"), digits=4) if stock_row else "",
                    _csv_num_cell(indicators.get("return_1"), digits=2) if stock_row else "",
                    _csv_int_cell(stock_row.get("eff_pr")) if stock_row else "",
                    _csv_int_cell(stock_row.get("pr")) if stock_row else "",
                    _csv_int_cell(stock_row.get("sample_pr")) if stock_row else "",
                    _csv_int_cell(stock_row.get("equity_eff_pr")) if stock_row else "",
                    _csv_bool_cell(stock_row.get("aligned")) if stock_row else "",
                    _csv_bool_cell(stock_row.get("rs_new_high")) if stock_row else "",
                    _csv_num_cell(stock_row.get("sma50"), digits=4) if stock_row else "",
                    _csv_num_cell(stock_row.get("sma150"), digits=4) if stock_row else "",
                    _csv_num_cell(stock_row.get("sma200"), digits=4) if stock_row else "",
                    _csv_num_cell(indicators.get("volume_ratio20"), digits=2) if stock_row else "",
                    _csv_num_cell(indicators.get("atr14_pct"), digits=2) if stock_row else "",
                    sanitize_csv_text_cell(item.note),
                    item.added_at.isoformat(),
                    item.updated_at.isoformat(),
                ]
            )
    return ("\ufeff" + buf.getvalue()).encode("utf-8"), latest_as_of


def build_csv_content_disposition(*, market: str, watchlist_name: str | None = None, as_of: str = "") -> str:
    """Format safe ASCII + RFC 5987 UTF-8 Content-Disposition header for CSV downloads."""
    suffix = f"-{as_of}" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", as_of) else ""
    if watchlist_name:
        clean_utf8_name = _UNSAFE_FILENAME_RE.sub("_", watchlist_name).strip(" ._")[:60] or "watchlist"
        ascii_slug = re.sub(r"[^A-Za-z0-9_-]+", "-", clean_utf8_name).strip("-")
        ascii_part = f"-{ascii_slug}" if ascii_slug else ""
        ascii_filename = f"watchlist-{market}{ascii_part}{suffix}.csv"
        utf8_filename = f"watchlist-{market}-{clean_utf8_name}{suffix}.csv"
    else:
        ascii_filename = f"watchlists-{market}{suffix}.csv"
        utf8_filename = ascii_filename
    return f"attachment; filename=\"{ascii_filename}\"; filename*=UTF-8''{quote(utf8_filename)}"
