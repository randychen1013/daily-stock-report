# Latest Relay Handoff（所有 Agent 開工必讀此置頂區）

- **Updated at** `2026-11-20T23:00+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，開始時的 HEAD 是 `b9d103f`，本交接與對話紀錄另以文件提交。程式碼沿用 `91134e5` 的版本。
- **Completed scope** 依使用者要求匯出原始平面族群、證券與族群多對多關聯，以及實際使用的台美原始分類來源。一次性資料交付。未改產品規格與程式碼。
- **資料交付** `data/local/exports/outputs/raw-sectors-20261120/raw-sectors-TW-20261120-US-20261119.zip`。TW 2026-11-20 有 2,723 檔、81 族群、4,560 關聯。US 2026-11-19 有 12,228 檔、186 族群、12,485 關聯，保留 107 檔無族群的證券。另附 47 份台灣產業鏈 HTML、7,601 筆解析出的原始節點關聯、5,689 筆 Massive 詳情和 42 頁原始證券清單。
- **本機狀態** 由現有快取在 `/private/tmp/sector-export.kSFke1/verified` 離線生成新版快照 `daily-tw-2026-11-20-us-2026-11-19-f45688e7fef891716c07`。分類版本為 `tw-ic-tpex-fine-v3`、`us-sic-desc-fine-v4`。先試的排程 CLI 跑次在試算表階段中止，後改直接呼叫現有驗證建置器並略過該試算表階段。正式本機網站 bundle 仍為原版 356 MB、2026-11-20 18:20（台北）。來源快取未重抓或清除，未通知、未推送。匯出 ZIP 在 Git 忽略路徑下。
- **Verification** `.venv/bin/python /private/tmp/sector-export.kSFke1/export_raw.py` exit 0，逐檔核對原始族群對應、關聯唯一性、成分數、證券與指標串接、代碼前導零、來源回應雜湊及 ZIP 檢查。`unzip -tq data/local/exports/outputs/raw-sectors-20261120/raw-sectors-TW-20261120-US-20261119.zip` 與 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 通過。這次無程式改動，未執行應用程式測試、瀏覽器或線上部署驗證。
- **Next / Constraints** 兩市場 PR 狀態都是 `blocked_incomplete`，資料來源使用既有快取。若另有網站更新需求，先確認 Railway 新版啟動重編狀態。不可併發 Fugle/Massive 抓價 worker，待審重構分支維持原狀。

---

### Previous Snapshot (2026-11-20T22:39+08:00｜Antigravity)

- **Updated at**: `2026-11-20T22:39+08:00`
- **Last Agent**: `Antigravity`（緊急排查並修復網站部署後卡住與族群未更新之雙重根因）
- **Branch / Latest Commit**: `main` at `91134e5`（`fix: bust cached ES sub-modules and auto-rebuild stale cloud bundle on startup`）＋本文件提交，待推送 `origin/main` 觸發 Railway Wait-for-CI 部署與自動離線重編。待審重構 `chore/maintainability-refactor`（`48ac4ec`）完全未動。
- **Completed Scope (`91134e5`)**:
  - **ES Sub-module 快取破裂根治**（`screener.mjs`, `chart-renderer.mjs`, `chart.mjs`, `watchlists.mjs`, `deploy/Caddyfile`, `deploy/Caddyfile.vps`, `tests/chart_model.test.mjs`, `tests/test_cloud_deployment.py`）：`7dd7e63` 上線前瀏覽器對 `/static/webapp/chart-model.mjs` 有舊 heuristic cache，導致新版 `screener.mjs?v=<hash>` 靜態 `import { ..., filterSectorOptions, formatPctChange } from './chart-model.mjs'` 命中本機舊快取而拋出連結期 `SyntaxError`（頁面上停在「載入中／讀取中…」）。已將全部 `.mjs` 同層相對 `import` 加上明確 `?v=20261120` 破除舊快取（符合 `script-src 'self'` 嚴格 CSP，不用 inline `importmap`），同步把 Caddy `/static/*` 改為 `"no-cache, must-revalidate"`，並於 Node 測試強制檢查所有相對 `.mjs` 匯入皆須帶 `?v=`。
  - **雲端版更自動離線重編族群與指標**（`web_bundle.py`, `scripts/cloud_entrypoint.py`, `tests/test_web_bundle.py`, `tests/test_cloud_scheduler.py`）：`web_bundle.py` 新增寫入 `taxonomy_version_TW`／`taxonomy_version_US` 至 SQLite `meta`；`cloud_entrypoint.py` 新增 `_published_bundle_needs_rebuild` 檢查既有 `daily-web-bundle.sqlite3` 之 `bundle_version`、`indicator_version`、`hierarchy_version`、`taxonomy_version_TW/US`，部署版更落後時於背景執行緒自動觸發 `startup_rebuild`（全程 `--no-refresh --no-send`，零外部 API 呼叫、持 `.daily.lock` 原子替換）。
- **Live Cloud & Local Data State（零外部行情抓價，實盤快取完整保留）**:
  - 本機 `data/local/outputs/daily-web-bundle.sqlite3` 仍為 `2026-11-20T10:00Z` 產出之 `daily-technical-v2`／`sector-navigation-v1`（未刪未重抓）；推送 `origin/main` 後雲端會於啟動時自動離線重編新版細分族群／`return_1`／`atr14_pct`／每日市值 bundle。
- **Verification (After Last Code Edit `91134e5`)**:
  - `sh scripts/check.sh`：**1,129 Python tests passed in 8.15s**＋Django `check`（0 issues）＋`makemigrations --check --dry-run`（`No changes detected`）＋`check_frontend.sh`（**29 JS tests passed in 184.9ms**）＋`uv build`，exit 0。
  - 雙模式真實 loopback HTTP 冒煙：`synthetic_demo`（`8767`）與 `synthetic_bundle`（`8768`）均 `"status": "passed"`，且實測 `GET /static/webapp/chart-model.mjs?v=20261120`（`17,722 bytes`）與 `/static/webapp/chart-renderer.mjs?v=20261120`（`22,076 bytes`）皆回傳 200。
  - `git diff --check`：0 錯誤。
- **Next / Constraints**:
  1. 推送 `origin/main` 並透過 `railway_mcp` 確認新部署達 `SUCCESS` 且 `deploy` log 中 `startup_rebuild` 完成 `published_local`；若本機瀏覽離線看盤亦可另行以 `--no-refresh --no-send` 重編本機 bundle。
  2. 嚴守不可併發 Fugle/Massive 抓價 worker；待審重構 `chore/maintainability-refactor`（`48ac4ec`）未獲明確批准前不可動。

### Previous Snapshot (2026-11-20T22:26+08:00｜Antigravity)
- Pushed `c1c5a9f` (fine US/TW sectors + thematic ETFs), `0f36530` (`return_1`/`atr14_pct` + rolling market cap + TW `t187ap03` refresh + Minervini preset/12 sorts), `2a4afe8` (dark screener UI/UX overhaul), and `7dd7e63` (aligned specs/docs + reloaded Mac `sync.plist`); 1,128 Python + 28 JS tests + dual HTTP smoke passed.

### Older Snapshot (2026-11-20T21:30+08:00｜Antigravity)
- Completed all P0/P1/P2 senior audit fixes (`7422fcd`, `a6d5b58`, `3d10e93`): daily-sources/runs pruning, `/screener/version/` polling & overview cache + Caddy zstd/gzip + `/static/*` no-cache, `09:30+08` winter schedule, 3 frontend bugfixes, TAIEX `retrieved_at` manifest + safe `railway_sync`, delisted `fugle_404` skipping, container `SIGTERM` + `uv.lock` Dockerfile, and 1,123 Python + 26 JS tests + dual HTTP smoke passing.

### Older Snapshot (2026-11-19T23:37+08:00｜Antigravity)
- Committed `7c36c28` on `main` (pushed to `origin/main`): full-width dark workspace (`app.css`) and sector deep-link loading hang fix (`screener.mjs`, `resolveScreenerHydrationPlan` / `hydrateInitialScreenerView`); 1,107 Python tests + 24 JS tests + HTTP demo smoke passed.
