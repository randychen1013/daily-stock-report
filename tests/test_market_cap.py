from datetime import date

import pytest

from daily_stock_report.market_cap import tw_market_cap_metadata


def row(**updates):
    return {"公司代號": "2330", "已發行普通股數或TDR原股發行股數": "1,000,000", "出表日期": "1151112", **updates}


def test_cap_uses_latest_known_shares_with_as_of_raw_close():
    raw = {"2330": {"2026-11-12": (1, 1, 1, 123.5, None), "2026-11-13": (1, 1, 1, 999, 10)}}
    result = tw_market_cap_metadata([row()], [], raw, as_of=date(2026, 11, 13))["2330"]
    assert result["market_cap"] == 999000000
    assert result["market_cap_as_of"] == "2026-11-13"
    assert result["market_cap_shares_as_of"] == "2026-11-12"
    assert result["market_cap_basis"] == "latest-known-issued-shares-times-as-of-raw-close"
    assert result["issued_shares"] == 1000000
    assert result["market_cap_currency"] == "TWD"


def test_tpex_uses_security_code_not_english_symbol():
    tpex = [{"SecuritiesCompanyCode": "1234", "Symbol": "COMPANY", "IssueShares": "50", "Date": "1151113"}]
    result = tw_market_cap_metadata([], tpex, {"1234": {"2026-11-13": (1, 1, 1, 10, 0)}}, as_of=date(2026, 11, 13))
    assert result["1234"]["market_cap"] == 500
    assert result["1234"]["market_cap_basis"] == "issued-common-shares-times-matching-date-raw-close"


def test_rolling_uses_latest_shares_with_as_of_close_and_falls_back_when_halted_on_as_of():
    rolled = tw_market_cap_metadata([row()], [], {"2330": {"2026-11-13": (1, 1, 1, 123, 1)}}, as_of=date(2026, 11, 13))
    assert rolled["2330"]["market_cap"] == 123000000
    assert rolled["2330"]["market_cap_as_of"] == "2026-11-13"
    assert rolled["2330"]["market_cap_shares_as_of"] == "2026-11-12"

    halted = tw_market_cap_metadata([row()], [], {"2330": {"2026-11-12": (1, 1, 1, 123.5, 1)}}, as_of=date(2026, 11, 13))
    assert halted["2330"]["market_cap"] == 123500000
    assert halted["2330"]["market_cap_as_of"] == "2026-11-12"
    assert halted["2330"]["market_cap_basis"] == "issued-common-shares-times-matching-date-raw-close"


@pytest.mark.parametrize("shares", [None, True, "0", "-1", "1.5", "1,23", "1股", "NaN", float("inf")])
def test_invalid_or_nonexplicit_shares_not_inferred_from_capital(shares):
    candidate = row(**{"已發行普通股數或TDR原股發行股數": shares, "實收資本額": "1000000000", "普通股每股面額": "10"})
    assert tw_market_cap_metadata([candidate], [], {"2330": {"2026-11-12": (1, 1, 1, 123, 1)}}, as_of=date(2026, 11, 13)) == {}


def test_future_or_conflicting_profiles_are_not_used():
    raw = {"2330": {"2026-11-12": (1, 1, 1, 123, 1)}}
    assert tw_market_cap_metadata([row(**{"出表日期": "1151114"})], [], raw, as_of=date(2026, 11, 13)) == {}
    assert tw_market_cap_metadata([row(), row(**{"已發行普通股數或TDR原股發行股數": "2"})], [], raw, as_of=date(2026, 11, 13)) == {}
