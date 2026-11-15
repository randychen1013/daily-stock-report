# Quick stock browsing website: working hypothesis

- **Author:** Codex (requirements editor)
- **Date:** 2026-11-15 (Asia/Taipei)
- **Status:** Implementation explicitly authorized on 2026-11-15 after clarification. The user confirmed that current price means that day's closing price and directed completion of the visual website, daily Gmail, daily data and website/notification updates. Independent implementation review will follow working increments; no further routine clarification gate is required.

## Confirmed request

Build on the current stock list so the user can browse stocks quickly, compare two independently selected instruments in vertically stacked panes, switch to a single pane, browse by sector, and apply different filters including technical conditions. Comparing a stock with the market is one supported use case. Use EGM to confirm the details before proceeding.

The current request expands the earlier stock-above-market layout: both comparison panes can select their own instruments. The earlier requirement for synchronized dates and visible time ranges remains in force. TW and US remain separate screening markets; fine sector classifications may overlap. The verification list uses TAIEX for TW and QQQ for US. Available chart instruments and cross-market comparison remain to be clarified; chart selection does not itself change the verification benchmarks.

### Browsing workflow confirmed on 2026-11-15

- The interaction should feel like quickly moving through the symbols in a TradingView list: changing the selected stock updates the chart for continued browsing. This is a requested interaction reference, not a requirement to reproduce every TradingView feature.
- Each sector has its own stock list that the user can browse.
- A separate statistics page should recommend sectors that are currently strong, helping the user choose which sectors to browse first. The user explicitly confirmed this purpose. The presentation, recency policy, and details of the recommendations still need design.
- Both the upper and lower panes can independently change instruments, allowing two different instruments to be compared. The user can also display just one pane. These behaviors were explicitly clarified after the initial request to switch the comparison view.
- Daily processing must update the website as well as Notion, LINE, and Gmail, so the user can view the new results on the site. This is an explicit delivery requirement, not an optional export.
- All filter families in [the catalog](screener-filter-catalog.md) are required, including the previously listed expansion indicators and data-dependent filters. Implementation increments may sequence the work but must not silently drop these conditions. Providing all controls does not automatically enable every condition.
- Sector classification must offer major, middle, and small/fine levels, with browsing lists at each level. Preserve the earlier multiple-membership requirement. This is a classification hierarchy, not a company-size filter.
- Show and filter three separate comparisons: that day's closing price above SMA50, above SMA150, and above SMA200. Use the same completed daily session and declared price basis for prices and averages. This is independent of the full moving-average order; intraday quotes are not required.
- Support both mobile and desktop with layouts and controls suited to each: touch browsing and accessible filter/list navigation on mobile, a parallel list/chart workspace on desktop, and usable single/two-pane chart modes on both.

### Daily website update specification supplement

The following acceptance draft makes the newly confirmed daily-update requirement reviewable. It is not an implementation-completion claim.

1. After new market data has arrived and the required checks have completed, the daily workflow updates the website's stock lists, sector lists, sector recommendations, and chart data. Use the same identifiable result version and per-market data dates as the corresponding notifications.
2. Track website availability and each external notification independently. A notification failure must not prevent an otherwise ready website update; a generated bundle or accepted notification alone does not prove that the served website has updated.
3. Show each market's data date, the website update time, coverage, and processing state. If the new run fails or remains incomplete, keep the previous usable result clearly dated and show the failed/pending update state. Any available partial result must be explicitly labelled and must not overwrite a complete result while claiming to be complete.
4. Publish a consistent version of the website data. A change of snapshot must not mix yesterday's list with today's chart or statistics. Corrections for the same market date must also be identifiable as a new data version.
5. Verify a successful daily update through the served website, and verify failures, partial results, repeated runs, and same-date corrections. The existing member access rules continue to apply.

Current-price timing is resolved as the completed daily close. Implementation uses snapshot polling to discover updated site results. Deployment, acquisition coverage and notification credentials must be verified separately; a local bundle is not proof of a live hosted service or successful delivery.

## Current code baseline

This is a source inventory against `main` at `64e7cff`, not a runtime or visual acceptance result. Private market data and credentials were not inspected.

- `/screener/` already provides market tabs, sector pills and a selector, a stock sidebar, search, sorting, previous/next controls, and keyboard navigation. See [template](../../src/daily_stock_report/webapp/templates/webapp/screener.html) and [controller](../../src/daily_stock_report/webapp/static/webapp/screener.mjs).
- The upper pane shows stock daily candles and optional SMA50/150/200 overlays. The synchronized lower pane can show benchmark candles, the RS ratio, or both. Its initial benchmark comes from the data bundle.
- Technical presets are mutually exclusive: strong, RS high, moving-average alignment, or all. Sector and search further narrow the selected preset. There are no independent technical-condition controls or editable PR thresholds. See [filter model](../../src/daily_stock_report/webapp/static/webapp/chart-model.mjs).
- The current source is a daily SQLite bundle or a configured fallback snapshot, rather than an explicitly chosen saved report or watchlist. See [source selection](../../src/daily_stock_report/webapp/chart_source.py) and [bundle](../../src/daily_stock_report/web_bundle.py).
- Sector summaries already contain average PR, strong-stock proportion, composite score, member counts, and coverage metadata. The screener exposes some of these values, while the workbook and report provide broader summaries. There is currently no separate statistics web route. See [sector summaries](../../src/daily_stock_report/sectors.py) and [routes](../../src/daily_stock_report/webapp/urls.py).
- Current sector selection filters a shared list and shares the selected stock, search, preset, and sort state across sectors; it does not retain a separate browsing position for each sector. The older chart page has stock/benchmark selectors, while the quick screener fixes the compared symbol to the bundle benchmark.
- Taxonomy and bundle membership are currently flat, without parent/child levels. The bundle's close is the market's dated daily close and has no per-stock live-quote timestamp. SMA visibility toggles do not filter stocks. New independent price/MA flags must be computed before display rounding, using a consistent price basis; the existing four-decimal bundle values are not sufficient to guarantee exact boundary comparisons.

Existing behavior is evidence of what can be reused; it does not confirm that this behavior satisfies the new request.

The daily runner already writes a SQLite website bundle before optional Gmail delivery, including when sending is disabled. It currently reads dated local source caches; the documented incremental daily acquisition step is unfinished. Generating a bundle therefore does not prove fresh daily website service. Notion/LINE delivery is not performed by this runner. The result ID currently depends on the TW/US market dates, so same-date corrections need stronger version identification. See [runner](../../src/daily_stock_report/verification_runner.py), [daily launcher](../../scripts/run_daily_verification.sh), and [automation boundary](../integrations/daily-automation-mac.md).

### Recommendation data readiness checked on 2026-11-15

Read-only checks of `data/local/outputs/20261114/daily-summary.json` and `daily-web-bundle.sqlite3` agree on TW data through 2026-11-13 and US data through 2026-11-12. Both markets have `blocked_incomplete` formal ranking status, zero formal PR rows, and partial sector coverage. Available sample PR covers 1,580 of 1,986 TW candidates and 4,715 of 5,672 US candidates. Each stored sector summary contains five ranked groups with at least five PR-eligible members.

These outputs support dated recommendations within the covered sample. They do not establish a current complete-market ranking or prove that the latest completed session is covered. The output directory date and export cutoff must not replace each market's actual data date. No individual holdings, recipients, credentials, or raw prices were read for this check.

## Observed issues to carry into design

- The label suggesting a three-month RS high actually represents a new 252-session RS-ratio high occurring within the last 63 sessions. Preserve the confirmed formula and explain it accurately. See [verification rule](../../src/daily_stock_report/verification.py).
- Unknown RS status becomes false in the bundle and can therefore appear as a failed condition. Unknown data and a known failure need distinct treatment.
- An empty filter result or failed chart request can leave the preceding stock chart visible. The displayed chart and selected stock must remain consistent.
- Sector composite scores and the displayed strong-stock count use different rules. Labels need to explain which measure is being shown.
- The bundle resolver can select a child directory by name rather than actual market data date. The source, cutoff date, and coverage need to be reviewable.

These are source-level findings, not fixes completed in this phase. They must not silently change screening formulas or expand the accepted scope.

## Working assumptions, awaiting confirmation

- Extend the existing application and daily-list pipeline rather than duplicate them.
- Treat the current daily list as the starting browsing universe; confirm whether the user instead means a specific delivered report, selected results, or a personal list.
- Build major/middle/small classification paths using source-backed mappings, preserving multi-membership and avoiding duplicate stock counts within parent groups. The current flat taxonomy is a starting point, not proof of a completed hierarchy. Whether the user also needs editable personal lists is unconfirmed.
- Base the statistics-page proposal on the existing per-market sector strength definition: equal weighting of average PR and strong-stock share times 100, where strong means PR > 80 and close > SMA50 > SMA150 > SMA200. Start with the top five groups having at least five eligible members, matching earlier confirmed report rules. Applying this presentation to the website is a design proposal; the new request does not change the formula.
- Each recommended group should explain its rank, show the underlying average PR and strong-stock share, display the market data date and coverage, and provide access to that group's list. Use the latest completed daily snapshot as the proposed basis. Partial or sample rankings must remain distinguishable from complete-market rankings; stale or insufficient data must not be presented as a current full-market recommendation.
- Keep chart browsing choices separate from saved daily screening rules unless the user explicitly wants them linked.
- In two-pane mode, selection from a list should update a clearly selected pane. Which pane receives list navigation, and how the second selection is retained in one-pane mode, are design choices still to specify.
- Keep unknown or missing values visible and avoid treating them as numeric zero or a known failed condition.

## Open clarification sequence

1. Confirmed: daily closing prices, all catalog filters, hierarchical lists, strong-sector statistics, independent one/two-pane charts, responsive mobile/desktop UI, and daily website/notification updates.
2. The user's explicit direction to complete implementation supersedes the previous chat confirmation gates. Continue through implementation, behavior tests, visual review and independent review. Do not ask routine permission to proceed.
3. Use [implementation tracking](../../specs/026-daily-screener-website/tasks.md) and record concrete external setup gaps without presenting them as implemented.

Do not overwrite [the earlier whole-product concept brief](concepts_brief.md) or treat its historical review as a review of this increment.

## Phase verification and resources

This phase changes documentation only. Review content and run `git diff --check`; application tests are not part of this documentation check. The latest usage check reports ordinary usage allowed, with 9% of the short window and 35% of the weekly window used. The accepted scope has expanded to all filter families, additional market data, and hierarchical classification. This bounded unit records that scope, checks source constraints, verifies the documents, and commits the requirements; it does not attempt the entire implementation before clarification/review. This is a point-in-time reading, not an exact remaining token budget or a guarantee for a later phase. No reset or purchase was used.

Continue requirements discovery on `docs/project-discovery`. Once details and the EGM review are accepted, plan a bounded implementation increment with behavior checks, visual verification, and a focused Git commit.
