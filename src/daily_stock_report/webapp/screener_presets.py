"""Validation, serialization, and owner-scoped persistence for ScreenerPreset."""

from __future__ import annotations

from datetime import date
import math
import re

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404

from daily_stock_report.momentum import Contraction, RangeLimit

from .api_common import ApiInputError, ServiceConflict, require_member, strict_bool, validate_display_name, validate_market
from .models import ScreenerPreset

MAX_PRESETS_PER_MARKET = 50
MAX_FILTERS = 80
ALLOWED_MARKETS = ("ALL", "TW", "US")
ALLOWED_KINDS = ("", "stock", "etf", "fund_other", "emerging")
ALLOWED_MODES = ("all", "strong", "minervini", "rs_high", "aligned")
ALLOWED_SORTS = (
    "strong_pr",
    "pr_desc",
    "ret1_desc",
    "ret1_asc",
    "ret5_desc",
    "ret20_desc",
    "vol_ratio_desc",
    "turnover_desc",
    "near_high_asc",
    "mcap_desc",
    "rs_gain_desc",
    "symbol_asc",
)
ALLOWED_PR_SCOPES = ("", "formal", "sample", "unknown")
ALLOWED_PR_MIN_OPS = ("gte", "gt")
ALLOWED_SCALE_MODES = ("linear", "log")
ALLOWED_SUB_MODES = ("benchmark", "rs", "rs_and_bench", "volume")
ALLOWED_FILTER_OPS = ("known", "unknown", "true", "false", "eq", "gte", "lte", "gt", "lt")
ALLOWED_CONFIG_KEYS = {
    "kind",
    "mode",
    "sector_id",
    "sort_by",
    "pr_scope",
    "exchange",
    "pr_min_operator",
    "dual",
    "lock_lower",
    "lower_symbol",
    "scale_mode",
    "show_volume",
    "bars",
    "sub_mode",
    "filters",
    "rs_compare",
    "high_days",
    "contraction",
    "range_limit",
}
ALLOWED_RS_COMPARE_KEYS = {"benchmark", "first", "second", "min_gain_pct", "require_non_decline"}


def validate_preset_market(raw: object) -> str:
    return validate_market(raw, ALLOWED_MARKETS)


def validate_preset_name(raw: object) -> str:
    return validate_display_name(raw)


def _bounded_str(val: object, max_len: int) -> str:
    if not isinstance(val, str) or len(val) > max_len or any(ord(ch) < 32 for ch in val):
        raise ApiInputError("invalid_preset_config", 400)
    return val


def _strict_bool(val: object) -> bool:
    return strict_bool(val, "invalid_preset_config")


def _finite_number(val: object) -> float:
    if type(val) not in (int, float) or not math.isfinite(float(val)):
        raise ApiInputError("invalid_preset_config", 400)
    return float(val)


def validate_preset_config(raw: object) -> dict:
    if not isinstance(raw, dict) or set(raw) - ALLOWED_CONFIG_KEYS:
        raise ApiInputError("invalid_preset_config", 400)

    kind = raw.get("kind", "")
    mode = raw.get("mode", "all")
    sector_id = _bounded_str(raw.get("sector_id", ""), 80)
    sort_by = raw.get("sort_by", "strong_pr")
    pr_scope = raw.get("pr_scope", "")
    exchange = _bounded_str(raw.get("exchange", ""), 40)
    pr_min_op = raw.get("pr_min_operator", "gte")
    scale_mode = raw.get("scale_mode", "linear")
    sub_mode = raw.get("sub_mode", "benchmark")
    bars = raw.get("bars", 126)

    if (
        kind not in ALLOWED_KINDS
        or mode not in ALLOWED_MODES
        or sort_by not in ALLOWED_SORTS
        or pr_scope not in ALLOWED_PR_SCOPES
        or pr_min_op not in ALLOWED_PR_MIN_OPS
        or scale_mode not in ALLOWED_SCALE_MODES
        or sub_mode not in ALLOWED_SUB_MODES
        or type(bars) is not int
        or not (10 <= bars <= 1000)
    ):
        raise ApiInputError("invalid_preset_config", 400)

    dual = _strict_bool(raw.get("dual", True))
    lock_lower = _strict_bool(raw.get("lock_lower", True))
    lower_symbol = _bounded_str(raw.get("lower_symbol", ""), 40)
    show_volume = _strict_bool(raw.get("show_volume", True))

    raw_filters = raw.get("filters", [])
    if not isinstance(raw_filters, list) or len(raw_filters) > MAX_FILTERS:
        raise ApiInputError("invalid_preset_config", 400)
    filters = []
    for item in raw_filters:
        if not isinstance(item, dict) or not {"key", "op"} <= set(item) or set(item) - {"key", "op", "value"}:
            raise ApiInputError("invalid_preset_config", 400)
        fkey = item["key"]
        fop = item["op"]
        if not isinstance(fkey, str) or not re.fullmatch(r"[a-z0-9_]{1,64}", fkey) or fop not in ALLOWED_FILTER_OPS:
            raise ApiInputError("invalid_preset_config", 400)
        entry: dict[str, object] = {"key": fkey, "op": fop}
        if fop == "eq":
            entry["value"] = _bounded_str(item.get("value"), 40)
            if not entry["value"]:
                raise ApiInputError("invalid_preset_config", 400)
        elif fop in ("gte", "lte", "gt", "lt"):
            entry["value"] = _finite_number(item.get("value"))
        elif item.get("value") is not None:
            raise ApiInputError("invalid_preset_config", 400)
        filters.append(entry)

    high_days = raw.get("high_days")
    if high_days is not None and (type(high_days) is not int or not 2 <= high_days <= 1000):
        raise ApiInputError("invalid_preset_config", 400)
    contraction = raw.get("contraction")
    if contraction is not None:
        try:
            Contraction(**contraction)
        except (ValueError, TypeError):
            raise ApiInputError("invalid_preset_config", 400) from None

    range_limit = raw.get("range_limit")
    if range_limit is not None:
        try:
            RangeLimit(**range_limit)
        except (ValueError, TypeError):
            raise ApiInputError("invalid_preset_config", 400) from None

    rs_raw = raw.get("rs_compare")
    rs_compare = None
    if rs_raw is not None:
        if not isinstance(rs_raw, dict) or set(rs_raw) - ALLOWED_RS_COMPARE_KEYS:
            raise ApiInputError("invalid_preset_config", 400)
        bench = _bounded_str(rs_raw.get("benchmark", ""), 40).strip()
        first_s = rs_raw.get("first", "")
        second_s = rs_raw.get("second", "")
        if (
            not bench
            or not isinstance(first_s, str)
            or not isinstance(second_s, str)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", first_s)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", second_s)
        ):
            raise ApiInputError("invalid_preset_config", 400)
        try:
            d1, d2 = date.fromisoformat(first_s), date.fromisoformat(second_s)
        except ValueError:
            raise ApiInputError("invalid_preset_config", 400) from None
        if d1 >= d2:
            raise ApiInputError("invalid_preset_config", 400)
        min_gain_raw = rs_raw.get("min_gain_pct")
        min_gain = None
        if min_gain_raw is not None:
            min_gain = _finite_number(min_gain_raw)
            if not (-100.0 <= min_gain <= 10000.0):
                raise ApiInputError("invalid_preset_config", 400)
        req_non_dec = _strict_bool(rs_raw.get("require_non_decline", False))
        rs_compare = {
            "benchmark": bench,
            "first": first_s,
            "second": second_s,
            "min_gain_pct": min_gain,
            "require_non_decline": req_non_dec,
        }

    return {
        "kind": kind,
        "mode": mode,
        "sector_id": sector_id,
        "sort_by": sort_by,
        "pr_scope": pr_scope,
        "exchange": exchange,
        "pr_min_operator": pr_min_op,
        "dual": dual,
        "lock_lower": lock_lower,
        "lower_symbol": lower_symbol,
        "scale_mode": scale_mode,
        "show_volume": show_volume,
        "bars": bars,
        "sub_mode": sub_mode,
        "filters": filters,
        "rs_compare": rs_compare,
        "high_days": high_days,
        "contraction": contraction,
        "range_limit": range_limit,
    }


def preset_data(preset: ScreenerPreset) -> dict[str, object]:
    return {
        "id": str(preset.id),
        "market": preset.market,
        "name": preset.name,
        "is_default": preset.is_default,
        "config": preset.config,
        "updated_at": preset.updated_at.isoformat(),
    }


def list_owner_presets(user, *, market: str | None = None, include_shared: bool = False) -> list[ScreenerPreset]:
    member = require_member(user)
    qs = ScreenerPreset.objects.filter(owner=member)
    if market is not None:
        m = validate_preset_market(market)
        if include_shared and m != "ALL":
            qs = qs.filter(Q(market=m) | Q(market="ALL"))
        else:
            qs = qs.filter(market=m)
    return list(qs)


def get_owner_preset(user, preset_id, *, lock: bool = False) -> ScreenerPreset:
    member = require_member(user, lock=lock)
    qs = ScreenerPreset.objects.select_for_update() if lock else ScreenerPreset.objects
    preset = qs.filter(pk=preset_id).first()
    if preset is None:
        raise Http404
    if preset.owner_id != member.pk:
        raise PermissionDenied
    return preset


def create_owner_preset(user, *, market: object, name: object, config: object, is_default: object) -> ScreenerPreset:
    m = validate_preset_market(market)
    n = validate_preset_name(name)
    cfg = validate_preset_config(config)
    default_flag = _strict_bool(is_default)
    with transaction.atomic():
        member = require_member(user, lock=True)
        if ScreenerPreset.objects.filter(owner=member, market=m).count() >= MAX_PRESETS_PER_MARKET:
            raise ServiceConflict("preset_limit_reached", "已達本市場預設組合上限。")
        if default_flag:
            ScreenerPreset.objects.filter(owner=member, market=m, is_default=True).update(is_default=False)
        try:
            return ScreenerPreset.objects.create(owner=member, market=m, name=n, config=cfg, is_default=default_flag)
        except IntegrityError:
            raise ServiceConflict("duplicate_preset_name", "此組合名稱已存在。") from None


def update_owner_preset(user, preset_id, *, name: object, config: object, is_default: object) -> ScreenerPreset:
    n = validate_preset_name(name)
    cfg = validate_preset_config(config)
    default_flag = _strict_bool(is_default)
    with transaction.atomic():
        preset = get_owner_preset(user, preset_id, lock=True)
        if default_flag:
            ScreenerPreset.objects.filter(owner=preset.owner, market=preset.market, is_default=True).exclude(
                pk=preset.pk
            ).update(is_default=False)
        preset.name = n
        preset.config = cfg
        preset.is_default = default_flag
        try:
            preset.save(update_fields=["name", "config", "is_default", "updated_at"])
        except IntegrityError:
            raise ServiceConflict("duplicate_preset_name", "此組合名稱已存在。") from None
        return preset


def delete_owner_preset(user, preset_id) -> str:
    with transaction.atomic():
        preset = get_owner_preset(user, preset_id, lock=True)
        deleted_id = str(preset.id)
        preset.delete()
        return deleted_id
