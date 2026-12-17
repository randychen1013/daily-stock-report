"""Extract exact, dated terms from the two exchanges' public event reports."""
from datetime import date
from decimal import Decimal
from fractions import Fraction
import html
import re
from urllib.parse import urlencode

from .acquisition_io import strict_json
from .tw_daily_batch import taiwan_roc_to_iso
from .tw_reconciliation import capital_action


def number(value):
    raw = str(value).strip().split()[0]
    if not re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", raw) or len(raw) > 32:
        raise ValueError("Invalid numeric terms")
    return format(Decimal(raw.replace(",", "")).normalize(), "f")


def _day(value):
    iso = taiwan_roc_to_iso(str(value).strip().replace(".", "/"))
    if not iso:
        raise ValueError("Missing exchange day")
    return iso


def split_notices(payload):
    if (payload.get("stat") != "OK" or payload.get("fields", [])[:6] != [
            "停止買賣日期", "ETF代號", "名稱", "分割(反分割)", "恢復買賣日期", "分割(反分割)比率"]):
        raise ValueError("Unknown split notice")
    result = {}
    for row in payload["data"]:
        key = _day(row[4]), row[1].strip()
        value = _day(row[0]), number(row[5])
        if not re.fullmatch(r"[0-9A-Z]{4,8}", key[1]) or key in result or value[0] >= key[0] or Fraction(value[1]) <= 0:
            raise ValueError("Invalid split notice")
        result[key] = value
    return result


def emerging_halts(page):
    records = []
    dated = False
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", page, re.I | re.S):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)
        if len(cells) != 4 or not taiwan_roc_to_iso(cells[0].strip()):
            continue
        dated = True
        match = re.search(r"(\d{3}\.\d{2}\.\d{2}).*?興櫃公司.*?\(([0-9A-Z]{4,8})\).*?(減資|分割|面額變更)", cells[3])
        if match:
            records.append((_day(match[1]), match[2]))
    if not dated:
        raise ValueError("Missing emerging-market notices")
    return records


def _detail(get, report, row, symbol, day):
    rights = report == "twse_rights"
    key, stamp = (part.strip() for part in row[11 if rights else 10].split(","))
    if key != symbol or not re.fullmatch(r"\d{8}", stamp) or (
            rights and stamp != day.replace("-", "")) or date.fromisoformat(stamp) > date.fromisoformat(day):
        raise ValueError("Detail identity mismatch")
    api, arg = ("exRight/TWT49UDetail", "T1") if rights else ("reducation/TWTAVUDetail", "FILE_DATE")
    query = urlencode({"STK_NO": symbol, arg: stamp, "response": "json"})
    detail = strict_json(get(f"https://www.twse.com.tw/rwd/zh/{api}?{query}"))
    fields = detail["fields"]
    if str(detail["stat"]).lower() != "ok" or len(detail["data"]) != 1 or len(fields) != 12:
        raise ValueError("Missing exchange detail")
    info = detail["data"][0]
    if len(info) != 12 or info[0].strip() != symbol or info[1].strip() != row[2].strip():
        raise ValueError("Detail ticker mismatch")
    if rights:
        if not all(label in fields[pos] for pos, label in (
                (2, "現金股利"), (4, "無償配股"), (6, "現金增資"), (7, "認購金額"), (10, "原股東認購"), (11, "每千股認購"))):
            raise ValueError("Unrecognized subscription detail")
    elif "換發新股票" not in fields[3] or "退還股款" not in fields[4] or "現金增資" not in fields[6]:
        raise ValueError("Unrecognized reduction detail")
    return info


def extract_terms(report, row, fields, day, symbol, get, notices):
    """Validate the independently reported reference, never derive ratios from it."""
    cash = Fraction(0)
    prior = number(row[3 if report != "twse_etf_split" else 4])
    ref = Fraction(number(row[4 if report != "twse_etf_split" else 5]))
    if report == "twse_rights":
        if fields[3:5] != ["除權息前收盤價", "除權息參考價"] or fields[11] != "詳細資料":
            raise ValueError("Unexpected rights columns")
        info = _detail(get, report, row, symbol, day)
        if Fraction(number(info[5])):
            raise ValueError("Unsupported employee stock distribution")
        cash = Fraction(number(info[2]))
        args = ("", *(number(info[i]) for i in (4, 6, 7, 10, 11)))
    elif report == "tpex_rights":
        if fields[13:21] != ["現金股利", "每仟股無償配股", "現金增資股數", "現金增資認購價", "公開承銷股數",
                              "員工認購股數", "原股東認購股數", "按持股比例仟股認購"]:
            raise ValueError("Unexpected subscription fields")
        cash = Fraction(number(row[13]))
        args = ("", *(number(row[i]) for i in (14, 15, 16, 19, 20)))
    elif report == "twse_reduction":
        info = _detail(get, report, row, symbol, day)
        if Fraction(number(info[6])) or Fraction(number(info[5])):
            raise ValueError("Concurrent capital actions require review")
        args = (_day(info[2]), number(info[3]), number(info[4]))
    elif report in ("tpex_reduction", "tpex_par"):
        values = dict(re.findall(r"<th>([^<]+)</th><td>([^<]+)</td>", html.unescape(row[-1])))
        halt = _day(values["停止買賣日期:"])
        if _day(values["恢復買賣日期:"]) != day or not values["股票代號/股票名稱:"].startswith(symbol + "\xa0"):
            raise ValueError("Reduction detail mismatch")
        if report == "tpex_reduction":
            rate = values["現金增資配股率:"].strip()
            if rate != "NA" and Fraction(number(rate)):
                raise ValueError("Combined subscription requires review")
            args = (halt, number(values["每壹仟股換發新股票:"]), number(values["每股退還股款:"]))
        else:
            args = (halt, number(values["變更股票面額換股率:"]))
    elif report == "twse_etf_split":
        args = notices[day, symbol]
    elif report == "twse_par":
        api = "https://www.twse.com.tw/rwd/zh/change/TWTB7U?"
        data = strict_json(get(api + urlencode({"startDate": row[-1].split(",")[1].strip(),
                                               "endDate": day.replace("-", ""), "response": "json"})))
        if data["stat"] != "OK" or data["fields"][4] != "變更股票面額換股率":
            raise ValueError("Missing par change")
        notice, = [r for r in data["data"] if r[1].strip() == symbol and _day(r[3]) == day]
        args = _day(notice[0]), number(notice[4])
    else:
        raise ValueError("Unknown event")
    terms = (report, day, prior, *args)
    action = capital_action(symbol, terms)
    reference = Fraction(prior) * action.factor
    if report.endswith("_rights"):
        _, bonus, total, _, owners, rate = args
        shares = Fraction(total) * Fraction(rate) / Fraction(owners) if Fraction(total) else 0
        reference -= cash * 1000 / (1000 + Fraction(bonus) + shares)
    if ref <= 0 or abs(reference - ref) > Fraction(1, 100):
        raise ValueError("Reference price mismatch")
    return terms
