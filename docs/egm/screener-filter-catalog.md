# Website filter options

- **Author:** Codex (requirements editor)
- **Date:** 2026-11-15 (Asia/Taipei)
- **Status:** All listed filter families are confirmed scope. On 2026-11-15 the user confirmed current price as that day's close and explicitly directed implementation, including mobile and desktop support.

## Options supported by existing fields or calculation modules

| ID | Filter | Examples of the control | Current support and remaining work |
| --- | --- | --- | --- |
| F01 | Market and hierarchical sector | TW or US; choose a major, middle, or small/fine sector | Flat fine-sector selection exists. Add explicit major/middle/small hierarchy, paths and lists at each level, preserving multiple applicable memberships. Separate lists and retained browsing state still need design. |
| F02 | Relative-strength PR | PR > 80, PR >= 85, or a user-entered threshold | Formal and sample PR fields exist. Adjustable thresholds are not exposed in the quick screener. Keep the two ranking scopes distinct. |
| F03 | Daily close versus each moving average | Three separate flags: P > SMA50, P > SMA150, and P > SMA200 | P is explicitly confirmed as that day's close, aligned with the same daily session and adjusted price basis. Display/filter each result independently, distinguish equal/below from above, and preserve unknown values. |
| F04 | Independent moving-average comparisons | SMA50 > SMA150; SMA50 > SMA200; SMA150 > SMA200 | Verification calculates these comparisons; the bundle has the needed SMA values. Add independent controls. |
| F05 | Full moving-average alignment | Close > SMA50 > SMA150 > SMA200 | Existing quick-screener preset. This does not claim to implement the full Minervini trend template. |
| F06 | Historical RS-line high | A new 252-session stock/benchmark ratio high occurred within the last 63 sessions | Calculation and bundle flag/date exist. Correct the current three-month-high wording and retain unknown status before exposing detailed filters. Filtering by how recently the event occurred is an additional control proposal. |
| F07 | Data availability | Known formal PR; labelled sample PR; insufficient price or indicator history | Some status fields already exist, while the bundle currently loses some unknown states. This is a proposed control plus necessary status preservation. Missing data must remain distinguishable from a known failed condition. |
| F08 | Price range and exchange | Minimum/maximum closing price; select an exchange | Close and exchange fields exist in the overview. Add independent controls, preserving each market's currency. Percentage distance from an SMA can also be derived after specifying the threshold and missing-value behavior. |
| F09 | Selected swing-low comparison | Benchmark makes a lower second low while the stock makes a higher second low | Calculation, combined-preview API, and settings workflows exist. This is not wired into the daily bundle screener. Requires explicit dates and confirmation/window settings, suitable low-price history, and integration. |
| F10 | Today's RS-line high | Within a 252-session window including today, the ratio touches or strictly exceeds the previous 251 sessions' high | Configurable core condition exists, but this is different from the bundle's historical RS event. It requires daily-screener integration and separate labels. |

These options reuse [verification fields](../../src/daily_stock_report/verification.py), [the current bundle](../../src/daily_stock_report/web_bundle.py), [the filter model](../../src/daily_stock_report/webapp/static/webapp/chart-model.mjs), and [the combined low-point preview](../../src/daily_stock_report/preview.py). Existing calculations do not guarantee complete current market coverage.

## Confirmed filters requiring new calculation or data integration

| ID | Filter | Possible parameter | Work needed before calling it available |
| --- | --- | --- | --- |
| F11 | Recent price return | Return over 5, 20, or 60 market sessions | Define and calculate the new fields using consistent adjusted closing prices and valid calendar windows. |
| F12 | Closing-price breakout | New closing high over 20, 60, or 252 sessions | Define strict breakout versus touching a high, lookback boundaries, and history requirements. Intraday-high breakouts require separately verified OHLC. |
| F13 | Volume expansion | Current volume versus the previous 20-session average | Validate volume coverage and corporate-action units; define the comparison window and threshold. |
| F14 | Liquidity | Minimum average daily turnover or the previously requested six-month turnover total | Obtain or calculate consistent turnover values, currency and window; handle missing volume/amount data. |
| F15 | Market capitalization | Minimum or range within each market | Integrate dated capitalization or verified share-count data; define currencies and share classes. This is an earlier product requirement, not a completed bundle feature. |
| F16 | Additional technical signals | Moving-average slope/crosses, RSI, MACD, and ATR | All listed signal families are included in the user's selection. Specify each formula, periods, and data requirements; implement and verify them. They are not yet available in the screener. |

## Confirmed scope and behavior to design

- All F01–F16 filter families are required, including the fields and additional indicators previously shown as expansion options. Supporting all conditions does not mean automatically enabling them all at once. The user must be able to choose conditions and their supported parameters.
- Let users enable conditions independently and adjust supported thresholds. Follow the existing all-enabled-conditions-must-pass rule unless a different combination is explicitly selected and designed.
- Calculate market PR before applying sector or other viewing filters. Viewing a sector must not silently re-rank its members as though it were the full market.
- Show the resulting count, selected conditions, each market's actual data date, and insufficient-data status.
- Keep temporary browsing filters separate from confirmed daily notification settings. Changing a browsing filter does not itself save a strategy or change tomorrow's notifications.
- Use bounded implementation increments for existing-field filters, core integration, additional indicators and data acquisition, and hierarchy navigation. Such increments do not remove F09–F16 from the accepted scope. Source availability, formula choices and validation must be made explicit before a filter is presented as usable.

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
