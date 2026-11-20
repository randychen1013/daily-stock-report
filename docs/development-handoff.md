# Latest Relay Handoff（所有 Agent 開工必讀此置頂區）

- **Updated at**: `2026-11-20T21:30+08:00`
- **Last Agent**: `Antigravity`（依全專案無提示健檢報告一次修完所有 P0／P1／P2 建議事項，並對齊規格、文件與前後端／HTTP 冒煙測試）
- **Branch / Latest Commit**: `main`（本機領先 `origin/main`，未推送；詳見 `git log -n 4 --oneline`）。待審重構 `chore/maintainability-refactor`（`48ac4ec`）完全未動。
- **Completed Scope (All P0 / P1 / P2 Audit Fixes)**:
  - **P0-1 磁碟成長止血（`daily_update.py`, `cloud_runtime.py`, `railway_sync.py`）**：成功 `published_local` 後自動執行 `prune_old_daily_sources`（依 `US-*`／`US-ETF-*`／`TW-*`／`TW-EXTRAS-*` 各留最新 2 份，保護現役指標、`metadata-source.json` 指向與非日期種子目錄）並清理超過 7 份之舊 `outputs/runs/*`；發布被擋或失敗時絕不刪除舊檔；Mac `railway_sync` 重建同步啟用相同清理。
  - **P0-2 消除每分鐘全市場重查與雙倍掃庫＋啟用壓縮（`web_bundle.py`, `chart_source.py`, `screener_views.py`, `urls.py`, `screener.html`, `screener.mjs`, `deploy/Caddyfile*`）**：新增登入保護輕量 `/screener/version/` 與 `load_screener_shell_summary`（HTML 首頁免掃 12k 檔）、`load_screener_overview` 加 `(path, dev, ino, mtime_ns, size, market)` 快取並移除重複 `sector_nodes`、`screener.mjs` 改為每 5 分鐘＋`visibilitychange` 查版本且僅在 `source_id` 變動時重拉 `/screener/data/`、`Caddyfile*` 加 `encode zstd gzip`。
  - **P0-3 冬令排程對齊（`cloud_runtime.py`, `daily_schedule.py`）**：Railway／每日上午排程自 `08:30` 改為全年通用 `09:30+08`（冬令美東 `20:15 EST = 09:15+08` 後 15 分鐘），Mac 同步 `SYNC_SCHEDULE_SLOTS` 改為 `10:00`/`16:00`/`18:00`/`20:30`（**提醒**：本機既有 `~/Library/LaunchAgents/local.daily-stock-report.sync.plist` 需重新產生並 `launchctl` 重載以套用 `10:00`）。
  - **P1 缺陷與容器／同步強化**：修妥前端 3 個 Bug（`screener.mjs` `#save-new-preset` 不再永久反灰、`app.css` `#lower-pane[hidden]{display:none}`、`watchlists.mjs` 非同步競態重繪與 `close: null` 防崩潰）；`tw_verification_snapshot.py`＋`daily_sync.py` 將 TAIEX `retrieved_at` 寫入 `manifest.json` 消除 `st_mtime` 跨機 `snapshot_id` 飄移；`railway_sync.py` 改於重建成功後才寫入 `synced_from_railway_snapshot_id`、攔截 `DailyUpdateAlreadyRunning` 並嚴格解析 GraphQL `sshPublicKeyDelete`；`daily_update.py` 放寬全市場台股有界自然下市容錯（小 fixture 與大跌仍擋）；`tw_daily_batch.py`＋`daily_sync.py` 跳過連 2 日 `fugle_404` 下市股並於品質報告標註落後天數；`cloud_runtime.py` 支援探索 `TW-YYYY-MM-DD`；`scripts/cloud_entrypoint.py` 補齊 PID 1 `SIGTERM`/`SIGINT` 優雅停機與 `DEFAULT_DAILY_UPDATE_TIMEOUT=10800`；`Dockerfile` 改以 `uv==0.13.7` ＋ `uv sync --frozen --no-dev` ＋ `gunicorn==23.0.0` 鎖定依賴；`Caddyfile*` 對 `/static/*` 設 `Cache-Control: no-cache`。
  - **P2 體驗／效能／不變量／測試／文件**：`api_common.py` `ServiceConflict` 回傳 `message`；`screener_views.py` 嚴格限制 `min_gain_pct` 長度與十進位範圍防 `Fraction` DoS；`screener.mjs` 切換空族群組合清空原 `sectorId`＋輸入 150ms debounce；`extras.py` 停止以 `first_bar` 推填美股 ETP `listed_on`；`models.py` `Market` 索引快取化（`O(1)` 且不影響 `asdict()`）；`daily_update.py` 來源未變跳過無謂重建（`unchanged_retained`＋`--force-rebuild`）；`daily_sync.py` 美股拆股過濾追蹤母體排除 OTC 雜訊；`tests/conftest.py` 預設阻斷非 loopback 外網 socket；`prepare_web_smoke.py`/`smoke_web.py` 支援 `--synthetic-bundle`/`--mode bundle`；同步更新 `docs/requirements-summary.md`、`specs/025`、`specs/026`、`docs/egm/screener-filter-catalog.md`、`docs/integrations/{cloud-deployment,daily-automation-mac}.md`。（保留 `daily_channels.py` 可選推播通道未刪，符合 `requirements-summary.md` 現行範圍。）
- **Live Cloud & Local Data State（本輪零觸碰實盤資料，無外部請求）**:
  - Railway `/data/local/` 與本機 Mac `data/local/` 維持先前 TW `2026-11-19`／US `2026-11-18` 實盤快取；**切勿刪除本機或雲端快取**。
- **Verification (After Last Edit)**:
  - `sh scripts/check.sh`：**1,123 Python tests passed in 8.32s**＋Django `check`（0 issues）＋`makemigrations --check --dry-run`（`No changes detected`）＋`check_frontend.sh`（**26 JS tests passed in 178ms**）＋`uv build`，exit 0。
  - 隔離真實 HTTP 冒煙雙模式全過：`scripts/check_web_http.sh`（`synthetic_demo` on `127.0.0.1:8767`）＋`prepare_web_smoke.py --synthetic-bundle` & `smoke_web.py --mode bundle`（`synthetic_bundle` on `127.0.0.1:8768`，實測 `/screener/version/`、`rs-compare 200`、`source_id 409`）。
  - `git diff --check`：0 錯誤。
  - **未驗證**：Docker 映像檔本機實建（本機未執行 `docker build`）、未推送 `origin/main` 至 CI/Railway，以及本機 Mac `launchd` `sync.plist` 尚未重載為 `10:00`。
- **Next / Constraints**:
  1. 若使用者確認上線，執行 `git push origin main` 觸發 GitHub Actions 與 Railway Wait-for-CI 自動部署（部署後新容器會自動套用 `09:30` 排程、Caddy 壓縮／`no-cache`、`daily-sources/` 清理與 `SIGTERM` 優雅停機）。
  2. 本機 Mac 建議以 `daily_schedule --kind sync` 重新產生 `~/Library/LaunchAgents/local.daily-stock-report.sync.plist` 並重載 `launchctl`，讓晨間同步從 `09:00` 移至 `10:00`。
  3. 嚴守不可併發 Fugle/Massive 抓價 worker；待審重構 `chore/maintainability-refactor`（`48ac4ec`）未獲明確批准前不可動。

---

### Previous Snapshot (2026-11-19T23:37+08:00｜Antigravity)
- Committed `7c36c28` on `main` (pushed to `origin/main`): full-width dark workspace (`app.css`) and sector deep-link loading hang fix (`screener.mjs`, `resolveScreenerHydrationPlan` / `hydrateInitialScreenerView`); 1,107 Python tests + 24 JS tests + HTTP demo smoke passed.
