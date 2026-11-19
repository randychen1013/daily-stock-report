# Responsive daily stock screener

Date: 2026-11-15. Status: active production baseline (`web_only` on Railway + local loopback).

## Confirmed behavior

- Desktop and mobile browse TW/US markets quickly through major/middle/small sector hierarchy lists (supporting multi-membership and deduplicated parent statistics) and prev/next navigation.
- Synchronized single- or dual-pane daily candlestick charts support independent symbol selection on both panes, volume + 20MA overlay/subpane, linear/logarithmic price scales, locked lower benchmark by default, compact narrow-viewport Y-axis, selectable tag density, and mobile touch/dock ergonomics.
- Saved filter conditions support two layers with cross-market (`ALL` / `TW` / `US`) sharing: browser draft persistence and owner-private Django `ScreenerPreset` records over authenticated, CSRF-protected JSON APIs (`api/v1/screener/presets/`).
- Owner-private personal Watchlists (`Watchlist` + `WatchlistItem` scoped by `(owner, market)`) support one-tap starring/unstarring, watchlist filtering, and full CRUD/note maintenance in `/screener/` and `/watchlists/` (`api/v1/watchlists/`).
- All filters in [screener-filter-catalog.md](../../docs/egm/screener-filter-catalog.md) are in scope, including Trend Template conditions (`SMA200` strictly rising 1 month, ≥25% above 52-week low, within 25% of 52-week high), two-date relative strength comparison (`/screener/rs-compare/`), and legacy low comparison (`/screener/lows/`). Current price means completed session close; independent MA comparisons preserve unknown data without forward-filling.
- Dedicated `/sectors/` page ranks strong sectors (`active_count >= 5`) at major/middle/small levels and jumps directly to filtered lists.
- Market universes include all active TW listings (listed, OTC, Innovation Board, Emerging Board, and TW ETFs; excluding index benchmark `IX0001`) and Yuanta sub-brokerage tradeable US instruments on `XNAS`, `XNYS`, `XASE`, `ARCX`, `BATS` (`CS`, `ADRC`, `OS`, `ETF`, `ETV`, `ETS`, `ETN`, `FUND`, `SP`, `PFD`; excluding `WARRANT`, `UNIT`, `RIGHT`, US OTC, and `>2x` leveraged long / `>1x` inverse ETPs).
- Primary PR (`pr` / `sample_pr` / `eff_pr`), strong matches, and sector rankings mix all included market assets into one shared denominator; pure-equity reference PR (common stock / ADR / REIT only) is displayed side by side across website, `.xlsx`, and summaries.
- Daily acquisition and validation produces one identifiable snapshot for website publication (default `"delivery_mode": "web_only"`) and optional independent channels (Telegram, Gmail, LINE, Notion). Failed/incomplete runs or observed-history regressions (`held_history_regression`) retain the previous published bundle.
- Private cloud self-hosting (`settings.private_cloud` + `Dockerfile` + `Caddy`) requires explicit `STOCK_REPORT_PRIVATE_OWNER_USE=1` before serving daily bundles, while `settings.production` stays fail-closed on `"demo"`. Unauthenticated `/healthz/` returns status only (`{"status": "ok"}`).
- Daily updates enforce US EOD release gating (`20:15 America/New_York`) with non-blocking US deferral on provider rejection/unavailability, read-only input preflight + caller-locked cloud ownership/permission preparation, target-universe TW extras completeness validation, unknown listing-date preservation (never inferring `listed_on` from `first_bar`), and bounded safe failure/scheduler logs.

## Acceptance

1. Selecting a stock redraws the active pane while retaining the other pane; single-pane mode and restoring dual-pane preserve comparison context; late responses cannot overwrite newer selections.
2. Each filter works independently and in conjunction with others; true/false/unknown stay distinct without recomputing PR within a filtered sector.
3. Mobile and desktop layouts operate without horizontal overflow; hierarchy counts deduplicate multi-label stocks within parents.
4. Screener, sector statistics, `.xlsx`, and summaries use identical mixed-denominator primary PR and pure-equity reference PR values, preserving `None` on missing/zero-trade bars.
5. `ScreenerPreset` and `Watchlist` endpoints enforce login (`401`/`302`), strict CSRF (`403`), owner isolation (`403`), and input/count bounds.
6. `daily_update` publishes atomically in `web_only` mode without notification credentials, isolates channel failures when notifications are enabled, blocks unsafe/missing inputs before network fetches, survives isolated scheduler cycle errors, and never leaks secrets or host paths in status JSON or logs.
7. Observed-history publication guard prevents silent history disappearance across updates while permitting verified normal listings/no-trades/adjustments.
