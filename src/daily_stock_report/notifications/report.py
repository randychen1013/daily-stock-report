"""Pure report projection of a saved result; no transport or recalculation."""

from dataclasses import dataclass
from datetime import date, datetime
import json
from uuid import UUID


class ReportError(ValueError):
    """The saved data cannot produce an unambiguous bounded report."""


def _label(value, limit=1000):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(ord(char) < 32 or 127 <= ord(char) <= 159 or 0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise ReportError("Invalid report label")
    return value


@dataclass(frozen=True)
class Report:
    subject: str
    text: str

    def __post_init__(self):
        _label(self.subject, 200)
        if (not isinstance(self.text, str) or not self.text or
                any((ord(char) < 32 and char != '\n') or 127 <= ord(char) <= 159 or
                    0xD800 <= ord(char) <= 0xDFFF for char in self.text)):
            raise ReportError("Unsafe report text")
        if len(self.text.encode()) > 1024 * 1024:
            raise ReportError("Report exceeds one MiB")


def _symbols(value):
    if not isinstance(value, list):
        raise ReportError("Invalid symbols")
    result = tuple(_label(symbol, 32) for symbol in value)
    if len(set(result)) != len(result):
        raise ReportError("Duplicated symbols")
    return result


def validate_result_provenance(result):
    """Reject conflicting nested sources and missing original RS row sets.

    This checks projection consistency, not a provider's truth or licence.
    """
    try:
        base = result['base_report']
        if not isinstance(base, dict) or base['schema_version'] not in ('1', '2'):
            raise ReportError("Missing source report")
        for field in ('snapshot_id', 'is_demo', 'price_basis', 'cutoff', 'mode', 'scope'):
            if type(base[field]) is not type(result[field]) or base[field] != result[field]:
                raise ReportError("Conflicting source reports")
        if type(result['is_demo']) is not bool or result['mode'] not in ('offline_validation', 'local_research'):
            raise ReportError("Invalid source mode")
        cutoff = datetime.fromisoformat(result['cutoff'])
        if cutoff.utcoffset() is None:
            raise ReportError("Missing cutoff timezone")
        markets, base_markets = result['markets'], base['markets']
        for collection in (markets, base_markets):
            if (not isinstance(collection, list) or len(collection) != 2
                    or {market['market'] for market in collection} != {'TW', 'US'}):
                raise ReportError("Invalid source markets")
        originals = {market['market']: market for market in base_markets}
        for market in markets:
            original = originals[market['market']]
            day = date.fromisoformat(market['as_of'])
            if day.isoformat() != market['as_of'] or original['as_of'] != market['as_of']:
                raise ReportError("Conflicting market dates")
            rows, original_rows = market['securities'], original['securities']
            if not isinstance(rows, list) or not isinstance(original_rows, list):
                raise ReportError("Missing source rows")
            if set(_symbols([row['symbol'] for row in rows])) != set(_symbols([row['symbol'] for row in original_rows])):
                raise ReportError("Conflicting security sets")
    except (TypeError, ValueError, KeyError, AttributeError) as error:
        if isinstance(error, ReportError):
            raise
        raise ReportError("Invalid source report") from None


def _market_lines(market, base):
    name = {"TW": "台股", "US": "美股"}[market["market"]]
    lines = ["", f"{name} · 行情日 {_label(market['as_of'], 10)}"]
    if market["status"] == "incomplete":
        if market["matched_symbols"] is not None:
            raise ReportError("Incomplete market has final matches")
        lines.append("清單未定：必要資料或低點確認未齊，不代表0檔。")
        return lines
    if market["status"] != "complete":
        raise ReportError("Invalid market status")
    matched, unresolved = _symbols(market["matched_symbols"]), _symbols(market["unresolved_symbols"])
    rows = market["securities"]
    if not isinstance(rows, list) or len({row["symbol"] for row in rows}) != len(rows):
        raise ReportError("Invalid result rows")
    if (set(matched) != {row["symbol"] for row in rows if row["matches"] is True}
            or set(unresolved) != {row["symbol"] for row in rows if row["matches"] is None}
            or any(row["matches"] is not None and type(row["matches"]) is not bool for row in rows)):
        raise ReportError("Ambiguous result matches")
    details = {row["symbol"]: row for row in base.get("securities", [])}
    lines.append(f"已確認符合 {len(matched)} 檔")
    for symbol in matched:
        row = details[symbol]
        rs = row["rs"]
        if rs is not None and (type(rs) is not int or not 1 <= rs <= 99):
            raise ReportError("Invalid RS")
        periods = row["periods"]
        if (not isinstance(periods, list) or any(type(p) is not int or p not in (63, 126, 189, 252) for p in periods)
                or periods != sorted(set(periods))):
            raise ReportError("Invalid RS periods")
        label = '/'.join(map(str, periods)) or '—'
        lines.append(f"- {symbol} · RS {rs if rs is not None else '—'} · 期間 {label} 交易日"
                     + ("（部分期間，權重已歸一化）" if periods and row.get("short_history") else ""))
    if unresolved:
        lines.append("仍未能判斷：" + '、'.join(unresolved) + "；不可當作全部不符合。")
    return lines


def build_report(*, run_id, name, revision, run_day, build_ref, result):
    try:
        identifier = str(UUID(str(run_id)))
        name, build_ref = _label(name, 80), _label(build_ref, 64)
        if type(revision) is not int or revision < 1 or type(run_day) is not date or not isinstance(result, dict):
            raise ReportError("Invalid report metadata")
        # Bound and validate before traversing, including non-finite JSON values.
        encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
        if len(encoded.encode()) > 1024 * 1024:
            raise ReportError("Result exceeds one MiB")
        status = result["status"]
        labels = {"complete": "已完成", "incomplete": "等待確認", "data_unavailable": "資料未就緒"}
        if status not in labels:
            raise ReportError("Invalid status")
        subject = f"{name} · {run_day.isoformat()} · {labels[status]}"
        lines = [subject, f"設定第{revision}版 · 執行日 {run_day.isoformat()}",
                 "執行日不是行情日期；請以各市場行情日與截止時間為準。", f"執行識別 {identifier} · 程式版本 {build_ref}",
                 "來源：" + _label(result.get("source_name", "資料來源尚未就緒"))]
        if status == "data_unavailable":
            lines.append("資料未就緒：" + _label(result.get("message", "目前無法確認股票清單。")))
            return Report(subject, '\n'.join(lines) + '\n')
        validate_result_provenance(result)
        if type(result["is_demo"]) is not bool or result["preview_version"] != "1":
            raise ReportError("Invalid report source")
        lines.extend(["來源識別：" + _label(result["source_snapshot_id"], 512),
                      "資料截止：" + _label(result["cutoff"], 64), "價格口徑：" + _label(result["price_basis"], 80),
                      "母體：快照宣告的股票池；不是全市場完整性驗證。"])
        if result["is_demo"]:
            lines.append("合成示範資料，非真實行情。")
        if result.get("mode") == "local_research":
            lines.append("僅本機非商業研究樣本；非全市場排名，價格調整與日曆未獨立核實，取得時間不是歷史發布時間。")
        markets = result["markets"]
        if (not isinstance(markets, list) or len(markets) != 2 or
                {market["market"] for market in markets} != {"TW", "US"} or
                (status == "incomplete") != any(market["status"] == "incomplete" for market in markets)):
            raise ReportError("Invalid markets")
        base = {market["market"]: market for market in result.get("base_report", {}).get("markets", [])}
        for market in sorted(markets, key=lambda m: m["market"]):
            lines.extend(_market_lines(market, base.get(market["market"], {})))
        return Report(subject, '\n'.join(lines) + '\n')
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as error:
        if isinstance(error, ReportError):
            raise
        raise ReportError("The saved result cannot be represented safely") from None
