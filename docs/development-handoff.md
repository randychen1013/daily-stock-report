# Latest Relay Handoff（所有 Agent 開工必讀此置頂區）

- **Updated at**: `2026-11-19T23:28+08:00`
- **Last Agent**: `Antigravity`（推送瘦身＋遷移 `0008`、完成 T016–T018 美股按需明細刷新／OpenFIGI 雙 CIK／回退診斷與 Railway→Mac 每日同步排程並實盤驗收）
- **Branch / Latest Commit**: `main`；Railway 正式站已部署 **`70cc33b`**（部署 **`df4c29f3-23e1-4611-992e-a39cadbce667` `[SUCCESS]`**，含瘦身 `d857035`＋遷移 `0008`＋T016–T018 `a266d63`＋OpenFIGI 雙 CIK／GraphQL SSH 修正 `70cc33b`）。本輪補入 Mac `railway_sync` 冪等短路修正與接力文件提交於本機 `main`（見 `git log -1`，僅影響本機同步，未另推以免無謂重啟容器）。待審重構 `chore/maintainability-refactor`（`48ac4ec`）完全未動。
- **Completed Scope (`a266d63`, `70cc33b` + Mac sync idempotency)**:
  - **T016 美股按需個股明細刷新（`metadata-overrides.json`）與 OpenFIGI 雙 CIK**：`daily_sync.py`、`us_verification_snapshot.py`、`sector_taxonomy.py`、`verification_runner.py`、`daily_inputs.py` 支援逐檔 `metadata-overrides.json`，自動為跨日衝突與有界新上市美股（`MAX_NEW_MISSING_METADATA=20`）刷新 `/v3/reference/tickers/{sym}?date={as_of}`，並對 OpenFIGI（`composite_figi`/`share_class_figi`）雙邊吻合且無衝突之控股／公用事業雙 CIK（`EP`、`CMS`、`PCG`）放行；同日衝突與 FIGI 衝突仍嚴格歸零。
  - **T017 歷史回退防線升級與安全診斷**：`daily_update.py` `_history_regression_report` 維持現役股缺 K／基準消失／台股掉股零容忍，區分有界美股正常下市（同時退出 `stocks`/`candles` 且受總數與資產類別上限約束），於 `daily-update-status.json` 與 `cloud_entrypoint.py` `@schema:cloud-scheduler-v1` 投影安全 `regression_summary`。
  - **T018 Railway→Mac 每日自動同步架構**：新增 `railway_sync.py` 與 `daily_schedule.py --kind sync`，以 Railway 作為唯一外部 API 抓價源（`08:30`/`15:30`/`17:30` 台北時間，避免免費金鑰併發撞速），Mac 端載入 `~/Library/LaunchAgents/local.daily-stock-report.sync.plist`（`09:00`/`16:00`/`18:00`/`20:30` 台北時間）透過 Railway GraphQL 短效 Ed25519 SSH 金鑰（`finally` 必撤銷）增量拉取 `daily-sources/` 並離線重建，絕不觸動會員 DB 與憑證。
- **Live Cloud & Local Data State（雙邊已實盤更新並完全一致）**:
  - **Railway（`/data/local/`）**：`status=complete / website=published_local`，`snapshot_id=daily-tw-2026-11-19-us-2026-11-18-641bc5aede6b9af57535`；`US-2026-11-18/metadata-overrides.json` 含 15 檔（`GM`、`EP`、`ITGR`、`CMS`、`PCG` ＋ 10 檔新股）；TW `2026-11-19`（2,724 檔、364 ETF、`0050` 339 根）、US `2026-11-18`（12,213 檔；`GM` 314、`EP` 314、`ITGR` 312、`CMS` 314、`PCG` 314 根全數恢復）。
  - **本機 Mac（`data/local/`）**：已啟用 `prune_old_run_bundles: true` 並跑完 `railway_sync`（下載 367 檔、本機複用 10 檔、離線重建發布）；**逐表 SHA-256 比對 Railway 與 Mac**：`stocks`（14,937 筆、`d4c05cc1a3a8dbf8`）、`candles`（14,937 筆、`c9e498c27accd8b1`）、`stock_details`（14,936 筆、`bca9367fe55088fd`）**三表 100% 位元組完全一致**（僅 `meta.cutoff` 建置時間不同）；二次執行實測 `status=already_synced` 零下載跳過。**切勿刪除本機或雲端快取**。
- **Security & Verification (After Last Edit)**:
  - `sh scripts/check.sh`：**1,107 Python tests passed in 7.97s**＋Django `check`（0 issues）＋`makemigrations --check --dry-run`（`No changes detected`）＋`check_frontend.sh`（**23 JS tests passed**）＋`uv build`，exit 0；`scripts/check_web_http.sh` 11 項冒煙全過（於 `a266d63` 驗過，後續僅改非 Web 同步與快照規則）。
  - Railway `/healthz/` `200 {"status": "ok"}`、`/login/` `200` 含 `70cc33b`、遷移 `0008` 套用 OK；`railway ssh keys list` 確認 **0 把殘留 SSH 金鑰**；`launchctl print gui/501/local.daily-stock-report.sync` 已載入啟用；`git diff --check` 0 錯誤。
  - **未驗證**：次日 `08:30`/`09:00` 跨日自動排程接力與會員登入瀏覽器畫面。
- **Next / Constraints**:
  1. 觀察明日 `08:30`（Railway）→ `09:00`（Mac `launchd` `sync.out.log`）自動排程接力結果。
  2. 嚴守不可同時在 Mac 與 Railway 併發跑外部行情 API 抓取；待審重構 `chore/maintainability-refactor`（`48ac4ec`）未獲批准前不可動。
