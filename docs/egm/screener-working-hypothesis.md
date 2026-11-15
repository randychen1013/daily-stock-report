# Quick stock browsing website: working hypothesis

- **Author:** Codex (requirements editor)
- **Date:** 2026-11-15 (Asia/Taipei)
- **Status:** Open clarification. The user requested EGM detail confirmation before implementation. No new website implementation or Goldfish concept review has started for this request.

## Confirmed request

Build on the current stock list so the user can browse stocks quickly, compare each stock with the market in vertically stacked panes, browse by sector, and apply different filters including technical conditions. Use EGM to confirm the details before proceeding.

Earlier confirmed requirements remain in force: the stock chart is above the selected market chart, with synchronized dates and visible time ranges; TW and US are separate markets; fine sector classifications may overlap. The verification list uses TAIEX for TW and QQQ for US. The wider product also calls for a selectable chart benchmark; which choices belong in this increment remains to be clarified.

## Current code baseline

This is a source inventory against `main` at `64e7cff`, not a runtime or visual acceptance result. Private market data and credentials were not inspected.

- `/screener/` already provides market tabs, sector pills and a selector, a stock sidebar, search, sorting, previous/next controls, and keyboard navigation. See [template](../../src/daily_stock_report/webapp/templates/webapp/screener.html) and [controller](../../src/daily_stock_report/webapp/static/webapp/screener.mjs).
- The upper pane shows stock daily candles and optional SMA50/150/200 overlays. The synchronized lower pane can show benchmark candles, the RS ratio, or both. Its initial benchmark comes from the data bundle.
- Technical presets are mutually exclusive: strong, RS high, moving-average alignment, or all. Sector and search further narrow the selected preset. There are no independent technical-condition controls or editable PR thresholds. See [filter model](../../src/daily_stock_report/webapp/static/webapp/chart-model.mjs).
- The current source is a daily SQLite bundle or a configured fallback snapshot, rather than an explicitly chosen saved report or watchlist. See [source selection](../../src/daily_stock_report/webapp/chart_source.py) and [bundle](../../src/daily_stock_report/web_bundle.py).

Existing behavior is evidence of what can be reused; it does not confirm that this behavior satisfies the new request.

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
- Keep chart browsing choices separate from saved daily screening rules unless the user explicitly wants them linked.
- Keep unknown or missing values visible and avoid treating them as numeric zero or a known failed condition.

## Open clarification sequence

1. Ask the user to describe one actual browsing session, from opening the list through narrowing it and comparing stocks with the market. Use that scenario to identify the needed filters and interaction order.
2. Resolve remaining details about the list source, filter parameters and combinations, chart periods and benchmark choices, sector selection, device use, and any saved views. Reuse already confirmed answers instead of asking again.
3. Update this hypothesis and present a short, anchored summary for the user's explicit readiness confirmation.
4. After readiness confirmation, run fresh-context EGM Goldfish reviews, write a separate screener concept brief, and resolve material objections before implementation.

Do not overwrite [the earlier whole-product concept brief](concepts_brief.md) or treat its historical review as a review of this increment.

## Phase verification and resources

This phase changes documentation only. Review content and run `git diff --check`; application tests are not part of this documentation check. The current usage tool reports ordinary usage allowed, with 4% of the short window and 32% of the weekly window used at the check. This is a point-in-time reading, not an exact remaining token budget or a guarantee for a later phase. No reset or purchase was used.

Continue requirements discovery on `docs/project-discovery`. Once details and the EGM review are accepted, plan a bounded implementation increment with behavior checks, visual verification, and a focused Git commit.
