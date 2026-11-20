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
    assert "us_bio_metabolic" in taxonomy.symbol_sectors["NVO"]
    assert "us_regional_banks" in taxonomy.symbol_sectors["RY"]
    assert taxonomy.symbol_sectors["CTVA"] == ("us_agribusiness",)
    assert taxonomy.unmapped_symbols == ("BLANK",)


def test_build_tw_sector_taxonomy_avoids_false_cross_matches_and_micro_tag_noise(tmp_path):
    ic_dir = tmp_path / "ic_pages"
    ic_dir.mkdir()
    (ic_dir / "L000.html").write_text(
        """
        <html><head><title>產業價值鏈資訊平台 > 印刷電路板產業鏈簡介</title></head><body>
        <div id="ic_link_L100">銅箔基板</div>
        <div id="companyList_L100"><a href="company_basic.php?stk_code=1303">南亞</a></div>
        </body></html>
        """,
        encoding="utf-8",
    )
    (ic_dir / "P000.html").write_text(
        """
        <html><head><title>產業價值鏈資訊平台 > 電機機械產業鏈簡介</title></head><body>
        <div id="ic_link_P200">電控元件</div>
        <div id="companyList_P200"><a href="company_basic.php?stk_code=1303">南亞</a></div>
        </body></html>
        """,
        encoding="utf-8",
    )
    (ic_dir / "5400.html").write_text(
        """
        <html><head><title>產業價值鏈資訊平台 > 雲端運算產業鏈簡介</title></head><body>
        <div id="ic_link_5410">雲端運算</div>
        <div id="companyList_5410"><a href="company_basic.php?stk_code=6870">騰雲</a></div>
        </body></html>
        """,
        encoding="utf-8",
    )
    (ic_dir / "R300.html").write_text(
        """
        <html><head><title>產業價值鏈資訊平台 > 電子商務產業鏈簡介</title></head><body>
        <div id="ic_link_R310">行銷廣告服務</div>
        <div id="ic_link_R320">店點開設管理</div>
        <div id="companyList_R310"><a href="company_basic.php?stk_code=6278">台表科</a></div>
        <div id="companyList_R320"><a href="company_basic.php?stk_code=6870">騰雲</a></div>
        </body></html>
        """,
        encoding="utf-8",
    )
    (ic_dir / "5700.html").write_text(
        """
        <html><head><title>產業價值鏈資訊平台 > 體驗科技產業鏈簡介</title></head><body>
        <div id="ic_link_5710">深度感測</div>
        <div id="ic_link_5720">培訓</div>
        <div id="companyList_5710"><a href="company_basic.php?stk_code=2362">藍天</a></div>
        <div id="companyList_5720"><a href="company_basic.php?stk_code=2362">藍天</a></div>
        </body></html>
        """,
        encoding="utf-8",
    )

    taxonomy = build_tw_sector_taxonomy(
        universe_symbols=["1303", "6870", "6278", "2362"],
        ic_pages_dir=ic_dir,
    )
    assert taxonomy.unmapped_symbols == ()
    assert taxonomy.symbol_sectors["1303"] == ("tw_pcb_ccl", "tw_robotics_ind")
    assert taxonomy.symbol_sectors["6870"] == ("tw_ai_cloud_sw", "tw_fintech_ecom")
    assert taxonomy.symbol_sectors["6278"] == ("tw_fintech_ecom",)
    assert taxonomy.symbol_sectors["2362"] == ("tw_xr_wearables",)
    assert not any(sid.startswith("tw_ic_") for sid in taxonomy.sector_names)


def test_build_us_sector_taxonomy_refines_3674_solar_and_maps_sic_and_bdcs(tmp_path):
    as_of = date(2026, 11, 12)
    samples = {
        "FSLR": {
            "ticker": "FSLR",
            "sic_code": "3674",
            "sic_description": "SEMICONDUCTORS & RELATED DEVICES",
            "description": "Designs and manufactures solar photovoltaic panels and modules for utility-scale solar projects.",
        },
        "GSIT": {
            "ticker": "GSIT",
            "sic_code": "3674",
            "sic_description": "SEMICONDUCTORS & RELATED DEVICES",
            "description": "Provider of high-performance semiconductor memory solutions and SRAM products.",
        },
        "AAOI": {
            "ticker": "AAOI",
            "sic_code": "3674",
            "sic_description": "SEMICONDUCTORS & RELATED DEVICES",
            "description": "Provider of fiber-optic networking products for data center and telecom markets.",
        },
        "CRDO": {
            "ticker": "CRDO",
            "sic_code": "3674",
            "sic_description": "SEMICONDUCTORS & RELATED DEVICES",
            "description": "Provides high-speed copper and optical interconnect connectivity solutions for AI networks.",
        },
        "ALGM": {
            "ticker": "ALGM",
            "sic_code": "3674",
            "sic_description": "SEMICONDUCTORS & RELATED DEVICES",
            "description": "Designer of sensor ICs and application-specific analog power ICs.",
        },
        "AMKR": {
            "ticker": "AMKR",
            "sic_code": "3674",
            "sic_description": "SEMICONDUCTORS & RELATED DEVICES",
            "description": "OSAT outsourced integrated circuit (IC) packaging and test service provider.",
        },
        "CMG": {
            "ticker": "CMG",
            "sic_code": "5812",
            "sic_description": "RETAIL-EATING PLACES",
            "description": "Operates fast-casual restaurants across North America.",
        },
        "HCA": {
            "ticker": "HCA",
            "sic_code": "8062",
            "sic_description": "SERVICES-GENERAL MEDICAL & SURGICAL HOSPITALS, NEC",
            "description": "Operates hospitals and surgery centers.",
        },
        "ARCC": {
            "ticker": "ARCC",
            "sic_code": None,
            "sic_description": None,
            "description": "A closed-ended specialty finance company and business development company.",
        },
        "PAC": {
            "ticker": "PAC",
            "sic_code": None,
            "sic_description": None,
            "description": "Operates and develops 12 international airports in Mexico.",
        },
        "SCAT": {
            "ticker": "SCAT",
            "sic_code": None,
            "sic_description": None,
            "description": "A blank check company formed for effecting a merger or business combination.",
        },
    }
    for sym, res in samples.items():
        _cached_details_file(tmp_path, sym, as_of, res)

    taxonomy = build_us_sector_taxonomy(
        universe_symbols=list(samples.keys()),
        metadata_dir=tmp_path,
        as_of=as_of,
    )
    assert taxonomy.unmapped_symbols == ()
    assert taxonomy.symbol_sectors["FSLR"] == ("us_clean_energy",)
    assert "us_memory_storage" in taxonomy.symbol_sectors["GSIT"]
    assert "us_optical_net" in taxonomy.symbol_sectors["AAOI"]
    assert "us_optical_net" in taxonomy.symbol_sectors["CRDO"]
    assert "us_power_semi" in taxonomy.symbol_sectors["ALGM"]
    assert "us_semi_equip" in taxonomy.symbol_sectors["AMKR"]
    assert taxonomy.symbol_sectors["CMG"] == ("us_food_beverage",)
    assert taxonomy.symbol_sectors["HCA"] == ("us_healthcare_services",)
    assert taxonomy.symbol_sectors["ARCC"] == ("us_bdc_closed_end",)
    assert taxonomy.symbol_sectors["PAC"] == ("us_shipping_logistics",)
    assert taxonomy.symbol_sectors["SCAT"] == ("us_spac_blank_checks",)
    assert not any(sid.startswith("us_sic_") for sid in taxonomy.sector_names)


def test_build_us_sector_taxonomy_prefers_per_symbol_metadata_overrides(tmp_path):
    base_dir = tmp_path / "base"
    base_dir.mkdir(mode=0o700)
    override_dir = tmp_path / "override"
    override_dir.mkdir(mode=0o700)
    base_date = date(2026, 11, 12)
    override_date = date(2026, 11, 18)

    _cached_details_file(base_dir, "OLD", base_date, {
        "ticker": "OLD", "sic_code": "5812", "sic_description": "RETAIL-EATING PLACES",
        "description": "Fast-casual restaurant chain.",
    })
    _cached_details_file(override_dir, "NEWIPO", override_date, {
        "ticker": "NEWIPO", "sic_code": "3674", "sic_description": "SEMICONDUCTORS & RELATED DEVICES",
        "description": "Semiconductor memory and HBM DRAM solutions.",
    })

    taxonomy = build_us_sector_taxonomy(
        universe_symbols=["OLD", "NEWIPO"],
        metadata_dir=base_dir,
        as_of=base_date,
        override_dir=override_dir,
        override_as_of_by_symbol={"NEWIPO": override_date},
    )
    assert taxonomy.unmapped_symbols == ()
    assert taxonomy.symbol_sectors["OLD"] == ("us_food_beverage",)
    assert "us_memory_storage" in taxonomy.symbol_sectors["NEWIPO"]


def test_build_us_sector_taxonomy_splits_biopharma_banks_saas_metals_and_medtech(tmp_path):
    as_of = date(2026, 11, 12)
    samples = {
        "ONC": {
            "ticker": "ONC", "sic_code": "2836", "sic_description": "BIOLOGICAL PRODUCTS",
            "description": "Clinical-stage immuno-oncology and CAR-T cancer therapies.",
        },
        "GENE": {
            "ticker": "GENE", "sic_code": "2834", "sic_description": "PHARMACEUTICAL PREPARATIONS",
            "description": "Develops CRISPR gene editing and mRNA therapies for rare diseases.",
        },
        "REG": {
            "ticker": "REG", "sic_code": "6022", "sic_description": "STATE COMMERCIAL BANKS",
            "description": "Regional commercial bank serving small business deposits.",
        },
        "PAY": {
            "ticker": "PAY", "sic_code": "6199", "sic_description": "FINANCE SERVICES",
            "description": "Provides digital payment processing and point-of-sale consumer lending.",
        },
        "AIAPP": {
            "ticker": "AIAPP", "sic_code": "7372", "sic_description": "SERVICES-PREPACKAGED SOFTWARE",
            "description": "Enterprise generative AI and data analytics platform.",
        },
        "GLDCO": {
            "ticker": "GLDCO", "sic_code": "1040", "sic_description": "GOLD AND SILVER ORES",
            "description": "Operates gold and silver mining properties.",
        },
        "SURG": {
            "ticker": "SURG", "sic_code": "3841", "sic_description": "SURGICAL INSTRUMENTS",
            "description": "Manufactures robotic surgery and cardiovascular catheter implants.",
        },
        "OILX": {
            "ticker": "OILX", "sic_code": "1311", "sic_description": "CRUDE PETROLEUM & NATURAL GAS",
            "description": "Upstream oil and gas exploration and production.",
        },
        "NOSIC": {
            "ticker": "NOSIC", "sic_code": None, "sic_description": None,
            "description": "Sets the gold standard for enterprise software workflows.",
        },
    }
    for sym, res in samples.items():
        _cached_details_file(tmp_path, sym, as_of, res)

    taxonomy = build_us_sector_taxonomy(universe_symbols=list(samples), metadata_dir=tmp_path, as_of=as_of)
    assert "us_bio_oncology" in taxonomy.symbol_sectors["ONC"]
    assert "us_bio_gene_rna" in taxonomy.symbol_sectors["GENE"]
    assert taxonomy.symbol_sectors["REG"] == ("us_regional_banks",)
    assert "us_fintech_payments" in taxonomy.symbol_sectors["PAY"]
    assert "us_ai_data_sw" in taxonomy.symbol_sectors["AIAPP"]
    assert "us_precious_metals" in taxonomy.symbol_sectors["GLDCO"]
    assert "us_surgical_devices" in taxonomy.symbol_sectors["SURG"]
    assert taxonomy.symbol_sectors["OILX"] == ("us_oil_ep_services",)
    assert "us_precious_metals" not in taxonomy.symbol_sectors["NOSIC"]


def test_build_tw_sector_taxonomy_splits_pc_food_display_bio_medtech_and_sw(tmp_path):
    ic_dir = tmp_path / "ic_pages"
    ic_dir.mkdir()
    (ic_dir / "F000.html").write_text(
        """
        <html><head><title>產業價值鏈資訊平台 > 電腦及週邊設備產業鏈簡介</title></head><body>
        <div id="ic_link_F100">筆記型電腦</div>
        <div id="ic_link_F200">連接線</div>
        <div id="ic_link_F300">安全監控系統</div>
        <div id="ic_link_F400">其他電腦及週邊設備</div>
        <div id="companyList_F100"><a href="company_basic.php?stk_code=2382">廣達</a></div>
        <div id="companyList_F200"><a href="company_basic.php?stk_code=3665">貿聯</a></div>
        <div id="companyList_F300"><a href="company_basic.php?stk_code=5251">天鉞電</a></div>
        <div id="companyList_F400"><a href="company_basic.php?stk_code=2301">光寶科</a></div>
        </body></html>
        """,
        encoding="utf-8",
    )
    (ic_dir / "B000.html").write_text(
        """
        <html><head><title>產業價值鏈資訊平台 > 生技醫療產業鏈簡介</title></head><body>
        <div id="ic_link_B100">幹細胞開發</div>
        <div id="ic_link_B200">隱型眼鏡</div>
        <div id="ic_link_B300">生物檢測</div>
        <div id="ic_link_B400">保健食品代理銷售及通路</div>
        <div id="companyList_B100"><a href="company_basic.php?stk_code=4195">基米</a></div>
        <div id="companyList_B200"><a href="company_basic.php?stk_code=1565">精華</a></div>
        <div id="companyList_B300"><a href="company_basic.php?stk_code=4743">合一</a></div>
        <div id="companyList_B400"><a href="company_basic.php?stk_code=8436">大江</a></div>
        </body></html>
        """,
        encoding="utf-8",
    )
    taxonomy = build_tw_sector_taxonomy(
        universe_symbols=["2382", "3665", "5251", "2301", "4195", "1565", "4743", "8436"],
        ic_pages_dir=ic_dir,
    )
    assert taxonomy.symbol_sectors["2382"] == ("tw_pc_systems",)
    assert taxonomy.symbol_sectors["3665"] == ("tw_connectors_cables",)
    assert taxonomy.symbol_sectors["5251"] == ("tw_security_surveillance",)
    assert taxonomy.symbol_sectors["2301"] == ("tw_pc_peripherals",)
    assert taxonomy.symbol_sectors["4195"] == ("tw_regen_cell_bio",)
    assert taxonomy.symbol_sectors["1565"] == ("tw_contact_lens",)
    assert taxonomy.symbol_sectors["4743"] == ("tw_ivd_testing",)
    assert taxonomy.symbol_sectors["8436"] == ("tw_health_supplements",)
