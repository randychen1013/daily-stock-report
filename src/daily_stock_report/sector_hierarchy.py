"""Versioned navigation hierarchy over source-backed, multi-label sector leaves.

Parent groupings are an explicit editorial navigation mapping, not a claim that
the exchange supplied this three-level taxonomy. Unmatched leaves remain visible
under an unclassified branch rather than receiving an invented industry label.
"""

import re

HIERARCHY_VERSION = "sector-navigation-v1"

_RULES = (
    (r"memory|foundry|semi|power_semi|ai_compute|記憶體|半導體|晶圓|封裝|IC設計|功率元件", "technology", "科技", "semiconductors", "半導體"),
    (r"thermal|servers|optical_net|comms|electronic|pcb|passive|connector|display|網通|散熱|電子|電腦|光電|電路板|伺服器|連接器", "technology", "科技", "hardware", "電子與硬體"),
    (r"software|saas|cyber|ai_cloud|軟體|資安|雲端|數據", "technology", "科技", "software", "軟體與數位服務"),
    (r"telecom|電信", "communication", "通訊服務", "telecom", "電信通訊"),
    (r"bio|pharma|生技|製藥|新藥", "healthcare", "醫療保健", "biopharma", "生技製藥"),
    (r"medtech|healthcare|醫療|醫保|生命科學", "healthcare", "醫療保健", "medical", "醫療設備與服務"),
    (r"insurance|保險", "financials", "金融", "insurance", "保險"),
    (r"finance|bank|fintech|bdc|spac|crypto|金融|銀行|證券|信貸|加密|空白支票", "financials", "金融", "finance", "金融與資本市場"),
    (r"reit|real_estate|不動產|建材|營造|construction", "real_estate", "不動產與建設", "property", "不動產與建築"),
    (r"clean_energy|green|solar|綠能|太陽能|儲能", "energy", "能源與公用事業", "clean_energy", "綠能與儲能"),
    (r"oil_gas|utilities|power_infra|天然氣|石油|電力|公用|油電", "energy", "能源與公用事業", "power_energy", "能源與電力"),
    (r"steel|metal|mining|chem|plastic|paper|金屬|礦業|鋼鐵|化工|塑化|造紙|材料", "materials", "原物料", "materials", "金屬與材料"),
    (r"shipping|logistic|航運|物流|倉儲", "industrials", "工業", "transport", "運輸物流"),
    (r"aerospace|def|robot|industrial|precision|auto|ev_|航太|軍工|工業|機械|汽車|車用|電動車|自動化|精密", "industrials", "工業", "manufacturing", "製造與工業設備"),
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
    for node_id, node in nodes.items():
        rows = list(memberships[node_id].values())
        eligible = [r for r in rows if r.get("eff_pr") is not None]
        strong = [r for r in eligible if r["eff_pr"] > 80 and r.get("aligned") is True]
        average = sum(r["eff_pr"] for r in eligible) / len(eligible) if eligible else None
        ratio = len(strong) / len(eligible) if eligible else None
        node.update(member_count=len(rows), active_count=len(eligible), eligible_count=len(eligible), strong_count=len(strong), screened_strong_count=sum(bool(r.get("strong_match")) for r in rows), avg_pr=round(average, 1) if average is not None else None, strong_ratio=round(ratio, 6) if ratio is not None else None, composite_score=round(0.5 * (ratio * 100) + 0.5 * average, 1) if eligible else None, rank=None, partial_coverage=len(eligible) != len(rows))
    for level in ("major", "middle", "small"):
        ranked = sorted((node for node in nodes.values() if node["level"] == level and node["active_count"] >= 5), key=lambda n: (-n["composite_score"], -n["avg_pr"], n["sector_id"]))
        for rank, node in enumerate(ranked, 1):
            node["rank"] = rank
    for stock in stocks:
        stock["sector_names"] = [nodes[node_id]["name"] if node_id in nodes else names.get(node_id, node_id) for node_id in stock["sector_ids"]]
    return sorted(nodes.values(), key=lambda n: ({"major": 0, "middle": 1, "small": 2}[n["level"]], n["rank"] or 99999, n["name"]))
