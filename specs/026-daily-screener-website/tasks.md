# Implementation and verification tracking

- [x] T001 Confirm daily-close timing, all filters and responsive mobile/desktop scope.
- [x] T002 Implement and test indicators, exact flags, hierarchical sectors and versioned bundle.
- [x] T003 Implement and test responsive screener, independent panes, all filter controls and statistics page.
- [x] T004 Implement and test incremental daily acquisition, current website publication and delivery state transitions.
- [x] T005 Regenerate real data bundle and verify authenticated desktop/mobile website behavior.
- [x] T006 Run full regression, package checks and independent implementation review; resolve material findings.
- [x] T009 Commit verified increments, merge accepted work to main, and record runnable commands.
- [x] T010 Implement cloud-only scoped import preparation and read-only input inspection before downloads.
- [x] T011 Verify ownership/mode repair, missing/invalid input isolation, filesystem/privacy boundaries, busy skip and scheduler recovery.
- [x] T012 Deploy verified prevention revision and confirm startup readiness/schedule logs without market downloads.
- [x] T013 Audit local/cloud market-data symbols, provenance and active-source selection.
- [x] T014 Deploy Option A / history-guard revision and restore validated TW ETF history on Railway offline under `.daily.lock`.
- [x] T015 Add target/history-evidence seed/preflight validation, cloud config healing, US EOD release window (`20:15 America/New_York`) & non-blocking deferral, safe failure codes, and publication history-regression guard.
- [x] T016 Add on-demand per-symbol US metadata override refresh (`metadata-overrides.json`) across `daily_sync`, `us_verification_snapshot`, `sector_taxonomy`, `verification_runner`, and `daily_inputs`, resolving cross-day exchange/CIK/FIGI conflicts and bounded newly listed US stocks while keeping same-day conflict detection strict.
- [x] T017 Upgrade `_history_regressed` to distinguish active-stock bar truncation/benchmark loss/TW drops (zero tolerance) from bounded clean US delistings, and expose safe `regression_summary` in `daily-update-status.json` and `cloud-scheduler-v1` logs.
- [x] T018 Implement and schedule Railway→Mac synchronized daily data replication (`railway_sync` + `daily_schedule --kind sync` + Mac `launchd`), deploy to Railway, execute live Railway daily update, and verify identical Mac/Railway `snapshot_id`.

> Note: Legacy T007/T008 mandatory Gmail/LINE/Notion external verification tasks were superseded by `delivery_mode: "web_only"` (optional notification channels).

- [x] T019 Cover and implement custom close highs and non-overlapping volatility comparisons with versioned daily inputs (acceptance 9–11).
- [x] T020 Integrate both filters with desktop/mobile, authenticated queries, private presets and draft/reset/refresh behavior, verify failures and regressions (acceptance 12–14).
- [x] T021 Review momentum workflow and data quality, record prioritized findings and distinguish proposals from implemented behavior.

- [x] T022 Fix history, notification, source display and zero-volume handling.
- [x] T023 Fix account drafts, watchlist updates, chart provenance and external comparison state.
- [x] T024 Add editable setup and breakout profiles, breadth and prospective signals.
- [x] T025a Compare dated TWSE/TPEx issuer tables and quarantine price signals around confirmed outstanding capital events. Surface incomplete scope and dated market notes.
- [ ] T025b Reconcile issuer changes and adjustment factors across boards and instrument types. Apply validated corrections, preserve prior history, and verify stale-feed recovery.
- [x] T026 Verify staging/production CI, sufficient Railway volume and the published bundle.
- [x] T027 Exclude late or unverified next-close entries, retain the observed lists and test cross-day profile changes, pause/resume and persisted horizons.
- [x] T028 Verify the twenty in-scope Taiwan events, apply confirmed capital-only factors and automate daily report reconciliation, retries and per-event holds. Keep the broader issuer review in T025b separate.

- [x] T029 Verify and implement option C (acceptance 15–17), including independent range limits, gap-aware contraction and compatibility.
- [x] T030 Preserve verified positive fractional volumes (`0 < volume < 1`) in serialized candles (`web-bundle-v5`), clear `source_volume` when raw close is unused, add TDD regression tests (including `RUBI` reverse-split transition, `0.5` rounding boundary, genuine zeroing, dropped fractional bar, and stale held-fingerprint invalidation), and verify via isolated real-data offline replay.
