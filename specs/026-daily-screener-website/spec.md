# Responsive daily stock screener

Date: 2026-11-15. Status: implementation authorized; verification in progress.

## Confirmed behavior

- Desktop and mobile can browse TW/US stocks quickly through sector lists and previous/next actions.
- Major/middle/small classification paths support multiple memberships and deduplicated parent statistics.
- One or two synchronized daily charts support independent symbol selection and active-pane list navigation.
- All filters in [the catalog](../../docs/egm/screener-filter-catalog.md) are in scope. Current price means the completed session's close. Price above SMA50/150/200 are independent exact comparisons; unknown data remains unknown.
- A separate statistics page ranks strong sectors, explains metrics and coverage, and opens the corresponding list.
- Daily data acquisition and validation produces one identifiable result for website, Telegram, Gmail, LINE and Notion. Website publication and each delivery have independent states, retry/deduplication, and clear missing-configuration states. Any subset of notification channels (including choosing just one most convenient channel such as Telegram Bot or Gmail) suffices for daily completion when unused channels are unset (`not_configured`), while any explicitly configured missing/failing channel remains visible (`missing_credentials` / `delivery_unknown`).
- Daily incremental TW source refresh preserves `tib-list.json` alongside exchange company tables; `daily_schedule.py` supports generating both the scheduled daily-update `launchd` plist and an optional loopback web-server `launchd` plist.
- Preserve member authentication, private credentials, saved-strategy boundaries, and source/date/adjustment disclosure.
- Market universes include all active TW listings (listed, OTC, Innovation Board, full active Emerging Board via `tpex_esb_companies`, and TW ETFs; excluding benchmark `IX0001`) and all Yuanta Investor Mr. (`元大投資先生複委託`) tradeable US instruments on `XNAS`, `XNYS`, `XASE`, `ARCX`, `BATS` (`CS`, `ADRC`, `OS`, `ETF`, `ETV`, `ETS`, `ETN`, `FUND`, `SP`, `PFD`; excluding `WARRANT`, `UNIT`, `RIGHT`, US OTC, and `>2x` leveraged long or `>1x` inverse ETFs/ETNs via deterministic issuer/leverage rules plus configurable overrides).
- Primary PR (`pr` / `sample_pr` / `eff_pr`), `strong_match`, and sector strength rankings mix all included market assets into one shared market denominator; a secondary pure-equity reference PR (`純個股 PR`, common stock / ADR / REIT only) is computed and displayed side by side across website, `.xlsx`, and summaries.

## Acceptance

1. Selecting a new stock redraws the active pane; the other pane retains its selection. Single-pane mode is usable, and restoring dual mode retains comparison context.
2. Empty/error results clear obsolete charts. Late responses cannot overwrite a newer selection.
3. Each filter works independently and in conjunction with others; true/false/unknown are distinguishable, and ranking is not recomputed within a chosen sector.
4. Mobile layouts provide reachable list/filter/chart controls and touch targets without page overflow. Desktop layouts show list and charts together. Both chart modes work on both layouts.
5. All hierarchy levels are browsable. Shared child memberships do not double-count a stock within a parent. Unknown taxonomy remains explicitly labelled.
6. New dates and same-date corrections are distinguishable, served site data agrees with result identity, and failed/incomplete updates cannot masquerade as newer complete results.
7. Notification retries do not blindly duplicate an ambiguous send; one failed/missing channel does not prevent another ready channel or the website.
8. Actual external delivery, scheduling and remote availability are reported only after their respective verification. Credential/destination/provider gaps remain explicit.
9. Screener, sector statistics, `.xlsx`, and daily summary use identical mixed-denominator primary PR and pure-equity reference PR values, filter/display `kind` (`common_stock`/`adr`/`reit`/`emerging`/`etf`/`etv`/`ets`/`etn`/`fund`/`sp`/`pfd`), enforce the `>2x` long / `>1x` inverse exclusion without false-blocking ultrashort bond ETFs, and preserve missing/unknown values for zero-trade sessions without forward-filling.
10. Minimal daily MVP loop (`daily_update`): configuring a single convenient channel (e.g. `telegram_credentials` for Telegram Bot `sendMessage` + `.xlsx` `sendDocument`, or `gmail_credentials`, or `line_credentials`) publishes the SQLite web bundle and completes delivery (`complete` / preflight `ready`) without failing on unset unused channels; explicitly configured missing files, failed deliveries, or zero configured channels when sending still mark `attention_required`. Credentials/bot tokens never appear in status JSON, logs, or raised errors, and receipt deduplication prevents duplicate sends per snapshot/destination.

## Verification approach

Use BDD scenarios above and targeted automated tests. TDD applies to deterministic indicators, filters, publication and delivery state transitions. Visual layout changes use runtime browser inspection in addition to structural tests. Full Python/frontend/Django/migration/build checks are required before accepting the increment. Generated data, login credentials, tokens and receipts remain ignored local artifacts.
