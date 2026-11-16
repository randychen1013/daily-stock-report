"""Versioned navigation hierarchy over source-backed, multi-label sector leaves.

Parent groupings are an explicit editorial navigation mapping, not a claim that
the exchange supplied this three-level taxonomy. Unmatched leaves remain visible
under an unclassified branch rather than receiving an invented industry label.
"""

from fractions import Fraction
import re

HIERARCHY_VERSION = "sector-navigation-v1"

_RULES = (
    (r"^tw_etf_listed\b|上市\s*ETF", "etf", "ETF / 指數型基金", "tw_etf_listed", "台股上市 ETF"),
    (r"^tw_etf_otc\b|上櫃\s*ETF", "etf", "ETF / 指數型基金", "tw_etf_otc", "台股上櫃 ETF"),
    (r"^us_etp_commodity\b|商品／其他\s*ETP", "etf", "ETF / 指數型基金", "etp_commodity", "商品與其他 ETP"),
    (r"^us_etn\b|\bETN\b|指數投資證券", "etf", "ETF / 指數型基金", "etn", "ETN 指數投資證券"),
    (r"^us_cef_fund\b|封閉式與投資信託基金", "etf", "ETF / 指數型基金", "cef_fund", "封閉式與投資信託基金"),
    (r"^(?:tw|us)_etf(?:_|\b)|\betf\b|指數股票型基金", "etf", "ETF / 指數型基金", "etf_funds", "指數與主題 ETF"),
    (r"^us_preferred_stock\b|特別股", "income", "固定收益與特別股", "preferred_stock", "特別股"),
    (r"^us_structured_note\b|結構債", "income", "固定收益與特別股", "structured_note", "結構債與特別固定收益"),
    (r"^us_other_equity\b", "other_assets", "其他可交易資產", "other_equity", "其他普通股與特殊股"),
    (r"memory|foundry|semi|power_semi|pmic|osat|ai_compute|記憶體|半導體|晶圓|封裝|封測|導線架|IC設計|功率元件|電源管理IC", "technology", "科技", "semiconductors", "半導體"),
    (r"fintech_ecom|finance|bank|fintech|bdc|spac|crypto|金融|銀行|證券|信貸|加密|空白支票", "financials", "金融", "finance", "金融與資本市場"),
    (r"insurance|保險", "financials", "金融", "insurance", "保險"),
    (r"ev_auto|auto_ev|aerospace|def|robot|industrial|precision|航太|軍工|工業|機械|汽車|車用|電動車|自動化|精密", "industrials", "工業", "manufacturing", "製造與工業設備"),
    (r"business_services|商業服務|企業顧問", "industrials", "工業", "business_services", "商業與專業服務"),
    (r"thermal|servers|optical_net|comms|electronic|pcb|passive|connector|display|xr_wearables|網通|散熱|電子|電腦|光電|電路板|伺服器|連接器|穿戴|感測", "technology", "科技", "hardware", "電子與硬體"),
    (r"software|saas|cyber|ai_cloud|軟體|資安|雲端|數據", "technology", "科技", "software", "軟體與數位服務"),
    (r"telecom|電信", "communication", "通訊服務", "telecom", "電信通訊"),
    (r"bio|pharma|生技|製藥|新藥", "healthcare", "醫療保健", "biopharma", "生技製藥"),
    (r"medtech|healthcare|醫療|醫保|生命科學", "healthcare", "醫療保健", "medical", "醫療設備與服務"),
    (r"reit|real_estate|不動產|建材|營造|construction", "real_estate", "不動產與建設", "property", "不動產與建築"),
    (r"clean_energy|green|solar|綠能|太陽能|儲能", "energy", "能源與公用事業", "clean_energy", "綠能與儲能"),
    (r"oil_gas|utilities|power_infra|grid|天然氣|石油|電力|電網|重電|公用|油電", "energy", "能源與公用事業", "power_energy", "能源與電力"),
    (r"steel|metal|mining|chem|plastic|paper|金屬|礦業|鋼鐵|化工|塑化|造紙|材料", "materials", "原物料", "materials", "金屬與材料"),
    (r"shipping|logistic|航運|物流|倉儲", "industrials", "工業", "transport", "運輸物流"),
    (r"food|beverage|agri|食品|飲料|農業|農林", "consumer", "民生與消費", "staples", "民生消費"),
    (r"retail|apparel|media|education|hospitality|textile|cultural|ecom|零售|服飾|紡織|百貨|文創|休閒|教育|觀光|娛樂", "consumer", "民生與消費", "discretionary", "消費與服務"),
)
_COMPILED = tuple((re.compile(pattern, re.I), *labels) for pattern, *labels in _RULES)


def sector_path(market: str, sector_id: str, name: str) -> dict:
    text = f"{sector_id} {name}"
    grouping = next((labels for pattern, *labels in _COMPILED if pattern.search(text)), None)
    if grouping is None:
        grouping = ["unclassified", "其他／未分層", "unclassified", "待補分類層級"]
    major, major_name, middle, middle_name = grouping
    return {
        "major_id": f"{market.lower()}_major_{major}", "major_name": major_name,
        "middle_id": f"{market.lower()}_middle_{major}_{middle}", "middle_name": middle_name,
        "small_id": sector_id, "small_name": f"{name}（交易所分類，待細分）" if sector_id.startswith("tw_exchange_") else name,
        "mapping_version": HIERARCHY_VERSION,
        "mapping_source": "explicit-navigation-mapping",
        "classification_status": "unclassified_parent" if major == "unclassified" else "coarse_leaf" if sector_id.startswith("tw_exchange_") else "mapped_parent",
    }


def enrich_hierarchy(market: str, stocks: list[dict], leaf_sectors: list[dict]) -> list[dict]:
    """Attach paths/ancestor memberships and aggregate each node using unique stocks."""
    names = {row["sector_id"]: row["name"] for row in leaf_sectors}
    nodes, memberships = {}, {}
    for stock in stocks:
        stock.setdefault("leaf_sector_ids", list(stock.get("sector_ids", [])))
        paths = stock.get("sector_paths") or [sector_path(market, sid, names.get(sid, sid)) for sid in stock.get("sector_ids", [])]
        stock["classification_status"] = "classified" if paths else "unclassified"
        if not paths:
            paths = [sector_path(market, f"{market.lower()}_unclassified", "未分類")]
        stock["sector_paths"] = paths
        all_ids = set(stock.get("sector_ids", []))
        for path in paths:
            major_id, middle_id, small_id = path["major_id"], path["middle_id"], path["small_id"]
            for node_id, name, level, parent_id, ancestors in (
                (major_id, path["major_name"], "major", None, []),
                (middle_id, path["middle_name"], "middle", major_id, [major_id]),
                (small_id, path["small_name"], "small", middle_id, [major_id, middle_id]),
            ):
                nodes.setdefault(node_id, {"sector_id": node_id, "name": name, "level": level, "parent_id": parent_id, "ancestor_ids": ancestors, "mapping_version": HIERARCHY_VERSION})
                memberships.setdefault(node_id, {})[stock["symbol"]] = stock
                all_ids.add(node_id)
        stock["sector_ids"] = sorted(all_ids)
    exact_keys = {}
    for node_id, node in nodes.items():
        rows = list(memberships[node_id].values())
        eligible = [r for r in rows if r.get("eff_pr") is not None]
        strong = [r for r in eligible if r["eff_pr"] > 80 and r.get("aligned") is True]
        avg_frac = Fraction(sum(int(r["eff_pr"]) for r in eligible), len(eligible)) if eligible else None
        ratio_frac = Fraction(len(strong), len(eligible)) if eligible else None
        comp_frac = (Fraction(1, 2) * (ratio_frac * 100) + Fraction(1, 2) * avg_frac) if eligible else None
        exact_keys[node_id] = (comp_frac, ratio_frac, avg_frac)
        node.update(member_count=len(rows), active_count=len(eligible), eligible_count=len(eligible), strong_count=len(strong), screened_strong_count=sum(bool(r.get("strong_match")) for r in rows), avg_pr=round(float(avg_frac), 1) if avg_frac is not None else None, strong_ratio=round(float(ratio_frac), 6) if ratio_frac is not None else None, composite_score=round(float(comp_frac), 1) if comp_frac is not None else None, rank=None, partial_coverage=len(eligible) != len(rows))
    for level in ("major", "middle", "small"):
        ranked = sorted(
            (node for node in nodes.values() if node["level"] == level and node["active_count"] >= 5 and "unclassified" not in node["sector_id"]),
            key=lambda n: (-exact_keys[n["sector_id"]][0], -exact_keys[n["sector_id"]][1], -exact_keys[n["sector_id"]][2], -n["active_count"], n["name"], n["sector_id"]),
        )
        for rank, node in enumerate(ranked, 1):
            node["rank"] = rank
    for stock in stocks:
        stock["sector_names"] = [nodes[node_id]["name"] if node_id in nodes else names.get(node_id, node_id) for node_id in stock["sector_ids"]]
    return sorted(nodes.values(), key=lambda n: ({"major": 0, "middle": 1, "small": 2}[n["level"]], n["rank"] or 99999, n["name"]))
