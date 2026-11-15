# 026 Daily Screener Website Validation Record

Date: 2026-11-15. Branch: `feat/daily-screener-website` (to fast-forward merge to `main` after final checks).

## 1. Implemented Scope Verified

- **Indicators, PR isolation & hierarchical sectors (`T002`)**:
  - `sector_hierarchy.py`: 3-level hierarchical taxonomy (`major_sector`, `sub_sector`, `fine_sector`), explicit `unclassified` non-ranking behavior, and ETF navigation buckets (`tw_etf_listed`, `tw_etf_otc`, `us_etf_arca`, `us_etf_bats`, `us_etf_nasdaq`, `us_etf_nyse`, `us_etf_other`) evaluated before equity industry rules so ETFs never dilute equity industry groups.
  - `technical_indicators.py` & `web_bundle.py`: exact closing-price/MA/RS/RSI/MACD/ATR/turnover computations preserving unknown/missing days (`missing_or_insufficient_history`, never synthesized), `ExtraInstrument` support for TW/US ETFs and TW Emerging (`kind="emerging"`, e.g. `7924` `TLC-KY`), full OHLCV+volume parsing for `IX0001` (`taiex-*.json`), `web-bundle-v2` schema with `kind` column & compact OHLCV+volume series, and independent per-stock swing evaluations in `load_bundle_swing_comparison`.
- **Responsive screener UI, volume/20MA, log scale & statistics (`T003`)**:
  - `screener.html`, `screener.mjs`, `chart-model.mjs`, `chart-renderer.mjs`, `app.css`: bottom volume histogram + 20-day volume MA overlay (`#toggle-volume`), standalone lower-pane volume mode (`#subpane-mode` `value="volume"`), linear/logarithmic price scale switch (`#scale-linear` / `#scale-log`), instrument kind filters (`#kind-filters`: `全部類型 / 個股 / ETF / 興櫃`), `ETF`/`興櫃` list badges, and TradingView `ARCX` (`AMEX:`), `BATS` (`CBOE:`), and TW emerging symbol links.
  - `/sectors/` (`views.py`, `sectors.py`): equity sector leader ranking (`active_count >= 5`) excludes ETFs and emerging shares (`rank=9999, active_count=0`).
- **Incremental daily sync & extras (`T004`)**:
  - `market_data/extras.py`: private `0700`/`0600` collectors for Massive US ETF reference pagination (`fetch_us_etf_metadata`) and resumable Fugle TW ETF / ESB emerging / `IX0001` OHLCV (`fetch_tw_extras`, `copy_matching_tw_extras`, `.absence.json` on `404`).
  - `market_data/daily_sync.py`, `verification_runner.py`, `daily_update.py`: `--no-refresh` reads `state/current-sources.json`; `refresh_daily_sources` syncs `us_etf_dir` & `tw_extras_dir` when present; atomic `os.replace` publication of `data/local/outputs/daily-web-bundle.sqlite3` with date/completeness guardrails.

## 2. Real Data Acquisition & Rebuilt Bundle (`T005`)

- **US ETF metadata (`data/local/us-etf-metadata`)**: 6 active pages (`etf-manifest.json`, `as_of: 2026-11-13`, `completed: true`) matched **5,564 active US ETFs** against `US-2026-11-13/day-*.json` (`QQQ`, `SPY`, `IVV`, `VOO`, `IWM`, `SOXX`, `SMH`, `TLT`, `XLK`, `ARKK`, 314 bars each). Commodity grantor trusts categorized as `ETV` rather than `type=ETF` (such as `GLD`) are outside `type=ETF`.
- **TW extras (`data/local/tw-extras-20261113-v1`)**: `extras-manifest.json` (`status: complete`, `732/732` requests, `absent_requests: 20`, `target_symbols: 365`) fetched **364 active TW ETFs**, **`7924` (`TLC-KY`)**, and **`IX0001` OHLCV+volume** (`2026-11-13` volume `12,361,786,586`).
- **Why `7924` was previously absent**: former OTC `4152` 台微體 delisted on `2021-10-08` (FinMind `stock-info.json` last date `2021-10-02`); restructured `TLC-KY (7924)` listed on **興櫃 (`emerging`)** on `2026-06-26` (`tpex_esb_companies.json` `DateOfListing: 20260626`), outside formal TWSE/TPEx/TIB PR ranking (`1,986` stocks). With extras enabled, `7924` renders `94` trading bars (`2026-06-26`–`2026-11-13`, `2026-11-13` close `387.5`, volume `128,742`). Its `2026-10-19` session has no Fugle bar, so `技術指標` strictly preserves missing-history unknowns (`sma50=None`, `return_5=-0.128866%`, `rsi14=45.42`, `atr14=36.07`) rather than synthesizing gaps.
- **Rebuilt bundle (`sh scripts/run_daily_verification.sh --no-refresh --no-send`)**:
  - `snapshot_id`: `daily-tw-2026-11-13-us-2026-11-13-93d75eb273db86c0b8f1`, `website.status`: `published_local` (`TW` `2026-11-13`, `US` `2026-11-13`).
  - Bundle contents verified in SQLite:
    - `TW`: `1,986` `common_stock`, `364` `etf`, `1` `emerging` (`7924`), `1` `index` (`IX0001`) -> `2,351` browsable screener entries; formal `sample_pr_count=1580`, `strong_screened_matches=36` unchanged.
    - `US`: `5,296` `common_stock`, `379` `adr`, `5,564` `etf` -> `11,239` browsable screener entries; formal `sample_pr_count=4710`, `strong_screened_matches=391` unchanged.

## 3. Automated Regression, Independent Review & Live Browser QA (`T005`, `T006`)

- **Full test & package verification (`sh scripts/check.sh`)**:
  - `uv run pytest`: **`2347 passed in 14.79s`** (`0 failed`, `0 skipped`).
  - Django checks: `System check identified no issues (0 silenced)` and `No changes detected`.
  - Frontend Node tests (`sh scripts/check_frontend.sh`): **`32 passed, 0 failed`**.
  - Packaging: `dist/daily_stock_report-0.1.0.dev0.tar.gz` & `.whl` built successfully.
- **HTTP smoke suite (`STOCK_REPORT_STATE_DIR=$(mktemp -d) sh scripts/check_web_http.sh`)**:
  - `status: "passed"` covering **41** checks including `screener_and_sectors_pages`.
- **Independent review fixes resolved**:
  - Added direct fine-sector tests (`sector_hierarchy.py`), fixed `extract_tw_raw_ohlcv` index OHLCV fallback, aligned `load_bundle_swing_comparison` with `swings.py`, fixed `daily_update --no-refresh` pointer loading, and extended `smoke_web.py` for `/screener/` + `/sectors/`.
- **Authenticated browser QA (`http://127.0.0.1:8769/`)**:
  - Zero console errors and zero HTTP 4xx/5xx responses observed.
  - Verified desktop (`1280x800`) TW (`2330` & `IX0001` volume + 20MA readouts, `#toggle-volume`, `#subpane-mode` `volume` subpane in `step_77`, `#scale-log` geometric Y ticks in `step_84` & `step_90`), TW ETF (`364` items) & Emerging (`1` item `7924`, `step_90`), `/sectors/?market=TW` (63 groups, equity leaders pure, `上櫃 ETF` unranked `0 / 118`), and US ETF (`5,564` items, `QQQ` log scale & volume in `step_96`).
  - Verified mobile (`390x844` in `step_98`): responsive 3-tab mobile navigation, 2x2+1 summary grid, wrapping scale/range/volume controls, `body` width `375px <= 390px` (zero horizontal overflow). Temporary QA server and scratch state removed cleanly afterwards.

## 4. External Setup Still Required (`T007`, `T008`)

- **Unconfigured notification credentials**: `sh scripts/run_daily_verification.sh --preflight` reports `"gmail": false`, `"line": false`, `"notion": false` because private credential files (`data/local/gmail-credentials.json`, `data/local/line-delivery-credentials.json`, `data/local/notion-delivery-credentials.json`) do not exist yet. No external messages were sent.
- **macOS `launchd` schedule**: private template written with `daily_schedule.py` to `data/local/daily-update-state/local.daily-stock-report.plist` (`installed: false`, NOT bootstrapped via `launchctl` because Gmail credentials are not configured).
- **Remote mobile access**: verified over loopback `127.0.0.1` only; external LAN/Tailscale Serve mobile access awaits user enabling on Mac.

## 5. Runnable Commands (`T009`)

- Start local screener web app: `sh scripts/run_screener_web.sh` (visit `http://127.0.0.1:8000/screener/`, credentials written on first run to `data/local/web-development/local-login.txt`).
- Offline bundle rebuild without network/send: `sh scripts/run_daily_verification.sh --no-refresh --no-send`.
- Daily incremental update (once notification credentials are added, or add `--no-send`): `sh scripts/run_daily_verification.sh`.
- Full check suite: `sh scripts/check.sh && STOCK_REPORT_STATE_DIR=$(mktemp -d) sh scripts/check_web_http.sh`.