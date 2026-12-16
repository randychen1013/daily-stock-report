# Website filter options

- **Author:** Codex (requirements editor)
- **Date:** 2026-12-16 (Asia/Taipei)
- **Status:** Confirmed and implemented in the daily bundle and responsive screener (`web_bundle.py`, `technical_indicators.py`, `sector_taxonomy.py`, `sector_hierarchy.py`, `chart-model.mjs`, `screener.mjs`). Current price is completed session close; missing or insufficient history stays unknown (`None`).

## Implemented filter families (`F01–F17` + Minervini + `rs_compare`)

| ID | Filter | Examples of the control | Implementation status |
| --- | --- | --- | --- |
| F01 | Market and hierarchical sector | TW or US; major, middle, or small/fine sector + instant sector search | Implemented with three-level hierarchy (`sector_hierarchy.py`), fine-grained US/TW industry & thematic ETF splits (`sector_taxonomy.py`, `extras.py`), multi-label membership, deduplicated parent totals, `/sectors/` ranking page, `#sector-search`, and deep links. |
| F02 | Relative-strength PR | `eff_pr` / `equity_eff_pr` thresholds (`>=` / `>`) and scope selector | Implemented for both mixed-asset primary PR and pure-equity reference PR while keeping formal vs. sample scopes distinct. |
| F03 | Daily close versus each moving average | `close > SMA50`, `close > SMA150`, `close > SMA200` | Implemented as three independent three-valued (`true` / `false` / `unknown`) flags on completed session close. |
| F04 | Independent moving-average comparisons | `SMA50 > SMA150`, `SMA50 > SMA200`, `SMA150 > SMA200` | Implemented independently with strict inequality and unknown preservation. |
| F05 | Full moving-average alignment & Minervini quick mode | `close > SMA50 > SMA150 > SMA200` and `minervini` quick mode | Implemented as quick presets (`aligned`, `minervini`) and independent conditions inside grouped filter drawers. |
| F06 | Historical RS-line high | New 252-session stock/benchmark ratio high within the last 63 sessions | Implemented with `rs_historical_high`, latest confirmed date, and three-valued unknown preservation. |
| F07 | Data availability | Formal PR, sample PR, unknown PR / missing indicators | Implemented via PR scope selector and explicit three-valued unknown option without coercing missing to false/zero. |
| F08 | Price range, SMA distance, and exchange | Close min/max, `distance_sma50/150/200`, exchange/board selector | Implemented in native market currency with independent controls. |
| F09 | Selected swing-low comparison | Benchmark lower second low while stock makes higher second low | Implemented at `/screener/lows/` with explicit `left`/`right`/`radius` bounds and `source_id` conflict checking. |
| F10 | Today's RS-line high | Ratio touches or exceeds 252-session high today | Implemented (`rs_today_high`) separately from F06 historical 63-session event. |
| F11 | Recent price return | `return_1`, `return_5`, `return_20`, `return_60` | Implemented in `technical_indicators.py` on adjusted closes over valid calendar windows (including 1-day daily % change). |
| F12 | Closing-price breakout | `breakout_20`, `breakout_60`, `breakout_252`, optional `high_days` (2–1000) | Strict adjusted close high over the last k sessions including today. `close_valid_span` must reach k before comparing `close_high_span` to k. Known zero volume invalidates the window. |
| F13 | Volume expansion | `volume_ratio20` (today volume / prior 20-session average) | Implemented using verified non-synthetic volume bars. |
| F14 | Liquidity | `avg_turnover20`, `turnover126` | Implemented as `close * volume` turnover estimates (explicitly labeled as estimates in UI). |
| F15 | Market capitalization | `market_cap` range within each market + human-unit quick chips | Implemented via daily-refreshed TW official company profiles (`t187ap03_L` / `mopsfin_t187ap03_O`) and rolling `as_of` raw/adjusted close estimates preserving `market_cap_shares_as_of`; absent metadata remains unknown. |
| F16 | Additional technical signals & sorting | `sma50/150/200_slope`, `rsi14`, `macd`/`macd_signal`/`macd_histogram`, `atr14`, `atr14_pct`, 12 sort modes | Implemented in `technical_indicators.py` and exposed in collapsible grouped `screener.mjs` filter drawers and `#stock-sort` (`strong_pr`, `pr_desc`, `ret1_desc`, `ret1_asc`, `ret5_desc`, `ret20_desc`, `vol_ratio_desc`, `turnover_desc`, `near_high_asc`, `mcap_desc`, `rs_gain_desc`, `symbol_asc`). |
| F17 | Volatility contraction | `contraction` with `metric`, `recent`, `prior`, `gap`, `offset`, `min_pct` | Compare two complete non-overlapping periods via [momentum.py](../../src/daily_stock_report/momentum.py) and authenticated `GET /screener/contraction/`. See [website instructions](../integrations/daily-screener-web.md) for timing, defaults and edge cases. |

These options use [verification fields](../../src/daily_stock_report/verification.py), [technical indicators](../../src/daily_stock_report/technical_indicators.py), [the SQLite bundle](../../src/daily_stock_report/web_bundle.py), [the filter model](../../src/daily_stock_report/webapp/static/webapp/chart-model.mjs), and [swing-low helpers](../../src/daily_stock_report/swings.py). Existing calculations do not by themselves certify complete upstream corporate-action coverage.

## Confirmed scope and behavior to design

- All F01–F17 filter families are required, including the fields and additional indicators previously shown as expansion options. Supporting all conditions does not mean automatically enabling them all at once. The user must be able to choose conditions and their supported parameters.
- Let users enable conditions independently and adjust supported thresholds. Follow the existing all-enabled-conditions-must-pass rule unless a different combination is explicitly selected and designed.
- Calculate market PR before applying sector or other viewing filters. Viewing a sector must not silently re-rank its members as though it were the full market.
- Show the resulting count, selected conditions, each market's actual data date, and insufficient-data status.
- Keep temporary browsing filters separate from confirmed daily notification settings. Changing a browsing filter does not itself save a strategy or change tomorrow's notifications.
- Use bounded implementation increments for existing-field filters, core integration, additional indicators and data acquisition, and hierarchy navigation. Such increments do not remove F09–F17 from the accepted scope. Source availability, formula choices and validation must be made explicit before a filter is presented as usable.

## Added hierarchy and price-comparison requirements

- Sector selection has major, middle, and small/fine levels, with a visible path and a stock list at each level. These levels describe the classification hierarchy, not market capitalization. Illustrative labels such as technology / semiconductors / memory are examples, not an approved taxonomy mapping.
- A stock can belong to multiple applicable classification paths. Parent totals must count a stock once within that parent, even when it belongs to multiple child groups. Preserve stable identifiers, source/version evidence, and explicit unclassified or missing-level states; do not invent a fine classification to fill a blank.
- Each of P > SMA50, P > SMA150, and P > SMA200 has an independently displayed result and filter control. Equality does not mean above; missing price or required history is unknown. Compare values on the same declared price basis before display rounding. These comparisons do not require the three averages to be in bullish order and do not mean that a crossover occurred today.
- Use the completed market session's closing price and matching daily SMA values. Preserve the declared adjustment basis and actual market date; no intraday quote feed is required.

The filter families, hierarchy and daily-close timing are confirmed requirements. Formula parameters and verified source availability are implementation details to document and test. This catalog does not claim investment performance or completed delivery.

## Added Minervini Trend Template conditions (2026-11-16)

- **SMA200 rising continuously for 1 month (`sma200_rising_1m`, `sma200_change_1m`)**: evaluates the trailing 21 consecutive `SMA200` values ending at the target session (requiring 220 consecutive non-null daily closes). True iff every adjacent daily step strictly increases (`sma200[k] > sma200[k - 1]` for all 20 transitions); False if any step is flat or decreasing when full 220-day history exists; `None` (unknown) when `< 220` valid sessions or any gap exists.
- **Close at least 25% above 52-week low (`above_52w_low_25pct`, `pct_above_52w_low`)**: evaluates the trailing 252 trading sessions ending today, computing adjusted intraday low per day (`adjusted_close * raw_low / raw_close`, returning `None` if any session in the 252-day window lacks valid close or OHLC). True iff `close >= low_52w * 1.25` (exact `Fraction` `current * 4 >= low_52w * 5`); boundary equality (`+25%`) is True.
- **Close within 25% of 52-week high (`within_52w_high_25pct`, `pct_below_52w_high`)**: evaluates the trailing 252 trading sessions using adjusted intraday high (`adjusted_close * raw_high / raw_close`, `None` if incomplete close or OHLC). True iff `close >= high_52w * 0.75` (exact `Fraction` `current * 4 >= high_52w * 3`); boundary equality (`25%` below high) is True. `pct_below_52w_high` expresses drawdown percentage from the 52-week high (`0` = at high, `<= 25` = within 25%).

## Added two-date relative-strength interval comparison (2026-11-17)

- **Two-date benchmark-relative RS improvement (`rs_compare`)**: given `benchmark` and two ordered market session dates `first < second`, compares exact adjusted closing ratios `RS(t) = close_stock(t) / close_benchmark(t)` without requiring swing-low left/right confirmation bars. Default mode checks strictly improved relative strength (`RS(second) > RS(first)`), reporting relative gain percentage `((RS(second) / RS(first)) - 1) * 100`. Supports optional `min_rs_gain_pct` threshold and optional `require_stock_non_decline` (`close_stock(second) >= close_stock(first)`). Missing, zero-trade, non-positive, or pre-listing dates remain `None` (unknown). Legacy `F09` strict swing-low comparison remains supported under `/screener/lows/`.
