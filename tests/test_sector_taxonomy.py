"""Tests for TW and US fine-grained sector taxonomy builders."""

import base64
from datetime import date
import hashlib
import json

from daily_stock_report.market_data.sector_taxonomy import (
    build_tw_sector_taxonomy,
    build_us_sector_taxonomy,
)


def _cached_details_file(root, symbol: str, as_of: date, results: dict) -> None:
    payload = {"status": "OK", "results": results}
    raw = json.dumps(payload).encode("utf-8")
    digest = hashlib.sha256(symbol.encode("utf-8")).hexdigest()
    record = {
        "raw_base64": base64.b64encode(raw).decode("ascii"),
        "request_url": f"https://api.massive.com/v3/reference/tickers/{symbol}?date={as_of.isoformat()}",
        "retrieved_at": "2026-11-14T00:00:00+00:00",
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    (root / f"details-{digest}.json").write_text(json.dumps(record), encoding="utf-8")
    (root / f"details-{digest}.json").chmod(0o600)


def test_build_tw_sector_taxonomy_parses_ic_tpex_and_falls_back_by_exchange_industry(tmp_path):
    ic_dir = tmp_path / "ic_pages"
    ic_dir.mkdir()
    (ic_dir / "D000.html").write_text(
        """
        <html><head><title>產業價值鏈資訊平台 > 半導體產業鏈簡介</title></head><body>
        <div id="sc_link_D150" class="subchain"><span>&#9658;</span>&nbsp;記憶體IC&nbsp;(2家)</div>
        <div id="sc_link_D180" class="subchain"><span>&#9658;</span>&nbsp;電源管理IC&nbsp;(1家)</div>
        <div id="sc_link_D330" class="subchain"><span>&#9658;</span>&nbsp;其他IC/二極體製造&nbsp;(1家)</div>
        <div id="ic_link_D100">IC設計</div>
        <div id="companyList_D100">
          <a href="company_basic.php?stk_code=2344">華邦電</a>
          <a href="company_basic.php?stk_code=8299">群聯</a>
        </div>
        <table id="sc_company_D150">
          <tr><td><a href="company_basic.php?stk_code=2344">華邦電</a></td>
              <td><a href="company_basic.php?stk_code=2408">南亞科</a></td></tr>
        </table>
        <table id="sc_company_D180">
          <tr><td><a href="company_basic.php?stk_code=8261">富鼎</a></td></tr>
        </table>
        <table id="sc_company_D330">
          <tr><td><a href="company_basic.php?stk_code=2481">強茂</a></td></tr>
        </table>
        </body></html>
        """,
        encoding="utf-8",
    )
    (ic_dir / "F000.html").write_text(
        """
        <html><head><title>產業價值鏈資訊平台 > 電腦及週邊設備產業鏈簡介</title></head><body>
        <div id="ic_link_FB00">散熱片、風扇馬達、散熱模組</div>
        <div id="companyList_FB00">
          <a href="company_basic.php?stk_code=3017">奇鋐</a>
          <a href="company_basic.php?stk_code=3324">雙鴻</a>
        </div>
        </body></html>
        """,
        encoding="utf-8",
    )

    taxonomy = build_tw_sector_taxonomy(
        universe_symbols=["2344", "2408", "8299", "8261", "2481", "3017", "3324", "2363"],
        ic_pages_dir=ic_dir,
        twse_companies=[{"公司代號": "2363", "產業別": "24"}],
        tpex_companies=[],
    )
    assert taxonomy.unmapped_symbols == ()
    assert "tw_memory" in taxonomy.symbol_sectors["2344"]
    assert "tw_memory" in taxonomy.symbol_sectors["2408"]
    assert taxonomy.sector_names["tw_memory"] == "記憶體"
    assert "tw_thermal" in taxonomy.symbol_sectors["3017"]
    assert "tw_thermal" in taxonomy.symbol_sectors["3324"]
    assert taxonomy.sector_names["tw_thermal"] == "散熱與熱管理"
    assert not any(name == "其他" for name in taxonomy.sector_names.values())
    assert "tw_power" in taxonomy.symbol_sectors["2481"]
    assert "tw_pmic" in taxonomy.symbol_sectors["8261"]
    assert taxonomy.symbol_sectors["2363"] == ("tw_exchange_24",)
    assert taxonomy.sector_names["tw_exchange_24"] == "半導體業"


def test_build_us_sector_taxonomy_combines_sic_and_business_description(tmp_path):
    as_of = date(2026, 11, 12)
    _cached_details_file(
        tmp_path,
        "MU",
        as_of,
        {
            "ticker": "MU",
            "sic_code": "3674",
            "sic_description": "SEMICONDUCTORS & RELATED DEVICES",
            "description": "Designs and manufactures DRAM, NAND flash memory and HBM products.",
        },
    )
    _cached_details_file(
        tmp_path,
        "VRT",
        as_of,
        {
            "ticker": "VRT",
            "sic_code": "3679",
            "sic_description": "ELECTRONIC COMPONENTS, NEC",
            "description": "Provides critical data center thermal management, liquid cooling and power infrastructure.",
        },
    )
    _cached_details_file(
        tmp_path,
        "ON",
        as_of,
        {
            "ticker": "ON",
            "sic_code": "3674",
            "sic_description": "SEMICONDUCTORS & RELATED DEVICES",
            "description": "Supplies silicon carbide SiC power semiconductors and MOSFETs for EVs.",
        },
    )
    _cached_details_file(
        tmp_path,
        "SPACU",
        as_of,
        {"ticker": "SPACU", "sic_code": "6770", "sic_description": "BLANK CHECKS", "description": ""},
    )

    taxonomy = build_us_sector_taxonomy(
        universe_symbols=("MU", "VRT", "ON", "SPACU", "MISSING"),
        metadata_dir=tmp_path,
        as_of=as_of,
    )
    assert "us_memory_storage" in taxonomy.symbol_sectors["MU"]
    assert "us_thermal_cooling" in taxonomy.symbol_sectors["VRT"]
    assert "us_power_infra" in taxonomy.symbol_sectors["VRT"]
    assert "us_power_semi" in taxonomy.symbol_sectors["ON"]
    assert taxonomy.symbol_sectors["SPACU"] == ("us_spac_blank_checks",)
    assert taxonomy.unmapped_symbols == ("MISSING",)


def test_build_us_sector_taxonomy_handles_adrs_missing_sic_photonics_and_agriculture(tmp_path):
    as_of = date(2026, 11, 12)
    samples = {
        "ARM": {
            "ticker": "ARM",
            "sic_code": None,
            "sic_description": None,
            "description": "Arm Holdings is the IP owner and developer of the Arm architecture used in CPUs.",
        },
        "COHR": {
            "ticker": "COHR",
            "sic_code": "3827",
            "sic_description": "OPTICAL INSTRUMENTS & LENSES",
            "description": "Coherent is a photonics and optical transceiver technology company.",
        },
        "NVO": {
            "ticker": "NVO",
            "sic_code": None,
            "sic_description": None,
            "description": "Global biopharmaceutical maker focused on diabetes and obesity therapeutics.",
        },
        "RY": {
            "ticker": "RY",
            "sic_code": None,
            "sic_description": None,
            "description": "Royal Bank of Canada provides retail banking and wealth management services.",
        },
        "CTVA": {
            "ticker": "CTVA",
            "sic_code": "0100",
            "sic_description": None,
            "description": "Corteva is a crop protection pure-play agricultural company.",
        },
        "BLANK": {
            "ticker": "BLANK",
            "sic_code": None,
            "sic_description": None,
            "description": "",
        },
    }
    for sym, res in samples.items():
        _cached_details_file(tmp_path, sym, as_of, res)

    taxonomy = build_us_sector_taxonomy(
        universe_symbols=list(samples.keys()),
        metadata_dir=tmp_path,
        as_of=as_of,
    )
    assert "us_ai_compute" in taxonomy.symbol_sectors["ARM"]
    assert "us_optical_net" in taxonomy.symbol_sectors["COHR"]
    assert "us_biopharma" in taxonomy.symbol_sectors["NVO"]
    assert "us_banks_finance" in taxonomy.symbol_sectors["RY"]
    assert taxonomy.symbol_sectors["CTVA"] == ("us_agribusiness",)
    assert taxonomy.unmapped_symbols == ("BLANK",)
