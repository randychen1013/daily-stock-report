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
    stocks = [{"symbol": "U", "sector_ids": [], "eff_pr": None, "aligned": None}]
    nodes = enrich_hierarchy("US", stocks, [])
    assert stocks[0]["classification_status"] == "unclassified"
    assert stocks[0]["leaf_sector_ids"] == []
    assert "us_unclassified" in stocks[0]["sector_ids"]
    assert next(n for n in nodes if n["sector_id"] == "us_unclassified")["member_count"] == 1
