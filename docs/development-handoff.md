# Latest Relay Handoff（所有 Agent 開工必讀此置頂區）

- **Updated at**: `2026-11-20T22:26+08:00`
- **Last Agent**: `Antigravity`（依使用者拍板執行路線 B 細粒度族群／ETF 重拆、路線 A 看盤 UI/UX 翻新與篩選排序補強、`return_1`/`atr14_pct`＋每日滾動市值＋台股免費股本表每日更新，重載 Mac 排程並推送上線）
- **Branch / Latest Commit**: `main`（本機驗證完畢並推送 `origin/main` 觸發 Railway Wait-for-CI 部署；含 `c1c5a9f`、`0f36530`、`2a4afe8` 及文件提交）。待審重構 `chore/maintainability-refactor`（`48ac4ec`）完全未動。
- **Completed Scope**:
  - **Phase 1 細粒度族群與主題式 ETF 重拆（`c1c5a9f`：`sector_taxonomy.py`, `extras.py`, `sector_hierarchy.py`, `daily_update.py`）**：版本升至 `tw-ic-tpex-fine-v3`／`us-sic-desc-fine-v4`／`sector-navigation-v2`（並納入 `_sources_fingerprint` 自動觸發重建）。美股拆分生技 8 子域（`us_bio_oncology`／`immunology`／`gene_rna`／`metabolic`／`neurology`／`infectious`／`cdmo_diag`／`cannabis`）、銀行／券商投行／FinTech、SaaS／AI／雲端開發維運、貴金屬／關鍵礦產、手術醫材／體外生命科學儀器、油氣上游／中游煉油與零售媒體子類；台股拆分電腦系統／連接器／安防／週邊、保健食品／餐飲觀光／零售／食品、LED／光學／面板、再生醫療／原料藥／新藥、生物檢測／隱形眼鏡、系統整合；美台 ETF 改依槓桿反向／債券／高股息收益／商品加密／科技產業主題／國際新興／大盤因子分類。
  - **Phase 2 指標＋滾動每日市值＋台股股本表每日更新＋策略綱要（`0f36530`：`technical_indicators.py`, `market_cap.py`, `us_verification_snapshot.py`, `web_bundle.py`, `tw_daily_batch.py`, `daily_sync.py`, `screener_presets.py`）**：`INDICATOR_VERSION = "daily-technical-v3"` 新增 `return_1`（當日漲跌幅）與 `atr14_pct`（ATR14 占收盤價百分比）；台股 `daily_sync` 每日 best-effort 抓取免費 `t187ap03_L`／`mopsfin_t187ap03_O` 股本表（失敗自動保留舊檔不擋行情）；台美市值採最新已知股本／還原價比例 × `as_of` 收盤價滾動更新並保留 `market_cap_shares_as_of`；`screener_presets.py` 支援 `minervini` 模式與 12 種排序。
  - **Phase 3 看盤 UI/UX 翻新與篩選升級（`2a4afe8`：`chart-model.mjs`, `screener.html`, `screener.mjs`, `app.css`）**：深色系統一頂欄與環境條（消除白綠頂欄割裂感）、精簡單列 `.workspace-topbar`（釋放垂直空間給 K 線與清單）、左側新增 `#sector-search` 快搜、5 組折疊式 `<details class="filter-group">` 篩選器含啟用數徽章、市值／成交金額「億／千萬／百萬」快捷按鈕、一鍵 `Minervini` 模式、12 種排序、清單與標題列顯示紅漲綠跌 `return_1` 與爆量標記、`atr14_pct` 標籤。
  - **Phase 4 文件對齊與 Mac 排程重載**：更新 `screener-filter-catalog.md`、`specs/026`、`requirements-summary.md`；已透過 `daily_schedule --kind sync` 重建並以 `launchctl` 重載 `~/Library/LaunchAgents/local.daily-stock-report.sync.plist`（晨間同步移至 `10:00`）。
- **Live Cloud & Local Data State（本輪零觸碰實盤資料，無外部請求）**:
  - 本地 `data/local/` 維持既有實盤快取（未刪未重抓）；推送 `origin/main` 後由 Railway Wait-for-CI 部署並於下次排程（或手動觸發）依新版指紋自動重編新版細分族群／`return_1`／`atr14_pct`／每日市值 SQLite bundle，Mac 下次 `railway_sync` 將自動對齊同步。
- **Verification (After Last Code Edit)**:
  - `sh scripts/check.sh`：**1,128 Python tests passed in 9.90s**＋Django `check`（0 issues）＋`makemigrations --check --dry-run`（`No changes detected`）＋`check_frontend.sh`（**28 JS tests passed in 197.3ms**）＋`uv build`，exit 0。
  - 隔離真實 HTTP 冒煙雙模式全過：`scripts/check_web_http.sh`（`synthetic_demo` on `127.0.0.1:8767`）與 `prepare_web_smoke.py --synthetic-bundle` + `smoke_web.py --mode bundle`（`synthetic_bundle` on `127.0.0.1:8768`）均 `"status": "passed"`。
  - `git diff --check`：0 錯誤；Mac `launchctl print` 確認 `local.daily-stock-report.sync` 已載入（`10:00`/`16:00`/`18:00`/`20:30`）。
- **Next / Constraints**:
  1. 後續中長期可另安排自動化同步台股 `tw-official-events`（除權息／減資／面額變更）、`stock-info.json` 與 `ic_pages` 週更／月更，達成全年無人值守零老化。
  2. 嚴守不可併發 Fugle/Massive 抓價 worker；待審重構 `chore/maintainability-refactor`（`48ac4ec`）未獲明確批准前不可動。

---

### Previous Snapshot (2026-11-20T21:30+08:00｜Antigravity)
- Completed all P0/P1/P2 senior audit fixes (`7422fcd`, `a6d5b58`, `3d10e93`): daily-sources/runs pruning, `/screener/version/` polling & overview cache + Caddy zstd/gzip + `/static/*` no-cache, `09:30+08` winter schedule, 3 frontend bugfixes, TAIEX `retrieved_at` manifest + safe `railway_sync`, delisted `fugle_404` skipping, container `SIGTERM` + `uv.lock` Dockerfile, and 1,123 Python + 26 JS tests + dual HTTP smoke passing.

### Older Snapshot (2026-11-19T23:37+08:00｜Antigravity)
- Committed `7c36c28` on `main` (pushed to `origin/main`): full-width dark workspace (`app.css`) and sector deep-link loading hang fix (`screener.mjs`, `resolveScreenerHydrationPlan` / `hydrateInitialScreenerView`); 1,107 Python tests + 24 JS tests + HTTP demo smoke passed.
