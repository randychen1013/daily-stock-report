# Website filter options

- **Author:** Codex (requirements editor)
- **Date:** 2026-11-15 (Asia/Taipei)
- **Status:** Options for user selection during EGM clarification. This catalog does not approve every option for the first version or claim that controls have been implemented.

## Options supported by existing fields or calculation modules

| ID | Filter | Examples of the control | Current support and remaining work |
| --- | --- | --- | --- |
| F01 | Market and sector | TW or US; choose a fine sector | Present in the quick screener. Separate sector lists and retained browsing state still need design. |
| F02 | Relative-strength PR | PR > 80, PR >= 85, or a user-entered threshold | Formal and sample PR fields exist. Adjustable thresholds are not exposed in the quick screener. Keep the two ranking scopes distinct. |
| F03 | Close versus a moving average | Close above SMA50, SMA150, or SMA200 independently | Close and these SMA values are in the bundle. Add separate controls; missing values remain unknown. |
| F04 | Independent moving-average comparisons | SMA50 > SMA150; SMA50 > SMA200; SMA150 > SMA200 | Verification calculates these comparisons; the bundle has the needed SMA values. Add independent controls. |
| F05 | Full moving-average alignment | Close > SMA50 > SMA150 > SMA200 | Existing quick-screener preset. This does not claim to implement the full Minervini trend template. |
| F06 | Historical RS-line high | A new 252-session stock/benchmark ratio high occurred within the last 63 sessions | Calculation and bundle flag/date exist. Correct the current three-month-high wording and retain unknown status before exposing detailed filters. Filtering by how recently the event occurred is an additional control proposal. |
| F07 | Data availability | Known formal PR; labelled sample PR; insufficient price or indicator history | Some status fields already exist, while the bundle currently loses some unknown states. This is a proposed control plus necessary status preservation. Missing data must remain distinguishable from a known failed condition. |
| F08 | Price range and exchange | Minimum/maximum closing price; select an exchange | Close and exchange fields exist in the overview. Add independent controls, preserving each market's currency. Percentage distance from an SMA can also be derived after specifying the threshold and missing-value behavior. |
| F09 | Selected swing-low comparison | Benchmark makes a lower second low while the stock makes a higher second low | Calculation, combined-preview API, and settings workflows exist. This is not wired into the daily bundle screener. Requires explicit dates and confirmation/window settings, suitable low-price history, and integration. |
| F10 | Today's RS-line high | Within a 252-session window including today, the ratio touches or strictly exceeds the previous 251 sessions' high | Configurable core condition exists, but this is different from the bundle's historical RS event. It requires daily-screener integration and separate labels. |

These options reuse [verification fields](../../src/daily_stock_report/verification.py), [the current bundle](../../src/daily_stock_report/web_bundle.py), [the filter model](../../src/daily_stock_report/webapp/static/webapp/chart-model.mjs), and [the combined low-point preview](../../src/daily_stock_report/preview.py). Existing calculations do not guarantee complete current market coverage.

## Additional candidates requiring new calculation or data integration

| ID | Filter | Possible parameter | Work needed before calling it available |
| --- | --- | --- | --- |
| F11 | Recent price return | Return over 5, 20, or 60 market sessions | Define and calculate the new fields using consistent adjusted closing prices and valid calendar windows. |
| F12 | Closing-price breakout | New closing high over 20, 60, or 252 sessions | Define strict breakout versus touching a high, lookback boundaries, and history requirements. Intraday-high breakouts require separately verified OHLC. |
| F13 | Volume expansion | Current volume versus the previous 20-session average | Validate volume coverage and corporate-action units; define the comparison window and threshold. |
| F14 | Liquidity | Minimum average daily turnover or the previously requested six-month turnover total | Obtain or calculate consistent turnover values, currency and window; handle missing volume/amount data. |
| F15 | Market capitalization | Minimum or range within each market | Integrate dated capitalization or verified share-count data; define currencies and share classes. This is an earlier product requirement, not a completed bundle feature. |
| F16 | Additional technical signals | Moving-average slope/crosses, RSI, MACD, or ATR | Select each signal, formula, periods, and data requirements; implement and verify it. These are optional future capabilities. |

## Proposed first-version behavior

- Let users enable conditions independently and adjust supported thresholds. Follow the existing all-enabled-conditions-must-pass rule unless a different combination is explicitly selected and designed.
- Calculate market PR before applying sector or other viewing filters. Viewing a sector must not silently re-rank its members as though it were the full market.
- Show the resulting count, selected conditions, each market's actual data date, and insufficient-data status.
- Keep temporary browsing filters separate from confirmed daily notification settings. Changing a browsing filter does not itself save a strategy or change tomorrow's notifications.
- Reuse F01–F08 as the first-version proposal. Discuss F09–F10 separately because their calculation cores exist but the current daily website pipeline does not use them. F11–F16 remain optional expansion candidates.

The user requested this list of options; the selected first-version set and controls still await confirmation. This is a software feature catalog, not a claim about investment performance.
