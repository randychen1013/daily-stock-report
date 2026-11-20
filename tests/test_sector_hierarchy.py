from daily_stock_report.market_data.sector_taxonomy import (
    TW_FINE_RULES,
    US_DESCRIPTION_RULES,
    US_MISSING_SIC_FALLBACK_RULES,
    US_SIC_RULES,
)
from daily_stock_report.sector_hierarchy import enrich_hierarchy, sector_path


def test_three_levels_and_parent_membership_deduplicate_overlapping_leaves():
    rows = [{"symbol": "A", "sector_ids": ["tw_memory", "tw_foundry"], "eff_pr": 90, "aligned": True, "strong_match": True}]
    leaves = [{"sector_id": "tw_memory", "name": "記憶體"}, {"sector_id": "tw_foundry", "name": "晶圓代工"}]
    nodes = enrich_hierarchy("TW", rows, leaves)
    major = next(n for n in nodes if n["level"] == "major")
    middle = next(n for n in nodes if n["level"] == "middle")
    assert major["member_count"] == middle["member_count"] == 1
    assert middle["parent_id"] == major["sector_id"]
    assert len(rows[0]["sector_paths"]) == 2
    assert major["sector_id"] in rows[0]["sector_ids"]
    assert middle["sector_id"] in rows[0]["sector_ids"]
    assert major["rank"] is None


def test_unknown_leaf_retains_explicit_unclassified_parent():
    path = sector_path("US", "unknown", "Undocumented Sector")
    assert path["classification_status"] == "unclassified_parent"
    assert path["small_name"] == "Undocumented Sector"


def test_unclassified_stock_remains_browsable_in_explicit_group():
    stocks = [{"symbol": f"U{i}", "sector_ids": [], "eff_pr": 95, "aligned": True, "strong_match": True} for i in range(6)]
    nodes = enrich_hierarchy("US", stocks, [])
    assert stocks[0]["classification_status"] == "unclassified"
    assert stocks[0]["leaf_sector_ids"] == []
    assert "us_unclassified" in stocks[0]["sector_ids"]
    unclassified_node = next(n for n in nodes if n["sector_id"] == "us_unclassified")
    assert unclassified_node["member_count"] == 6
    assert unclassified_node["rank"] is None


def test_all_catalog_fine_sectors_map_to_classified_hierarchy_parents():
    for sector_id, name, _ in TW_FINE_RULES:
        path = sector_path("TW", sector_id, name)
        assert path["classification_status"] == "mapped_parent", f"TW sector {sector_id} was not mapped"
    for item in (*US_SIC_RULES, *US_DESCRIPTION_RULES, *US_MISSING_SIC_FALLBACK_RULES):
        sector_id, name = item[0], item[1]
        path = sector_path("US", sector_id, name)
        assert path["classification_status"] == "mapped_parent", f"US sector {sector_id} was not mapped"
    assert sector_path("US", "us_mining_metals", "鋼鐵、鋁材與基礎金屬 (Steel & Industrial Metals)")["major_id"] == "us_major_materials"
    assert sector_path("TW", "tw_health_supplements", "保健食品與食品生技")["major_id"] == "tw_major_consumer"
    for market, sid, name, expected_mid in (
        ("US", "us_etf_leveraged_inv", "槓桿與反向 ETF", "us_middle_etf_etf_leveraged"),
        ("US", "us_etf_fixed_income", "債券與固定收益 ETF", "us_middle_etf_etf_bond"),
        ("US", "us_etf_income_options", "高股息與選擇權收益 ETF", "us_middle_etf_etf_income"),
        ("US", "us_etf_tech_thematic", "科技與產業主題 ETF", "us_middle_etf_etf_thematic"),
        ("US", "us_etf_us_equity", "美股大盤與風格因子 ETF", "us_middle_etf_etf_equity"),
        ("TW", "tw_etf_leveraged_inv", "台股槓桿與反向 ETF", "tw_middle_etf_etf_leveraged"),
        ("TW", "tw_etf_bond", "台股債券 ETF", "tw_middle_etf_etf_bond"),
        ("TW", "tw_etf_dividend", "台股高股息與收益 ETF", "tw_middle_etf_etf_income"),
        ("TW", "tw_etf_intl_thematic", "海外與原物料主題 ETF", "tw_middle_etf_etf_thematic"),
        ("TW", "tw_etf_tech_sector", "台股科技與產業 ETF", "tw_middle_etf_etf_thematic"),
        ("TW", "tw_etf_broad", "台股大盤與市值型 ETF", "tw_middle_etf_etf_equity"),
    ):
        path = sector_path(market, sid, name)
        assert path["classification_status"] == "mapped_parent"
        assert path["middle_id"] == expected_mid


def test_etf_and_emerging_hierarchy_do_not_pollute_equity_rankings():
    assert sector_path("TW", "tw_etf_listed", "上市 ETF")["classification_status"] == "mapped_parent"
    assert sector_path("TW", "tw_etf_listed", "上市 ETF")["major_id"] == "tw_major_etf"
    assert sector_path("TW", "tw_etf_otc", "上櫃 ETF")["major_id"] == "tw_major_etf"
    assert sector_path("US", "us_etf_arca", "NYSE Arca ETF")["major_id"] == "us_major_etf"

    stocks = [
        *[
            {"symbol": f"BIO{i}", "eff_pr": 90, "aligned": True, "strong_match": True, "sector_ids": ["tw_exchange_22"]}
            for i in range(5)
        ],
        {"symbol": "7924", "eff_pr": None, "aligned": False, "strong_match": False, "sector_ids": ["tw_exchange_22"]},
        {"symbol": "0050", "eff_pr": None, "aligned": True, "strong_match": False, "sector_ids": ["tw_etf_listed"]},
    ]
    nodes = enrich_hierarchy(
        "TW",
        stocks,
        [{"sector_id": "tw_exchange_22", "name": "生技醫療業"}, {"sector_id": "tw_etf_listed", "name": "上市 ETF"}],
    )
    by_id = {n["sector_id"]: n for n in nodes}
    bio = by_id["tw_exchange_22"]
    assert bio["member_count"] == 6
    assert bio["active_count"] == 5
    assert bio["avg_pr"] == 90.0
    assert bio["rank"] == 1
    assert bio["partial_coverage"] is True
    etf = by_id["tw_etf_listed"]
    assert etf["member_count"] == 1
    assert etf["active_count"] == 0
    assert etf["rank"] is None
