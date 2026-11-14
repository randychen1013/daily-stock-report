"""Fine-grained sector taxonomy builders for TW (ic.tpex + exchange fallback) and US (SIC + description)."""

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import quote

from ..sectors import SectorTaxonomy
from .acquisition_io import read_cached_response

TW_TAXONOMY_VERSION = "tw-ic-tpex-fine-v1"
US_TAXONOMY_VERSION = "us-sic-desc-fine-v2"
MASSIVE_TICKER_URL = "https://api.massive.com/v3/reference/tickers/{symbol}?date={as_of}"

# Official TWSE/TPEx exchange industry code fallback table for listings outside ic.tpex.org.tw.
TW_EXCHANGE_INDUSTRIES: Mapping[str, str] = {
    "01": "水泥工業",
    "02": "食品工業",
    "03": "塑膠工業",
    "04": "紡織纖維",
    "05": "電機機械",
    "06": "電器電纜",
    "08": "玻璃陶瓷",
    "09": "造紙工業",
    "10": "鋼鐵工業",
    "11": "橡膠工業",
    "12": "汽車工業",
    "14": "建材營造",
    "15": "航運業",
    "16": "觀光餐旅",
    "17": "金融保險",
    "18": "貿易百貨",
    "20": "其他產業",
    "21": "化學工業",
    "22": "生技醫療業",
    "23": "油電燃氣業",
    "24": "半導體業",
    "25": "電腦及週邊設備業",
    "26": "光電業",
    "27": "通信網路業",
    "28": "電子零組件業",
    "29": "電子通路業",
    "30": "資訊服務業",
    "31": "其他電子業",
    "32": "文化創意業",
    "33": "農業科技業",
    "35": "綠能環保",
    "36": "數位雲端",
    "37": "運動休閒",
    "38": "居家生活",
    "91": "存託憑證",
}

# Ordered (sector_id, display_name, pattern) mapping fine-grained ic.tpex chain/subchain labels.
TW_FINE_RULES: tuple[tuple[str, str, str], ...] = (
    ("tw_memory", "記憶體", r"記憶體|DRAM|快閃記憶|記憶卡"),
    ("tw_thermal", "散熱與熱管理", r"散熱|冷凍空調"),
    ("tw_power", "功率元件與二極體", r"功率|二極體|MOSFET|IGBT|SiC|GaN|閘流體|電控元件"),
    ("tw_pmic", "電源管理IC與電源供應", r"電源管理IC|電源供應器|不斷電系統|交換式電源|能源元件"),
    ("tw_foundry", "晶圓製造與代工", r"晶圓製造|晶圓代工|矽晶圓"),
    ("tw_ic_design", "IC設計", r"IC設計|微控制器IC|輸出入介面IC|消費性IC|驅動IC|網路通訊IC|影像感測IC|類比IC|ASIC|IP設計"),
    ("tw_osat_leadframe", "IC封測與導線架", r"封裝測試|導線架|IC載板|IC模組"),
    ("tw_pcb_ccl", "PCB／CCL／銅箔基板", r"印刷電路板|銅箔|基板|CCL|玻纖"),
    ("tw_passive", "被動元件", r"被動元件|電阻|電容|電感|濾波器|振盪器"),
    ("tw_optical_comm", "光通訊與網通設備", r"光通訊|光纖|交換器|路由器|基地台|通訊網路|衛星通訊|無線通訊|有線通訊|網路基礎設施"),
    ("tw_server_cloud", "伺服器與資料中心硬體", r"伺服器|雲端運算|資料中心|運算設備|運算元件|儲存處理|資料庫"),
    ("tw_pc_peripherals", "電腦與週邊系統", r"電腦|筆電|主機板|顯示卡|鍵盤|滑鼠|機殼|電源線|連接器|線材"),
    ("tw_grid_heavy_elec", "重電與智慧電網", r"智慧電網|變壓器|配電|電力系統|電纜|電線|重電|機電系統工程"),
    ("tw_semi_equip", "半導體與電子設備材料", r"生產製程|檢測設備|光罩|半導體用化學|靶材|研磨|特用化學|化學品"),
    ("tw_green_storage", "綠能太陽能與儲能電池", r"太陽能|風力發電|電池|儲能|燃料電池|環保潔能"),
    ("tw_ev_auto", "電動車與車用電子", r"電動車|電動汽車|汽車|車用|車用機械|傳動元件"),
    ("tw_display_optics", "光電面板與光學鏡頭", r"顯示器|面板|LED|光學鏡|觸控|背光"),
    ("tw_robotics_ind", "工業自動化與電機機械", r"機器人|自動化|工具機|工業電腦|減速機|伺服馬達|氣壓|智慧設備|輸送機械|五金元件"),
    ("tw_aerospace_def", "航太軍工與無人機衛星", r"航空|航太|太空衛星|軍工|無人機|國防"),
    ("tw_biopharma", "生技與新藥研發", r"新藥|製藥|藥品|再生醫療|細胞治療|疫苗|原料藥"),
    ("tw_medtech", "醫療器材與檢測", r"醫療器材|醫療耗材|生物檢測|隱型眼鏡|體溫計|人工關節"),
    ("tw_cloud_software", "數位雲端／AI與資安軟體", r"資安|資訊安全|安全防護|資料安全|雲端安全|網頁安全|行動安全|端點安全|物聯網安全|身分認證|安全營運|軟體|雲端平台|雲端服務|系統整合|資訊系統建置|SaaS|AI應用|機器學習|自然語言處理|分析工具|資料處理|資料分析|資訊聚合|金流串接"),
    ("tw_finance", "金融銀行與證券保險", r"銀行|金控|證券|保險|票券|租賃"),
    ("tw_construction", "建材營造與工程", r"營造|建設|不動產|水泥|預拌|玻璃陶瓷"),
    ("tw_shipping", "航運與倉儲物流", r"航運|海運|空運|貨櫃|散裝|港口|物流"),
    ("tw_steel_metal", "鋼鐵與金屬材料", r"鋼鐵|不鏽鋼|鋁業|銅|金屬"),
    ("tw_chem_plastics", "化工塑化與材料", r"塑膠|石化|化工|橡膠|樹脂|聚酯"),
    ("tw_textile_apparel", "紡織與成衣製鞋", r"紡織|成衣|製鞋|運動休閒|紗線|布料|休閒車"),
    ("tw_food_retail", "食品飲料與百貨通路", r"食品|飲料|百貨|通路|零售|餐飲|觀光|旅館|農業|行銷廣告|娛樂服務"),
    ("tw_cultural_home", "文創遊戲與居家生活", r"文創|遊戲|數位娛樂|數位內容|居家生活|家具"),
)

_COMPILED_TW_RULES = tuple((sid, name, re.compile(pat, re.I)) for sid, name, pat in TW_FINE_RULES)
_TW_GENERIC_LABELS = frozenset({
    "", "其他", "其他產業", "其他電子產品及電子服務產業", "其他零組件",
    "原材料", "零組件", "通路", "創投", "媒體推廣", "unknown",
    "領域解決方案", "顧問諮詢", "設計開發", "支援服務", "營運發行", "銷售與服務",
})

US_DESCRIPTION_RULES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("us_memory_storage", "記憶體與儲存晶片 (Memory & Storage)", r"\b(?:dram|nand|flash memory|hbm|high-bandwidth memory|memory chip|solid-state drive|ssd|hard disk drive|hdd)\b", ("3674", "3572")),
    ("us_thermal_cooling", "散熱與熱管理 (Thermal & Cooling)", r"\b(?:thermal management|liquid cooling|heat sink|data center cooling|chiller|cooling system|hvac)\b", ()),
    ("us_power_semi", "功率半導體與類比IC (Power Semiconductors)", r"\b(?:power semiconductor|mosfet|igbt|silicon carbide|sic|gallium nitride|gan|power management ic|voltage regulator)\b", ("3674",)),
    ("us_power_infra", "電力設備與資料中心供電 (Power & Grid Infrastructure)", r"\b(?:power infrastructure|switchgear|transformer|uninterruptible power|ups|grid modernization|electric power transmission)\b", ()),
    ("us_ai_compute", "AI運算與邏輯晶片 (AI Compute & Logic Semi)", r"\b(?:gpu|graphics processing|ai accelerator|foundry|microprocessor|fpga|asic|system-on-chip|soc|cpu|arm architecture|semiconductor ip)\b", ("3674",)),
    ("us_semi_equip", "半導體設備與材料 (Semi Equipment & Materials)", r"\b(?:wafer fabrication|lithography|etch|deposition|semiconductor equipment|wafer inspection|photomask)\b", ("3559", "3674", "3825")),
    ("us_optical_net", "光通訊與高速網路 (Optical & Networking Hardware)", r"\b(?:optical transceiver|photonics|fiber optic|ethernet switch|ethernet switching|optical networking|400g|800g)\b", ("3576", "3661", "3663", "3674", "3679", "3827")),
    ("us_servers_cloud_hw", "伺服器與AI硬體系統 (Servers & Cloud Hardware)", r"\b(?:rack-scale|ai server|data center server|compute cluster|enterprise storage system)\b", ("3571", "3577")),
    ("us_cybersecurity", "資安軟體 (Cybersecurity)", r"\b(?:cybersecurity|zero trust|endpoint security|threat detection|identity security|cloud security)\b", ("7372", "7373", "7374")),
    ("us_enterprise_saas", "企業雲端與AI軟體 (Enterprise & Cloud SaaS)", r"\b(?:saas|software-as-a-service|cloud platform|enterprise software|database management|ai software)\b", ("7372", "7371", "7374")),
)
_COMPILED_US_DESC_RULES = tuple(
    (sid, name, re.compile(pat, re.I), frozenset(sics))
    for sid, name, pat, sics in US_DESCRIPTION_RULES
)

# Fine-grained SIC mapping when keyword refinement does not capture a specialist niche.
US_SIC_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("us_spac_blank_checks", "SPAC／空白支票公司 (Blank Checks)", ("6770",)),
    ("us_reits", "不動產投資信託 (REITs)", ("6798",)),
    ("us_semiconductors", "半導體元件總類 (Semiconductors General)", ("3674",)),
    ("us_semi_equip", "半導體設備與材料 (Semi Equipment & Materials)", ("3559",)),
    ("us_electronic_comp", "電子零組件與連接器 (Electronic Components)", ("3679", "3672", "3678", "3670")),
    ("us_servers_cloud_hw", "伺服器與電腦設備 (Computers & Peripherals)", ("3571", "3572", "3575", "3576", "3577")),
    ("us_comms_equip", "網通與通訊設備 (Communications Equipment)", ("3661", "3663", "3669")),
    ("us_enterprise_saas", "軟體與雲端服務 (Software & IT Services)", ("7370", "7371", "7372", "7373", "7374")),
    ("us_biopharma", "生技與製藥 (Biopharma & Therapeutics)", ("2833", "2834", "2835", "2836")),
    ("us_medtech", "醫療器材與生命科學 (MedTech & Diagnostics)", ("3841", "3842", "3844", "3845", "3826", "8071")),
    ("us_aerospace_def", "航太與國防 (Aerospace & Defense)", ("3721", "3724", "3728", "3760", "3812")),
    ("us_auto_ev", "汽車與電動車供應鏈 (Auto & EV)", ("3711", "3714")),
    ("us_oil_gas", "石油與天然氣能源 (Oil & Gas)", ("1311", "1381", "1382", "1389", "2911", "4922", "4923", "4924")),
    ("us_utilities_power", "公用事業與電力網路 (Electric Utilities)", ("4911", "4931", "4932")),
    ("us_banks_finance", "銀行與金融服務 (Banks & Financials)", ("6021", "6022", "6029", "6035", "6141", "6153", "6199", "6211", "6282")),
    ("us_insurance", "保險業 (Insurance)", ("6311", "6321", "6331", "6351", "6411")),
    ("us_mining_metals", "礦業與基礎金屬 (Mining & Metals)", ("1000", "1040", "1090", "1220", "3312")),
    ("us_industrial_mach", "工業機械與設備 (Industrial Machinery)", ("3510", "3523", "3531", "3550", "3560", "3561", "3585")),
    ("us_agribusiness", "農業與農林漁牧 (Agribusiness & Agriculture)", ("0100", "0200", "0700", "0800", "0900")),
)
_US_SIC_INDEX = {sic: (sid, name) for sid, name, sics in US_SIC_RULES for sic in sics}

# Description-based fallback ONLY when Massive ticker details omit SEC SIC (common for ADRC / foreign CS).
US_MISSING_SIC_FALLBACK_RULES: tuple[tuple[str, str, str], ...] = (
    ("us_semiconductors", "半導體元件總類 (Semiconductors General)", r"\b(?:semiconductor|semiconductors|integrated circuit|ic design|wafer|chipmaker|packaging and testing)\b"),
    ("us_biopharma", "生技與製藥 (Biopharma & Therapeutics)", r"\b(?:biotech|biotechnology|biopharmaceutical|pharmaceutical|therapeutics|clinical-stage|oncology|vaccines|pharma|drug development|cannabis)\b"),
    ("us_medtech", "醫療器材與生命科學 (MedTech & Diagnostics)", r"\b(?:medical device|diagnostics|healthcare|ophthalmology|surgical|biomedical|hospital)\b"),
    ("us_banks_finance", "銀行與金融服務 (Banks & Financials)", r"\b(?:bank|banking|financial services|fintech|asset management|asset manager|investment management|brokerage|wealth management|capital markets|lending|payment)\b"),
    ("us_insurance", "保險業 (Insurance)", r"\b(?:insurance|reinsurance|underwriting)\b"),
    ("us_mining_metals", "礦業與基礎金屬 (Mining & Metals)", r"\b(?:mining|gold|silver|copper|lithium|uranium|precious metals|critical metals|mineral|steel|iron ore|aluminum)\b"),
    ("us_shipping_logistics", "航運與倉儲物流 (Shipping & Logistics)", r"\b(?:shipping|tanker|marine transportation|vessel|maritime|seaborne|freight|container|logistics)\b"),
    ("us_oil_gas", "石油與天然氣能源 (Oil & Gas)", r"\b(?:crude oil|natural gas|petroleum|oil and gas|drilling|offshore energy|lng)\b"),
    ("us_clean_energy", "綠能再生與儲能電池 (Clean Energy & Batteries)", r"\b(?:renewable energy|solar|polysilicon|wind power|battery|energy storage|hydrogen)\b"),
    ("us_crypto_digital", "加密貨幣與區塊鏈資產 (Crypto & Digital Assets)", r"\b(?:bitcoin mining|cryptocurrency|blockchain|defi|digital asset)\b"),
    ("us_reits", "不動產與REITs (Real Estate & REITs)", r"\b(?:real estate|reit|property management|commercial property)\b"),
    ("us_aerospace_def", "航太與國防 (Aerospace & Defense)", r"\b(?:aerospace|defense|aviation|airline|aircraft|satellite)\b"),
    ("us_auto_ev", "汽車與電動車供應鏈 (Auto & EV)", r"\b(?:electric vehicle|automotive|automaker|vehicle|autonomous driving)\b"),
    ("us_telecom", "電信與通訊服務 (Telecom Services)", r"\b(?:telecommunications|telecom|wireless carrier|mobile network)\b"),
    ("us_utilities_power", "公用事業與電力網路 (Electric Utilities)", r"\b(?:electric utility|power generation|electric power|transmission and distribution|water utility)\b"),
    ("us_ecommerce_retail", "電商與品牌零售消費 (E-Commerce & Retail)", r"\b(?:e-commerce|ecommerce|online marketplace|retail|consumer brand|apparel|beauty|luxury|restaurant)\b"),
    ("us_food_beverage", "食品飲料與酒精飲品 (Food & Beverage)", r"\b(?:brewer|beverage|food producer|restaurant|dairy|bakery|agricultural|aquaculture)\b"),
    ("us_media_gaming", "數位媒體、串流與遊戲 (Media, Streaming & Gaming)", r"\b(?:streaming|social media|gaming|video game|entertainment|music|digital media|advertising)\b"),
    ("us_education", "線上與教育服務 (Education Services)", r"\b(?:education|edtech|tutoring|university)\b"),
    ("us_enterprise_saas", "軟體與雲端服務 (Software & IT Services)", r"\b(?:software|cloud|artificial intelligence|ai platform|it consulting|technology company|digital platform|data analytics)\b"),
    ("us_industrial_mach", "工業機械與製造 (Industrial & Manufacturing)", r"\b(?:manufacturing|industrial|machinery|automation|engineering|construction)\b"),
)
_COMPILED_US_FALLBACK_RULES = tuple(
    (sid, name, re.compile(pat, re.I)) for sid, name, pat in US_MISSING_SIC_FALLBACK_RULES
)


class _IcPageParser(HTMLParser):
    """Extract sub-chain labels and stk_code lists from one ic.tpex.org.tw HTML page."""

    def __init__(self):
        super().__init__()
        self.labels: dict[str, str] = {}
        self._cur_key: tuple[str, str] | None = None
        self._cur_depth = 0
        self._buf: list[str] = []
        self._stack: list[tuple[str, str | None]] = []
        self.nodes: dict[str, set[str]] = {}

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        el_id = attr_map.get("id", "")
        if tag == "div" and self._cur_key is not None:
            self._cur_depth += 1
        elif el_id.startswith(("sc_link_", "ic_link_")) and tag in ("div", "span", "td", "a"):
            self._cur_key = (tag, el_id)
            self._cur_depth = 1
            self._buf = []
        node_id = el_id if el_id.startswith(("companyList_", "sc_company_", "ic_company_")) else None
        self._stack.append((tag, node_id))
        href = attr_map.get("href", "")
        if tag == "a" and "stk_code=" in href:
            code = href.split("stk_code=", 1)[1].split("&", 1)[0].strip()
            container = next((item[1] for item in reversed(self._stack) if item[1]), None)
            if code and container:
                self.nodes.setdefault(container, set()).add(code)

    def handle_data(self, data):
        if self._cur_key is not None:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if self._cur_key is not None and tag == self._cur_key[0]:
            self._cur_depth -= 1
            if self._cur_depth == 0:
                text = re.sub(r"[►\s]+", " ", "".join(self._buf)).strip()
                text = re.sub(r"\(\d+家\)$", "", text).strip()
                self.labels[self._cur_key[1]] = text
                self._cur_key = None
        while self._stack:
            popped_tag, _ = self._stack.pop()
            if popped_tag == tag:
                break


def _node_label(page_title: str, node_id: str, labels: Mapping[str, str]) -> str:
    if node_id.startswith("companyList_"):
        raw = labels.get("ic_link_" + node_id[len("companyList_") :], "")
    elif node_id.startswith("sc_company_"):
        raw = labels.get("sc_link_" + node_id[len("sc_company_") :], "")
    elif node_id.startswith("ic_company_"):
        raw = labels.get("ic_link_" + node_id[len("ic_company_") :], "")
    else:
        raw = ""
    raw = raw.strip()
    if raw in _TW_GENERIC_LABELS:
        return page_title
    return raw


def _match_tw_fine_labels(label_text: str) -> list[tuple[str, str]]:
    hits = [(sid, name) for sid, name, pattern in _COMPILED_TW_RULES if pattern.search(label_text)]
    return hits


def _tw_exchange_codes(
    twse_companies: Sequence[Mapping[str, object]],
    tpex_companies: Sequence[Mapping[str, object]],
) -> dict[str, str]:
    codes: dict[str, str] = {}
    for row in twse_companies:
        sym = str(row.get("公司代號") or "").strip()
        ind = str(row.get("產業別") or "").strip()
        if sym and ind:
            codes[sym] = ind
    for row in tpex_companies:
        sym = str(row.get("SecuritiesCompanyCode") or "").strip()
        ind = str(row.get("SecuritiesIndustryCode") or "").strip()
        if sym and ind:
            codes[sym] = ind
    return codes


def build_tw_sector_taxonomy(
    *,
    universe_symbols: Iterable[str],
    ic_pages_dir: Path,
    twse_companies: Sequence[Mapping[str, object]] = (),
    tpex_companies: Sequence[Mapping[str, object]] = (),
) -> SectorTaxonomy:
    """Build fine-grained TW SectorTaxonomy from cached ic.tpex HTML + TWSE/TPEx fallback."""
    universe = sorted({sym.strip() for sym in universe_symbols if sym and sym.strip()})
    universe_set = set(universe)
    symbol_map: dict[str, set[str]] = {}
    sector_names: dict[str, str] = {}

    if ic_pages_dir.exists():
        for html_file in sorted(ic_pages_dir.glob("*.html")):
            html = html_file.read_text(encoding="utf-8", errors="replace")
            title_match = re.search(r"<title>(.*?)</title>", html, re.S)
            page_title = (
                re.sub(r"\s+", " ", title_match.group(1))
                .replace("產業價值鏈資訊平台 > ", "")
                .replace("產業鏈簡介", "")
                .strip()
                if title_match
                else html_file.stem
            )
            parser = _IcPageParser()
            parser.feed(html)
            for node_id, codes in parser.nodes.items():
                matched_codes = codes & universe_set
                if not matched_codes:
                    continue
                label = _node_label(page_title, node_id, parser.labels)
                hits = _match_tw_fine_labels(label) or _match_tw_fine_labels(page_title)
                if not hits:
                    if label in _TW_GENERIC_LABELS or label.startswith("其他"):
                        continue
                    clean_label = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "_", label)[:24].strip("_")
                    if clean_label:
                        sid = f"tw_ic_{clean_label}"
                        hits = [(sid, label)]
                for sid, sname in hits:
                    sector_names[sid] = sname
                    for sym in matched_codes:
                        symbol_map.setdefault(sym, set()).add(sid)

    exchange_codes = _tw_exchange_codes(twse_companies, tpex_companies)
    unmapped: list[str] = []
    for sym in universe:
        if symbol_map.get(sym):
            continue
        ind_code = exchange_codes.get(sym, "")
        if ind_code in TW_EXCHANGE_INDUSTRIES:
            sid = f"tw_exchange_{ind_code}"
            sector_names[sid] = TW_EXCHANGE_INDUSTRIES[ind_code]
            symbol_map.setdefault(sym, set()).add(sid)
        else:
            unmapped.append(sym)

    return SectorTaxonomy(
        market="TW",
        version=TW_TAXONOMY_VERSION,
        source="ic.tpex.org.tw + TWSE/TPEx exchange industry fallback",
        symbol_sectors={sym: tuple(sorted(sids)) for sym, sids in symbol_map.items()},
        sector_names=sector_names,
        unmapped_symbols=tuple(unmapped),
    )


def _validate_details_payload(payload: object) -> None:
    if not isinstance(payload, dict) or payload.get("status") != "OK" or not isinstance(payload.get("results"), dict):
        raise ValueError("Invalid Massive ticker details payload")


def _classify_us_result(results: Mapping[str, object]) -> list[tuple[str, str]]:
    sic_code = str(results.get("sic_code") or "").strip()
    sic_desc = str(results.get("sic_description") or "").strip()
    desc = str(results.get("description") or "").strip()
    text_blob = f"{sic_desc} {desc}"

    hits: list[tuple[str, str]] = []
    # Keyword refinement distinguishes memory/thermal/power/AI inside broad semiconductor & electronics SICs.
    for sid, sname, pattern, allowed_sics in _COMPILED_US_DESC_RULES:
        if allowed_sics and sic_code and sic_code not in allowed_sics:
            # Allow cross-SIC thematic match only for clear cross-cutting niches like thermal or power infra.
            if sid not in ("us_thermal_cooling", "us_power_infra", "us_cybersecurity"):
                continue
        if pattern.search(text_blob):
            hits.append((sid, sname))

    if hits:
        return hits
    if sic_code in _US_SIC_INDEX:
        return [_US_SIC_INDEX[sic_code]]
    if sic_code and sic_desc:
        clean_desc = re.sub(r"\s+", " ", sic_desc).title()[:60]
        return [(f"us_sic_{sic_code}", f"{clean_desc} (SIC {sic_code})")]
    if desc:
        for sid, sname, pattern in _COMPILED_US_FALLBACK_RULES:
            if pattern.search(desc):
                return [(sid, sname)]
    return []


def build_us_sector_taxonomy(
    *,
    universe_symbols: Iterable[str],
    metadata_dir: Path,
    as_of: date,
) -> SectorTaxonomy:
    """Build fine-grained US SectorTaxonomy from verified cached Massive ticker details."""
    universe = sorted({sym.strip() for sym in universe_symbols if sym and sym.strip()})
    symbol_map: dict[str, tuple[str, ...]] = {}
    sector_names: dict[str, str] = {}
    unmapped: list[str] = []

    for sym in universe:
        digest = hashlib.sha256(sym.encode("utf-8")).hexdigest()
        cache_path = metadata_dir / f"details-{digest}.json"
        if not cache_path.is_file():
            unmapped.append(sym)
            continue
        expected_url = MASSIVE_TICKER_URL.format(symbol=quote(sym, safe=""), as_of=as_of.isoformat())
        payload, _ = read_cached_response(cache_path, expected_url, _validate_details_payload)
        classes = _classify_us_result(payload["results"])
        if not classes:
            unmapped.append(sym)
            continue
        sids: list[str] = []
        for sid, sname in classes:
            sector_names[sid] = sname
            sids.append(sid)
        symbol_map[sym] = tuple(sorted(set(sids)))

    return SectorTaxonomy(
        market="US",
        version=US_TAXONOMY_VERSION,
        source="Massive /v3/reference/tickers SEC SIC + description",
        symbol_sectors=symbol_map,
        sector_names=sector_names,
        unmapped_symbols=tuple(unmapped),
    )
