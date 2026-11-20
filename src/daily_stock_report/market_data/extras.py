"""Private caching and loading for TW ETFs/emerging stocks and US Yuanta sub-brokerage instruments."""

from __future__ import annotations

from collections.abc import Mapping, Sequence, Set as AbstractSet
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit

from ..web_bundle import ExtraInstrument
from .acquisition_io import (
    ProviderHTTPError,
    RawClient,
    cache_response,
    load_private,
    read_cached_response,
    save_private_json,
    strict_json,
)
from .sector_taxonomy import TW_EXCHANGE_INDUSTRIES, build_tw_sector_taxonomy
from .us_verification_fetch import ORIGIN, TICKER_PATH

US_ETF_EXCHANGES: dict[str, tuple[str, str]] = {
    "XNAS": ("us_etf_nasdaq", "Nasdaq ETF"),
    "XNYS": ("us_etf_nyse", "NYSE ETF"),
    "ARCX": ("us_etf_arca", "NYSE Arca ETF"),
    "BATS": ("us_etf_bats", "Cboe BZX ETF"),
    "XASE": ("us_etf_amex", "NYSE American ETF"),
}

YUANTA_US_EXCHANGES: tuple[str, ...] = tuple(US_ETF_EXCHANGES)
YUANTA_US_ASSET_KIND_MAP: dict[str, str] = {
    "CS": "common_stock",
    "ADRC": "adr",
    "OS": "common_stock",
    "ETF": "etf",
    "ETV": "etv",
    "ETS": "ets",
    "ETN": "etn",
    "FUND": "fund",
    "SP": "sp",
    "PFD": "pfd",
}
YUANTA_US_NON_EQUITY_TYPES: tuple[str, ...] = ("ETF", "ETV", "ETS", "ETN", "FUND", "SP", "PFD")
YUANTA_US_EXCLUDED_TYPES: frozenset[str] = frozenset({"WARRANT", "UNIT", "RIGHT"})
US_SUBBROKERAGE_ASSET_SECTORS: dict[str, tuple[str, str]] = {
    "etv": ("us_etp_commodity", "商品／其他 ETP"),
    "ets": ("us_etp_commodity", "商品／其他 ETP"),
    "etn": ("us_etn", "ETN 指數投資證券"),
    "fund": ("us_cef_fund", "封閉式與投資信託基金"),
    "pfd": ("us_preferred_stock", "特別股"),
    "sp": ("us_structured_note", "結構債／特別固定收益"),
}
PROHIBITED_US_LEVERAGED_SYMBOLS: frozenset[str] = frozenset({
    # Explicit verified >2x long & >1x inverse ETFs/ETNs/ETVs prohibited for Taiwan non-PI sub-brokerage.
    "BERZ", "BIS", "BNKD", "BNKU", "BULZ", "BZQ", "CURE", "DFEN", "DPST", "DRN", "DRV",
    "DUG", "DUSL", "DXD", "EDC", "EDZ", "EEV", "EFU", "EPV", "ERY", "EURL", "EWV",
    "FAS", "FAZ", "FNGD", "FNGU", "FXP", "GDXD", "GDXU", "HIBL", "HIBS", "JDST", "JNUG",
    "KOLD", "KORU", "LABD", "LABU", "MEXX", "MIDU", "MZZ", "NAIL", "NRGD", "NRGU", "NVDS",
    "OILD", "OILU", "PST", "QID", "RETL", "REW", "RXD", "SCC", "SCO", "SDD", "SDOW", "SDP",
    "SDS", "SIJ", "SKF", "SMDD", "SMN", "SOXL", "SOXS", "SPXL", "SPXS", "SPXU", "SQQQ",
    "SRTY", "TBT", "TECL", "TECS", "TMF", "TMV", "TNA", "TPOR", "TQQQ", "TWM", "TYD", "TYO",
    "TZA", "UDOW", "UMDD", "UPRO", "URTY", "UTSL", "WANT", "WEBL", "WEBS", "WTID", "WTIU",
    "YANG", "YINN", "ZSL",
})

_PROHIBITED_GT2X_LONG_RE = re.compile(
    r"(ultrapro|\btriple\s+(?:bull|bear|long|short|inverse|leveraged|daily)\b"
    r"|(?:^|[\s\-(+/])(?:2\.5|3(?:\.0+)?|4(?:\.0+)?|5(?:\.0+)?)x\b)",
    re.I,
)
_PROHIBITED_GT1X_INV_RE = re.compile(
    r"((?:^|[\s(+/])-\s*(?:1\.\d+|[2-9](?:\.\d+)?)\s*x\b"
    r"|(?:^|[\s(+/])(?:1\.\d+|[2-9](?:\.\d+)?)\s*x\s*(?:short|bear|inverse)\b"
    r"|\b(?:short|bear|inverse)\s*(?:1\.\d+|[2-9](?:\.\d+)?)\s*x\b"
    r"|\bdouble\s+(?:short|bear|inverse)\b)",
    re.I,
)
_BOND_ULTRASHORT_RE = re.compile(
    r"\b(?:bond|income|municipal|tax-free|treasury|duration|maturity|cash|liquidity|govt|government|credit|fixed\s+income|floating|accumulator|tips)\b",
    re.I,
)
_LEVERAGED_ASSET_TYPES: frozenset[str] = frozenset({"ETF", "ETV", "ETS", "ETN", "FUND"})

_US_ETF_LEVERAGED_RE = re.compile(
    r"\b(?:1\.5x|1\.75x|2x|3x|bull|bear|inverse|ultra(?:short|long)?|leveraged|daily\s+target|"
    r"(?:1x|daily)\s+short|proshares\s+short)\b|-\s*[12]x\b",
    re.I,
)
_US_ETF_OPTION_DIV_RE = re.compile(
    r"\b(?:covered\s+call|option\s+income|premium\s+income|yield\s+premium|weeklypay|buywrite|yieldmax|"
    r"dividend|equity\s+income)\b",
    re.I,
)
_US_ETF_BOND_RE = re.compile(
    r"\b(?:bond|bonds|treasury|treasuries|t-bill|fixed\s+income|municipal|muni|aggregate|corporate|high\s+yield|"
    r"floating\s+rate|senior\s+loan|mbs|clo|tips|credit|duration|target\s+maturity|ultrashort|short[- ]term\s+govt|"
    r"money\s+market|sovereign|convertible|interest\s+rate)\b",
    re.I,
)
_US_ETF_INCOME_RE = re.compile(r"\bincome\b", re.I)
_US_ETF_COMMODITY_RE = re.compile(
    r"\b(?:gold|silver|platinum|palladium|copper|crude\s+oil|natural\s+gas|commodity|commodities|"
    r"bitcoin|ethereum|ether|crypto|blockchain|digital\s+asset|currency|uranium|agriculture|carbon)\b",
    re.I,
)
_US_ETF_SECTOR_RE = re.compile(
    r"\b(?:technology|tech|semiconductor|cybersecurity|artificial\s+intelligence|ai|robotics|cloud|software|"
    r"biotech|biotechnology|biorevolution|healthcare|health\s+care|health\s+innovation|pharma|pharmaceuticals?|"
    r"genomics?|life\s+sciences|financials?|bank|banks|insurance|energy|oil|clean\s+energy|solar|nuclear|water|"
    r"industrials?|aerospace|defense|materials?|metals?|mining|real\s+estate|reit|utilities|consumer|retail|"
    r"communications?|media|leisure|entertainment|homebuilders|transportation|infrastructure|fintech|esports|space|quantum)\b",
    re.I,
)
_US_ETF_INTL_RE = re.compile(
    r"\b(?:international|global|world|all-world|ex-us|eafe|emerging\s+markets?|developed\s+markets?|europe|eurozone|asia|"
    r"pacific|china|japan|india|taiwan|korea|brazil|mexico|canada|uk|germany|poland|ireland|uae|latam|latin\s+america|"
    r"foreign|ftse\s+developed|msci\s+(?!usa\b|u\.?s\.?\b))\b",
    re.I,
)
_US_ETF_BROAD_RE = re.compile(
    r"\b(?:s&p\s*500|s&p\s*400|s&p\s*600|midcap|smallcap|small/mid|smid|nasdaq|qqq|russell|dow\s+jones|total\s+stock|"
    r"total\s+market|large[- ]cap|mid[- ]cap|small[- ]cap|growth|value|momentum|quality|low\s+volatility|equal\s+weight|"
    r"core\s+u\.?s\.?|u\.?s\.?\s+equity|us\s+equity|u\.?s\.?\s+etf|us\s+etf|spdr\s+s&p|equity\s+etf|active\s+equity|"
    r"multi-factor|moat|cash\s+flow|garp|buffer|defined\s+outcome|tactical|market\s+neutral)\b",
    re.I,
)

_TW_ETF_LEV_RE = re.compile(r"正2|反1|槓桿|反向")
_TW_ETF_BOND_RE = re.compile(r"債|公債|美債|投等|非投|公司債|金融債|國庫券")
_TW_ETF_DIV_RE = re.compile(r"高股息|高息|優息|股利|息收|配息|收益|填息|低波")
_TW_ETF_INTL_RE = re.compile(
    r"美|日|中|港|滬|深|陸|歐|亞|印度|越南|全球|跨國|S&P|那斯達克|NASDAQ|費城|費半|道瓊|日經|恆生|"
    r"太空|氫|基因|石油|黃金|黃豆|期|標普|新興",
    re.I,
)
_TW_ETF_SECTOR_RE = re.compile(
    r"科技|半導體|5G|AI|電子|關鍵|通訊|金融|綠能|生技|工業|中小|動能|電動車|車用|機器人|航太|衛星",
    re.I,
)


def classify_us_etf_sector(symbol: str, name: str, ex_code: str) -> tuple[str, str]:
    """Classify a US ETF by leverage, income/bond, asset class, or equity theme."""
    text = f"{symbol} {name}".strip()
    if _US_ETF_LEVERAGED_RE.search(text):
        return ("us_etf_leveraged_inv", "槓桿與反向 ETF (Leveraged & Inverse)")
    if _US_ETF_OPTION_DIV_RE.search(text):
        return ("us_etf_income_options", "高股息與選擇權收益 ETF (Income & Covered Call)")
    if _US_ETF_BOND_RE.search(text):
        return ("us_etf_fixed_income", "債券與固定收益 ETF (Bond & Fixed Income)")
    if _US_ETF_INCOME_RE.search(text):
        return ("us_etf_income_options", "高股息與選擇權收益 ETF (Income & Covered Call)")
    if _US_ETF_COMMODITY_RE.search(text):
        return ("us_etf_commodity_fx", "商品、貴金屬與加密資產 ETF (Commodity & Crypto)")
    if _US_ETF_SECTOR_RE.search(text):
        return ("us_etf_tech_thematic", "科技與產業主題 ETF (Sector & Thematic)")
    if _US_ETF_INTL_RE.search(text):
        return ("us_etf_intl_equity", "國際與新興市場 ETF (International & Emerging)")
    if _US_ETF_BROAD_RE.search(text):
        return ("us_etf_us_equity", "美股大盤與風格因子 ETF (US Broad & Factor)")
    return US_ETF_EXCHANGES.get(ex_code, ("us_etf_other", "其他美股 ETF"))


def classify_tw_etf_sector(symbol: str, name: str, exchange: str = "") -> tuple[str, str]:
    """Classify a TW ETF by leverage/bond/dividend/international/sector theme."""
    sym = str(symbol or "").strip().upper()
    text = str(name or "").strip()
    if sym.endswith(("L", "R")) or _TW_ETF_LEV_RE.search(text):
        return ("tw_etf_leveraged_inv", "台股槓桿與反向 ETF")
    if sym.endswith("B") or _TW_ETF_BOND_RE.search(text):
        return ("tw_etf_bond", "台股債券 ETF")
    if _TW_ETF_DIV_RE.search(text):
        return ("tw_etf_dividend", "台股高股息與收益 ETF")
    if _TW_ETF_INTL_RE.search(text):
        return ("tw_etf_intl_thematic", "海外與原物料主題 ETF")
    if _TW_ETF_SECTOR_RE.search(text):
        return ("tw_etf_tech_sector", "台股科技與產業 ETF")
    return ("tw_etf_broad", "台股大盤與市值型 ETF")


def load_us_filter_overrides(*directories: Path) -> dict[str, set[str]]:
    """Load optional local allow/deny ticker overrides from yuanta-us-filter-overrides.json."""
    allow: set[str] = set()
    deny: set[str] = set()
    for base in directories:
        if base is None:
            continue
        path = Path(base) / "yuanta-us-filter-overrides.json"
        if not (path.exists() and path.is_file() and not path.is_symlink()):
            continue
        payload = strict_json(load_private(path))
        if not isinstance(payload, dict):
            raise ValueError(f"Invalid override format in {path.name}")
        for target_set, key in ((allow, "allow"), (deny, "deny")):
            raw = payload.get(key) or ()
            if isinstance(raw, list):
                target_set.update(str(item).strip().upper() for item in raw if str(item).strip())
    return {"allow": allow, "deny": deny}


def is_prohibited_us_leveraged_etp(
    symbol: str,
    name: str,
    asset_type: str | None = None,
    *,
    overrides: Mapping[str, Collection[str]] | None = None,
) -> tuple[bool, str | None]:
    """Enforce Taiwan non-PI sub-brokerage limits (>2x long and >1x inverse ETPs excluded)."""
    sym = symbol.strip().upper()
    allow_set = {str(s).strip().upper() for s in (overrides or {}).get("allow", ())}
    deny_set = {str(s).strip().upper() for s in (overrides or {}).get("deny", ())}
    if sym in deny_set:
        return True, "user_denied"
    if sym in allow_set:
        return False, None
    if sym in PROHIBITED_US_LEVERAGED_SYMBOLS:
        return True, "prohibited_symbol"
    norm_type = (asset_type or "ETF").strip().upper()
    if norm_type not in _LEVERAGED_ASSET_TYPES:
        return False, None
    clean_name = name or ""
    if _PROHIBITED_GT2X_LONG_RE.search(clean_name):
        if re.search(r"\b(short|bear|inverse)\b|-\s*[2345]x", clean_name, re.I):
            return True, "inverse_gt_1x"
        return True, "leveraged_gt_2x"
    if _PROHIBITED_GT1X_INV_RE.search(clean_name):
        return True, "inverse_gt_1x"
    if "ultrashort" in clean_name.lower():
        # ProShares UltraShort is always -2x inverse; unleveraged ultrashort bond ETFs stay allowed.
        if "proshares" in clean_name.lower() or not _BOND_ULTRASHORT_RE.search(clean_name):
            return True, "inverse_gt_1x"
    return False, None


DEFAULT_PRIORITY_TW_ETFS: tuple[str, ...] = (
    "0050", "0056", "00878", "00919", "006208", "00713", "00929", "00940",
    "00631L", "00632R", "00679B", "00687B", "00830", "00757", "00881", "00891",
    "00900", "0051", "0052", "00662", "00733", "00935", "00939",
)
DEFAULT_PRIORITY_EMERGING: tuple[str, ...] = ("7924",)

_TW_INDUSTRY_NAME_TO_CODE = {
    **{name: code for code, name in TW_EXCHANGE_INDUSTRIES.items()},
    "其他": "20",
    "其他產業": "20",
    "農業科技": "33",
    "貿易百貨": "18",
    "金融業": "17",
    "觀光事業": "16",
}


def _private_dir(path: str | Path) -> Path:
    target = Path(path)
    if target.is_symlink():
        raise ValueError("Private cache directory must not be a symlink")
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    if target.stat().st_uid != os.getuid() or target.stat().st_mode & 0o077:
        raise ValueError("Private cache directory must remain user-private")
    return target


@contextmanager
def _extras_lock(directory: Path):
    fd = os.open(directory / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError("Extras acquisition is already running") from None
        yield


def _decode_cached_payload(path: Path) -> dict | None:
    if path.is_symlink() or not path.is_file():
        return None
    record = strict_json(load_private(path))
    if not isinstance(record, dict):
        return None
    if isinstance(record.get("raw_base64"), str):
        import base64

        payload = strict_json(base64.b64decode(record["raw_base64"]))
        return payload if isinstance(payload, dict) else None
    return record


def _next_us_etf_url(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        if not isinstance(value, str) or any(ord(c) < 33 for c in value):
            raise ValueError
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or parsed.netloc not in ("api.massive.com", "api.polygon.io")
            or parsed.path != TICKER_PATH
            or parsed.fragment
        ):
            raise ValueError
        pairs = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
        allowed = {"cursor", "limit", "market", "active", "type", "date", "sort", "order", "locale"}
        params = dict(pairs)
        if (
            len(params) != len(pairs)
            or set(params) - allowed
            or not params.get("cursor")
            or any(not val for _, val in pairs)
        ):
            raise ValueError
        return ORIGIN + TICKER_PATH + "?" + urlencode(pairs)
    except (TypeError, ValueError):
        raise ValueError("Invalid US ETF pagination URL") from None


def _validate_us_etf_page(payload: object) -> None:
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("Invalid US ETF reference response")
    _next_us_etf_url(payload.get("next_url"))


def _fetch_massive_ticker_pages(
    dest: Path,
    client: RawClient,
    *,
    prefix: str,
    params: Mapping[str, str],
) -> list[Path]:
    next_url: str | None = ORIGIN + TICKER_PATH + "?" + urlencode(dict(params))
    pages: list[Path] = []
    while next_url is not None:
        filename = f"{prefix}-{len(pages):03d}.json"
        payload = cache_response(client, filename, next_url, _validate_us_etf_page)
        pages.append(dest / filename)
        next_url = _next_us_etf_url(payload.get("next_url"))
    return pages


def fetch_us_etf_metadata(
    destination: str | Path,
    key: str,
    *,
    as_of: str | None = None,
    transport=None,
    sleep=time.sleep,
    clock=time.time,
) -> list[Path]:
    """Fetch paginated active US ETF reference records across all US exchanges."""
    dest = _private_dir(destination)
    params: dict[str, str] = {
        "type": "ETF",
        "market": "stocks",
        "locale": "us",
        "active": "true",
        "limit": "1000",
        "sort": "ticker",
        "order": "asc",
    }
    if as_of:
        params["date"] = as_of
    with _extras_lock(dest):
        client = RawClient(dest, key, transport, sleep, clock, provider="Massive")
        pages = _fetch_massive_ticker_pages(dest, client, prefix="tickers-etf", params=params)
        save_private_json(
            dest / "etf-manifest.json",
            {
                "schema": "us-etf-metadata-v1",
                "as_of": as_of,
                "pages": len(pages),
                "completed": True,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            replace=True,
        )
    return pages


def fetch_us_subbrokerage_metadata(
    destination: str | Path,
    key: str,
    *,
    as_of: str | None = None,
    exchanges: Sequence[str] = ("ARCX", "BATS"),
    transport=None,
    sleep=time.sleep,
    clock=time.time,
) -> list[Path]:
    """Fetch US ETF catalog plus active exchange listings (ARCX/BATS) for Yuanta sub-brokerage scope."""
    dest = _private_dir(destination)
    pages = list(
        fetch_us_etf_metadata(
            dest,
            key,
            as_of=as_of,
            transport=transport,
            sleep=sleep,
            clock=clock,
        )
    )
    ex_pages: list[Path] = []
    with _extras_lock(dest):
        client = RawClient(dest, key, transport, sleep, clock, provider="Massive")
        for ex in exchanges:
            ex_clean = ex.strip().upper()
            params: dict[str, str] = {
                "exchange": ex_clean,
                "market": "stocks",
                "locale": "us",
                "active": "true",
                "limit": "1000",
                "sort": "ticker",
                "order": "asc",
            }
            if as_of:
                params["date"] = as_of
            ex_pages.extend(
                _fetch_massive_ticker_pages(
                    dest,
                    client,
                    prefix=f"tickers-{ex_clean}",
                    params=params,
                )
            )
        save_private_json(
            dest / "subbrokerage-manifest.json",
            {
                "schema": "us-subbrokerage-metadata-v1",
                "as_of": as_of,
                "exchanges": list(exchanges),
                "pages": len(ex_pages),
                "completed": True,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            replace=True,
        )
    return pages + ex_pages


def is_us_etf_dir_complete_for_date(directory: str | Path | None, as_of: str) -> bool:
    """Return True when a US sub-brokerage/ETF cache directory is complete for ``as_of``."""
    if directory is None:
        return False
    cdir = Path(directory)
    if cdir.is_symlink() or not cdir.is_dir():
        return False
    sub_manifest_path = cdir / "subbrokerage-manifest.json"
    etf_manifest_path = cdir / "etf-manifest.json"
    if (
        not sub_manifest_path.is_file()
        or sub_manifest_path.is_symlink()
        or not etf_manifest_path.is_file()
        or etf_manifest_path.is_symlink()
    ):
        return False
    try:
        sub_m = strict_json(load_private(sub_manifest_path))
        etf_m = strict_json(load_private(etf_manifest_path))
    except ValueError:
        return False
    if (
        not isinstance(sub_m, dict)
        or not isinstance(etf_m, dict)
        or sub_m.get("schema") != "us-subbrokerage-metadata-v1"
        or etf_m.get("schema") != "us-etf-metadata-v1"
        or sub_m.get("completed") is not True
        or etf_m.get("completed") is not True
        or sub_m.get("as_of") != as_of
        or etf_m.get("as_of") != as_of
    ):
        return False
    etf_pages = etf_m.get("pages")
    if type(etf_pages) is not int or etf_pages < 1:
        return False
    for idx in range(etf_pages):
        p = cdir / f"tickers-etf-{idx:03d}.json"
        if not p.is_file() or p.is_symlink():
            return False
    exchanges = sub_m.get("exchanges")
    if not isinstance(exchanges, list) or not exchanges:
        return False
    for ex in exchanges:
        if not isinstance(ex, str) or not ex.strip():
            return False
        first_ex = cdir / f"tickers-{ex.strip().upper()}-000.json"
        if not first_ex.is_file() or first_ex.is_symlink():
            return False
    return True


def _candidate_us_metadata_dirs(us_dir: Path, extra_metadata_dirs: Sequence[str | Path]) -> list[Path]:
    dirs: list[Path] = []
    for candidate in (*extra_metadata_dirs, us_dir):
        cpath = Path(candidate)
        if cpath.is_dir() and not cpath.is_symlink() and cpath not in dirs:
            dirs.append(cpath)
    meta_ptr = us_dir / "metadata-source.json"
    if meta_ptr.is_file() and not meta_ptr.is_symlink():
        ptr = strict_json(load_private(meta_ptr))
        if isinstance(ptr, dict) and isinstance(ptr.get("directory"), str):
            pdir = Path(ptr["directory"])
            if pdir.is_dir() and not pdir.is_symlink() and pdir not in dirs:
                dirs.append(pdir)
    return dirs


def _cached_us_list_date(meta_dirs: Sequence[Path], symbol: str) -> date | None:
    digest = hashlib.sha256(symbol.encode("utf-8")).hexdigest()
    for mdir in meta_dirs:
        dpath = mdir / f"details-{digest}.json"
        if not dpath.is_file() or dpath.is_symlink():
            continue
        payload = _decode_cached_payload(dpath)
        res = payload.get("results") if isinstance(payload, dict) else None
        raw_ld = res.get("list_date") if isinstance(res, dict) else None
        if isinstance(raw_ld, str):
            try:
                return date.fromisoformat(raw_ld[:10])
            except ValueError:
                pass
    return None


def load_us_etf_extras(
    us_dir: str | Path,
    sessions: Sequence[date],
    raw_ohlcv_us: Mapping[str, Mapping[str, tuple[float, float, float, float, float | None]]],
    *,
    existing_symbols: AbstractSet[str] = frozenset(),
    extra_metadata_dirs: Sequence[str | Path] = (),
) -> list[ExtraInstrument]:
    """Load Yuanta US sub-brokerage extras (ETF/ETV/ETS/ETN/FUND/SP/PFD/OS) paired with OHLCV closes."""
    if not sessions:
        return []
    session_isos = {d: d.isoformat() for d in sessions}
    meta_dirs = _candidate_us_metadata_dirs(Path(us_dir), extra_metadata_dirs)
    overrides = load_us_filter_overrides(*meta_dirs)
    etp_records: dict[str, dict] = {}
    for mdir in meta_dirs:
        for pattern in ("tickers-etf-*.json", "tickers-*.json"):
            for path in sorted(mdir.glob(pattern)):
                payload = _decode_cached_payload(path)
                results = payload.get("results") if isinstance(payload, dict) else None
                if not isinstance(results, list):
                    continue
                for row in results:
                    if not isinstance(row, dict) or row.get("active") is False:
                        continue
                    asset_type = str(row.get("type") or "").strip().upper()
                    if asset_type not in YUANTA_US_ASSET_KIND_MAP:
                        continue
                    ex_code = str(row.get("primary_exchange") or "").strip().upper()
                    if ex_code not in YUANTA_US_EXCHANGES:
                        continue
                    sym = str(row.get("ticker") or "").strip()
                    if not sym:
                        continue
                    name = str(row.get("name") or sym)
                    blocked, _reason = is_prohibited_us_leveraged_etp(
                        sym, name, asset_type, overrides=overrides
                    )
                    if blocked:
                        continue
                    if sym not in etp_records:
                        etp_records[sym] = row

    extras: list[ExtraInstrument] = []
    for sym in sorted(etp_records):
        if sym in existing_symbols:
            continue
        sym_raw = raw_ohlcv_us.get(sym)
        if not sym_raw:
            continue
        closes: dict[date, Fraction] = {}
        for day, iso in session_isos.items():
            bar = sym_raw.get(iso)
            if bar is not None:
                closes[day] = Fraction(str(bar[3]))
        if not closes:
            continue
        listed_on = _cached_us_list_date(meta_dirs, sym)
        row = etp_records[sym]
        asset_type = str(row.get("type") or "ETF").strip().upper()
        kind = YUANTA_US_ASSET_KIND_MAP[asset_type]
        ex_code = str(row.get("primary_exchange") or "")
        if kind == "etf":
            sec_id, sec_name = classify_us_etf_sector(sym, str(row.get("name") or sym), ex_code)
        elif kind in US_SUBBROKERAGE_ASSET_SECTORS:
            sec_id, sec_name = US_SUBBROKERAGE_ASSET_SECTORS[kind]
        else:
            sec_id, sec_name = ("us_other_equity", "美股其他普通股")
        extras.append(
            ExtraInstrument(
                symbol=sym,
                kind=kind,
                name=str(row.get("name") or sym),
                exchange=ex_code,
                listed_on=listed_on,
                closes=closes,
                sector_ids=(sec_id,),
                sector_names={sec_id: sec_name},
            )
        )
    return extras


load_us_subbrokerage_extras = load_us_etf_extras


def _latest_stock_info_by_symbol(tw_source_dir: Path) -> tuple[str, dict[str, dict]]:
    plan_path = tw_source_dir / "plan.json"
    plan = strict_json(load_private(plan_path)) if plan_path.is_file() else {}
    as_of = str(plan.get("as_of") or "")
    info_path = tw_source_dir / "stock-info.json"
    if not info_path.is_file() or info_path.is_symlink():
        return as_of, {}
    raw = strict_json(load_private(info_path))
    rows = raw.get("data") if isinstance(raw, dict) else None
    if not isinstance(rows, list):
        return as_of, {}
    latest: dict[str, dict] = {}
    max_date = ""
    for row in rows:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("stock_id") or "").strip()
        day_raw = row.get("date")
        day = day_raw.strip() if isinstance(day_raw, str) else ""
        if not sym or len(day) != 10:
            continue
        try:
            date.fromisoformat(day)
        except ValueError:
            continue
        if day > max_date:
            max_date = day
        prev = latest.get(sym)
        if prev is None or day >= str(prev.get("date") or ""):
            latest[sym] = row
    active_day = as_of if as_of and any(str(r.get("date") or "") == as_of for r in latest.values()) else max_date
    return active_day, {sym: row for sym, row in latest.items() if str(row.get("date") or "") == active_day}


def _load_esb_company_index(events_dir: Path | None) -> dict[str, dict]:
    if events_dir is None or events_dir.is_symlink() or not events_dir.is_dir():
        return {}
    esb_file = events_dir / "tpex_esb_companies.json"
    if not esb_file.is_file() or esb_file.is_symlink():
        return {}
    rows = strict_json(esb_file.read_bytes())
    if not isinstance(rows, list):
        return {}
    out: dict[str, dict] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("SecuritiesCompanyCode") or "").strip()
        if code:
            out[code] = row
    return out


def _parse_yyyymmdd(value: object) -> date | None:
    text = str(value or "").strip()
    if len(text) == 8 and text.isdigit():
        try:
            return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
        except ValueError:
            return None
    return None


def _tw_etf_priority_key(sym: str, row: Mapping[str, object]) -> tuple[int, int, str]:
    if sym in DEFAULT_PRIORITY_TW_ETFS:
        return (0, DEFAULT_PRIORITY_TW_ETFS.index(sym), sym)
    is_bond = 1 if sym.endswith(("B", "R", "L", "U")) else 0
    is_otc = 1 if row.get("type") == "tpex" else 0
    return (1 + is_bond * 2 + is_otc, 0, sym)


def discover_tw_extra_targets(
    tw_source_dir: str | Path,
    *,
    events_dir: str | Path | None = None,
    include_etfs: bool = True,
    include_emerging: bool = True,
    emerging_symbols: Sequence[str] | None = None,
) -> dict[str, dict]:
    """Return ordered metadata targets keyed by symbol for TW ETFs and ESB stocks."""
    src_dir = Path(tw_source_dir)
    ev_dir = Path(events_dir) if events_dir is not None else None
    _, active_rows = _latest_stock_info_by_symbol(src_dir)
    esb_index = _load_esb_company_index(ev_dir)
    allowed_emerging = set(emerging_symbols) if emerging_symbols is not None else None

    targets: dict[str, dict] = {}
    if include_emerging:
        active_twse_tpex = {sym for sym, row in active_rows.items() if row.get("type") in ("twse", "tpex")}
        # Prefer authoritative active ESB roster (tpex_esb_companies.json) when available.
        if esb_index:
            candidate_syms = set(esb_index)
        else:
            candidate_syms = {
                sym
                for sym, row in active_rows.items()
                if row.get("type") == "emerging" and sym not in active_twse_tpex
            }
        if allowed_emerging is not None:
            candidate_syms = candidate_syms & allowed_emerging
        emerging_candidates: list[tuple[int, str, dict]] = []
        for sym in candidate_syms:
            row = active_rows.get(sym) or {}
            esb_row = esb_index.get(sym) or {}
            prio = (
                DEFAULT_PRIORITY_EMERGING.index(sym)
                if sym in DEFAULT_PRIORITY_EMERGING
                else len(DEFAULT_PRIORITY_EMERGING)
            )
            emerging_candidates.append(
                (
                    prio,
                    sym,
                    {
                        "symbol": sym,
                        "kind": "emerging",
                        "name": str(row.get("stock_name") or esb_row.get("CompanyAbbreviation") or sym),
                        "exchange": "ESB",
                        "industry_category": str(row.get("industry_category") or ""),
                        "industry_code": str(esb_row.get("SecuritiesIndustryCode") or "").strip(),
                        "listed_on": _parse_yyyymmdd(esb_row.get("DateOfListing")),
                        "esb_row": esb_row,
                    },
                )
            )
        emerging_candidates.sort(key=lambda item: (item[0], item[1]))
        for _, sym, record in emerging_candidates:
            targets[sym] = record

    if include_etfs:
        etf_candidates: list[tuple[tuple[int, int, str], dict]] = []
        for sym, row in active_rows.items():
            cat = str(row.get("industry_category") or "")
            if row.get("type") not in ("twse", "tpex") or cat not in ("ETF", "上櫃ETF"):
                continue
            venue = "TPEx" if row.get("type") == "tpex" else "TWSE"
            etf_candidates.append(
                (
                    _tw_etf_priority_key(sym, row),
                    {
                        "symbol": sym,
                        "kind": "etf",
                        "name": str(row.get("stock_name") or sym),
                        "exchange": venue,
                        "industry_category": cat,
                        "industry_code": "",
                        "listed_on": None,
                        "esb_row": {},
                    },
                )
            )
        etf_candidates.sort(key=lambda item: item[0])
        for _, record in etf_candidates:
            targets[record["symbol"]] = record
    return targets


def _date_chunks(start: date, end: date, *, max_span_days: int) -> list[tuple[date, date]]:
    chunks: list[tuple[date, date]] = []
    cur = start
    while cur <= end:
        chunk_end = min(end, cur + timedelta(days=max_span_days))
        chunks.append((cur, chunk_end))
        cur = chunk_end + timedelta(days=1)
    return chunks


def _validate_fugle_candles(payload: object, expected_symbol: str, start: date, end: date) -> None:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("Invalid Fugle candle payload")
    sym = payload.get("symbol")
    if sym is not None and sym != expected_symbol:
        raise ValueError("Mismatched Fugle symbol")
    prev: date | None = None
    for bar in payload["data"]:
        if not isinstance(bar, dict):
            raise ValueError("Invalid Fugle bar")
        day = date.fromisoformat(str(bar["date"]))
        if not start <= day <= end or (prev is not None and day <= prev):
            raise ValueError("Invalid Fugle bar date ordering")
        prev = day


def _fugle_candles_url(symbol: str, start: date, end: date) -> str:
    return f"https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/{symbol}?" + urlencode(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "timeframe": "D",
            "adjusted": "false",
            "sort": "asc",
            "fields": "open,high,low,close,volume,change",
        }
    )


def tw_extras_history_complete(tw_source_dir, directory, *, events_dir=None):
    """Verify every current target against immutable historical chunk evidence."""
    try:
        src, root = Path(tw_source_dir), Path(directory)
        if root.is_symlink() or not root.is_dir():
            return False
        plan_path = src / 'base-plan.json'
        plan = strict_json(load_private(plan_path if plan_path.exists() else src / 'plan.json'))
        chunks = _date_chunks(date.fromisoformat(plan['calendar'][0]), date.fromisoformat(plan['as_of']), max_span_days=364)
        targets = discover_tw_extra_targets(src, events_dir=events_dir)
        for symbol in targets:
            for index, (start, end) in enumerate(chunks):
                path = root / f'prices-{symbol}-{index:02d}.json'
                absence = path.with_suffix('.absence.json')
                url = _fugle_candles_url(symbol, start, end)
                if path.exists() and absence.exists():
                    return False
                if absence.exists():
                    proof = strict_json(load_private(absence))
                    if proof.get('request_url') != url or proof.get('http_status') != 404:
                        return False
                else:
                    read_cached_response(path, url, lambda payload: _validate_fugle_candles(payload, symbol, start, end))
        return True
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return False


def fetch_tw_extras(
    destination: str | Path,
    tw_source_dir: str | Path,
    key: str,
    *,
    events_dir: str | Path | None = None,
    include_taiex: bool = True,
    include_etfs: bool = True,
    include_emerging: bool = True,
    emerging_symbols: Sequence[str] | None = None,
    max_requests: int | None = None,
    transport=None,
    sleep=time.sleep,
    clock=time.time,
) -> dict[str, object]:
    """Fetch resumable TW extra OHLCV/volume caches (IX0001 OHLCV, ETFs, active ESB stocks)."""
    src_dir = Path(tw_source_dir)
    plan = strict_json(load_private(src_dir / "plan.json"))
    cal = plan["calendar"]
    start_date = date.fromisoformat(cal[0])
    end_date = date.fromisoformat(plan["as_of"])

    requests_list: list[tuple[str, str, str, date, date]] = []
    if include_taiex:
        for idx, (c_start, c_end) in enumerate(_date_chunks(start_date, end_date, max_span_days=299)):
            label = ("taiex-first.json", "taiex-second.json")[idx] if idx < 2 else f"taiex-part-{idx:04d}.json"
            requests_list.append((label, "IX0001", _fugle_candles_url("IX0001", c_start, c_end), c_start, c_end))

    targets = discover_tw_extra_targets(
        src_dir,
        events_dir=events_dir,
        include_etfs=include_etfs,
        include_emerging=include_emerging,
        emerging_symbols=emerging_symbols,
    )
    candle_chunks = _date_chunks(start_date, end_date, max_span_days=364)
    for sym, _info in targets.items():
        for idx, (c_start, c_end) in enumerate(candle_chunks):
            fname = f"prices-{sym}-{idx:02d}.json"
            requests_list.append((fname, sym, _fugle_candles_url(sym, c_start, c_end), c_start, c_end))

    dest = _private_dir(destination)
    completed = 0
    absent = 0
    new_requests = 0
    status_name = "complete"
    with _extras_lock(dest):
        client = RawClient(dest, key, transport, sleep, clock, provider="Fugle")
        for fname, sym, url, c_start, c_end in requests_list:
            path = dest / fname
            abs_path = path.with_suffix(".absence.json")
            if abs_path.exists():
                proof = strict_json(load_private(abs_path))
                if proof.get("request_url") != url or proof.get("http_status") != 404:
                    raise ValueError(f"Conflicting absence evidence for {fname}")
                absent += 1
                completed += 1
                continue
            existing = path.exists()
            if not existing and max_requests is not None and new_requests >= max_requests:
                status_name = "checkpoint_incomplete"
                break
            try:
                cache_response(
                    client,
                    fname,
                    url,
                    lambda payload, s=sym, a=c_start, b=c_end: _validate_fugle_candles(payload, s, a, b),
                )
            except ProviderHTTPError as exc:
                if exc.status_code != 404:
                    raise
                save_private_json(
                    abs_path,
                    {
                        "request_url": url,
                        "http_status": 404,
                        "observed_at": datetime.fromtimestamp(clock(), timezone.utc).isoformat(),
                    },
                )
                absent += 1
            if not existing:
                new_requests += 1
            completed += 1
        manifest = {
            "schema": "tw-extras-manifest-v1",
            "as_of": plan["as_of"],
            "status": status_name,
            "requested_requests": len(requests_list),
            "completed_requests": completed,
            "absent_requests": absent,
            "target_symbols": len(targets),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        save_private_json(dest / "extras-manifest.json", manifest, replace=True)
    return manifest


def load_tw_extras(
    tw_source_dir: str | Path,
    tw_extras_dir: str | Path | None,
    sessions: Sequence[date],
    raw_ohlcv_tw: Mapping[str, Mapping[str, tuple[float, float, float, float, float | None]]],
    *,
    existing_symbols: AbstractSet[str] = frozenset(),
    events_dir: str | Path | None = None,
    emerging_symbols: Sequence[str] | None = None,
) -> list[ExtraInstrument]:
    """Build ExtraInstrument records for cached TW ETFs and TW emerging-board stocks."""
    if not sessions or tw_extras_dir is None:
        return []
    ex_dir = Path(tw_extras_dir)
    if ex_dir.is_symlink() or not ex_dir.is_dir():
        return []

    src_dir = Path(tw_source_dir)
    ev_dir = Path(events_dir) if events_dir is not None else None
    targets = discover_tw_extra_targets(
        src_dir,
        events_dir=ev_dir,
        include_etfs=True,
        include_emerging=True,
        emerging_symbols=emerging_symbols,
    )
    esb_symbols = [
        sym for sym, info in targets.items() if info["kind"] == "emerging" and sym not in existing_symbols
    ]
    esb_companies = [info["esb_row"] for sym in esb_symbols if (info := targets[sym]).get("esb_row")]
    esb_tax = (
        build_tw_sector_taxonomy(
            universe_symbols=esb_symbols,
            ic_pages_dir=(ev_dir / "ic_pages") if ev_dir is not None else (src_dir / "__missing_ic_pages__"),
            tpex_companies=esb_companies,
        )
        if esb_symbols
        else None
    )

    session_isos = {d: d.isoformat() for d in sessions}
    first_session = sessions[0]
    extras: list[ExtraInstrument] = []
    for sym, info in targets.items():
        if sym in existing_symbols:
            continue
        sym_raw = raw_ohlcv_tw.get(sym)
        if not sym_raw:
            continue
        closes: dict[date, Fraction] = {}
        for day, iso in session_isos.items():
            bar = sym_raw.get(iso)
            if bar is not None:
                closes[day] = Fraction(str(bar[3]))
        if not closes:
            continue
        first_bar = min(closes)
        listed_on: date | None = info["listed_on"]

        if info["kind"] == "etf":
            sid, sname = classify_tw_etf_sector(sym, info["name"], info["exchange"])
            sec_ids = (sid,)
            sec_names = {sid: sname}
        else:
            sec_ids = esb_tax.resolve_sectors(sym) if esb_tax is not None else ()
            sec_names = {sid: esb_tax.sector_names[sid] for sid in sec_ids if sid in esb_tax.sector_names} if esb_tax else {}
            if not sec_ids:
                ind_code = _TW_INDUSTRY_NAME_TO_CODE.get(info["industry_category"], "")
                if ind_code in TW_EXCHANGE_INDUSTRIES:
                    sid = f"tw_exchange_{ind_code}"
                    sec_ids = (sid,)
                    sec_names = {sid: TW_EXCHANGE_INDUSTRIES[ind_code]}

        extras.append(
            ExtraInstrument(
                symbol=sym,
                kind=info["kind"],
                name=info["name"],
                exchange=info["exchange"],
                listed_on=listed_on,
                closes=closes,
                sector_ids=sec_ids,
                sector_names=sec_names,
            )
        )
    return extras


def copy_matching_tw_extras(
    old_extras_dir: str | Path,
    new_extras_dir: str | Path,
    tw_source_dir: str | Path,
    *,
    events_dir: str | Path | None = None,
) -> int:
    """Copy cached TW extras files whose exact chunk request_url matches the updated plan."""
    old_dir = Path(old_extras_dir)
    if old_dir.is_symlink() or not old_dir.is_dir():
        return 0
    plan = strict_json(load_private(Path(tw_source_dir) / "plan.json"))
    cal = plan["calendar"]
    chunks = _date_chunks(date.fromisoformat(cal[0]), date.fromisoformat(plan["as_of"]), max_span_days=364)
    expected_urls: dict[str, str] = {}
    targets = discover_tw_extra_targets(tw_source_dir, events_dir=events_dir)
    for sym in targets:
        for idx, (c_start, c_end) in enumerate(chunks):
            url = _fugle_candles_url(sym, c_start, c_end)
            expected_urls[f"prices-{sym}-{idx:02d}.json"] = url
            expected_urls[f"prices-{sym}-{idx:02d}.absence.json"] = url
    new_dir = _private_dir(new_extras_dir)
    copied = 0
    for fname, url in expected_urls.items():
        src = old_dir / fname
        if not src.is_file() or src.is_symlink():
            continue
        rec = strict_json(load_private(src))
        if isinstance(rec, dict) and rec.get("request_url") == url:
            dest = new_dir / fname
            if not dest.exists():
                fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "wb") as handle:
                    handle.write(load_private(src))
                copied += 1
    return copied


def resolve_tw_extras_dir(tw_source_dir: str | Path, explicit: str | Path | None = None) -> Path | None:
    """Resolve explicit or companion private TW extras directory if present."""
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(Path(explicit))
    src = Path(tw_source_dir)
    if src.name.startswith("tw-verification-source-"):
        candidates.append(src.parent / src.name.replace("tw-verification-source-", "tw-extras-", 1))
    candidates.append(src.parent / "extras")
    for path in candidates:
        if not path.is_symlink() and path.is_dir():
            return path
    return None


def resolve_us_etf_metadata_dirs(us_dir: str | Path, explicit: str | Path | None = None) -> list[Path]:
    """Resolve explicit or companion private US ETF metadata directories if present."""
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(Path(explicit))
    u = Path(us_dir)
    candidates.extend([u.parent / "us-etf-metadata", u.parent.parent / "us-etf-metadata"])
    out: list[Path] = []
    for path in candidates:
        if not path.is_symlink() and path.is_dir() and path not in out:
            out.append(path)
    return out
